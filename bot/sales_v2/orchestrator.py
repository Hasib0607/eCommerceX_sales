from __future__ import annotations

from datetime import datetime, timedelta

from bot.followup_plan_manager import auto_create_followup_plan_if_missing
from bot.lead_manager import upsert_lead
from bot.lead_memory_manager import update_lead_memory_from_message
from bot.learning_manager import detect_learning_gap_reason, log_learning_question
from bot.memory import save_sales_history
from bot.realtime_events import emit_realtime_event
from bot.sales_v2.assistant_flow import build_assistant_turn
from bot.sales_v2.customer_tracker import refresh_customer_tracking
from bot.sales_v2.memory_adapter import load_shared_sales_memory
from bot.sales_v2.phase1_analysis import analyze_phase1_turn
from bot.sales_v2.phase1_knowledge import recommend_package
from bot.sales_v2.phase1_openers import (
    AD_DEFAULT_FOLLOWUP,
    build_agent_intro,
    is_default_ad_message_only,
)
from bot.sales.agent_persona import get_or_assign_sales_agent_persona


class SalesV2NotReadyError(RuntimeError):
    pass


class SalesV2NotEligibleError(RuntimeError):
    pass


def is_sales_v2_ready() -> bool:
    return True


def process_sales_v2_message(
    session_id: str,
    user_message: str,
    consolidate_extra_auto_replies: bool = False,
):
    normalized_session_id = str(session_id or "").strip()
    normalized_message = str(user_message or "").strip()
    if not normalized_session_id:
        raise SalesV2NotEligibleError("missing_session_id")
    if not normalized_message:
        raise SalesV2NotEligibleError("empty_message")

    customer_state = refresh_customer_tracking(normalized_session_id)
    user_type = (customer_state or {}).get("user_type") or "new_customer"
    if user_type != "new_customer":
        raise SalesV2NotEligibleError(f"phase1_only_new_customer:{user_type}")

    memory_snapshot = load_shared_sales_memory(normalized_session_id)
    analysis = analyze_phase1_turn(normalized_message, memory_snapshot=memory_snapshot)
    turn = build_assistant_turn(
        normalized_message,
        analysis,
        memory_snapshot=memory_snapshot,
        session_id=normalized_session_id,
    )
    extra_auto_replies = list(turn.extra_replies)
    reply_source = turn.reply_source
    schedule_price_followup = turn.schedule_price_followup

    if not memory_snapshot.history:
        persona = get_or_assign_sales_agent_persona(normalized_session_id)
        reply = build_agent_intro(memory_snapshot, persona=persona)
        if is_default_ad_message_only(normalized_message):
            extra_auto_replies = [AD_DEFAULT_FOLLOWUP]
            reply_source = f"sales_v2_phase1:{analysis.topic}"
        else:
            extra_auto_replies = [turn.reply, *extra_auto_replies]
    else:
        reply = turn.reply

    if consolidate_extra_auto_replies and extra_auto_replies:
        reply = "\n\n".join([reply, *extra_auto_replies])
        extra_auto_replies = []

    save_result = save_sales_history(
        normalized_session_id,
        normalized_message,
        reply,
        reply_source=reply_source,
        prompt_variant="sales_v2_phase1",
    )
    lead_memory = update_lead_memory_from_message(
        normalized_session_id,
        "sales",
        normalized_message,
        reply,
    )

    package = recommend_package(analysis.sku_count)
    upsert_lead(
        normalized_session_id,
        "sales",
        normalized_message,
        reply,
        interaction_type=analysis.topic,
        sales_stage=analysis.topic,
        lead_temperature="cold",
        last_intent=analysis.topic,
        next_best_action=_next_best_action(analysis.topic),
        suggested_package=package.key if package else (lead_memory or {}).get("suggested_package", ""),
        package_confidence="high" if package else (lead_memory or {}).get("package_confidence", ""),
        team_size=(lead_memory or {}).get("team_size"),
        payment_gateway_needed=(lead_memory or {}).get("payment_gateway_needed"),
        courier_needed=(lead_memory or {}).get("courier_needed"),
        growth_intent=(lead_memory or {}).get("growth_intent"),
        intent_signals=analysis.reason,
    )

    if schedule_price_followup:
        _schedule_price_no_reply_followup(normalized_session_id)

    gap_reason = ""
    learning_question_id = None
    if turn.is_unknown or "unknown" in reply_source:
        gap_reason = "explicit_unknown_reply"
        learning_question_id = log_learning_question(
            session_id=normalized_session_id,
            bot_type="sales",
            user_message=normalized_message,
            bot_reply=reply,
            reply_source=reply_source,
            gap_reason=gap_reason,
        )
    else:
        gap_reason = detect_learning_gap_reason(
            user_message=normalized_message,
            bot_reply=reply,
            reply_source=reply_source,
        )
        if gap_reason:
            learning_question_id = log_learning_question(
                session_id=normalized_session_id,
                bot_type="sales",
                user_message=normalized_message,
                bot_reply=reply,
                reply_source=reply_source,
                gap_reason=gap_reason,
            )

    emit_realtime_event(
        "message_saved",
        session_id=normalized_session_id,
        data={
            "bot_type": "sales",
            "user_message": normalized_message,
            "bot_reply": reply,
            "assistant_message_id": save_result.get("assistant_message_id"),
            "reply_source": reply_source,
        },
    )

    return {
        "success": True,
        "bot_type": "sales",
        "session_id": normalized_session_id,
        "reply": reply,
        "extra_auto_replies": extra_auto_replies,
        "reply_source": reply_source,
        "assistant_message_id": save_result.get("assistant_message_id"),
        "user_message_id": save_result.get("user_message_id"),
        "lead_memory": lead_memory,
        "customer_tracking": customer_state,
        "learning_gap_reason": gap_reason or None,
        "learning_question_id": learning_question_id,
        "sales_v2": {
            "phase": "phase_1",
            "user_type": user_type,
            "topic": analysis.topic,
            "analysis": analysis.to_dict(),
        },
        "consolidated_extra_auto_replies": bool(consolidate_extra_auto_replies),
    }


def _schedule_price_no_reply_followup(session_id: str) -> None:
    scheduled_for = (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    auto_create_followup_plan_if_missing(
        session_id=session_id,
        bot_type="sales",
        reason="price_sensitive_followup",
        note="auto=price_asked_no_reply_2h",
        scheduled_for=scheduled_for,
        priority="high",
    )


def _next_best_action(topic: str) -> str:
    if topic == "package_pricing":
        return "collect_product_count_or_confirm_package_fit"
    if topic == "theme_demo":
        return "ask_for_preferred_design_or_business_type"
    if topic == "service_details":
        return "answer_followup_and_offer_pricing_or_demo"
    return "collect_business_type"
