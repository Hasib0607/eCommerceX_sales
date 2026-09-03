from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from bot.config import (
    ECOMMERCEX_ADMIN_INTRO_VIDEO_URL,
    ECOMMERCEX_BRAND_NAME,
    ECOMMERCEX_PRICING_URL,
    ECOMMERCEX_WEBSITE_URL,
)
from bot.offer_manager import choose_yearly_offer_percent, package_label
from bot.sales.pricing_catalog import build_short_pricing_summary, recommend_live_package
from bot.sales.direct_question_answers import detect_primary_question_topic
from bot.sales_v2.phase1_analysis import Phase1TurnAnalysis
from bot.sales_v2.phase1_knowledge import (
    SERVICE_DESCRIPTION_VARIANTS,
    select_demo_links,
)
from bot.sales_v2.phase1_openers import _customer_address
from bot.utils import normalize_text


UNKNOWN_REPLY_MARKERS = (
    "উত্তর দিতে পারছি না",
    "ans dite parchi na",
    "জানিয়ে দিচ্ছি",
)

ABOUT_SIGNALS = (
    "ecommercex",
    "e-commerce x",
    "e commerce x",
    "about",
    "somporke",
    "সম্পর্কে",
    "what is",
    "platform ta ki",
)
FEATURE_SIGNALS = (
    "feature",
    "features",
    "ফিচার",
    "সুবিধা",
    "ki ki pabo",
    "কি কি পাব",
    "dashboard",
    "admin panel",
    "admin",
    "panel",
    "ড্যাশবোর্ড",
    "অ্যাডমিন",
)


@dataclass(frozen=True)
class AssistantTurnResult:
    reply: str
    extra_replies: list[str]
    reply_source: str
    is_unknown: bool = False
    schedule_price_followup: bool = False


def build_assistant_turn(
    user_message: str,
    analysis: Phase1TurnAnalysis,
    *,
    memory_snapshot: Any | None = None,
    session_id: str = "",
) -> AssistantTurnResult:
    resolved = _lookup_resolved_learning_answer(user_message)
    if resolved:
        return AssistantTurnResult(
            reply=resolved,
            extra_replies=[],
            reply_source="sales_v2_learning_resolved",
        )

    address = _customer_address(memory_snapshot)
    text = normalize_text(user_message).lower()

    if _looks_like_about_question(text, analysis):
        return AssistantTurnResult(
            reply=_build_about_reply(address),
            extra_replies=[],
            reply_source="sales_v2_phase1:about",
        )

    if _looks_like_features_question(text, analysis):
        return AssistantTurnResult(
            reply=_build_features_reply(address),
            extra_replies=[],
            reply_source="sales_v2_phase1:features",
        )

    if analysis.topic == "package_pricing":
        main, offer = _build_pricing_messages(
            session_id=session_id,
            analysis=analysis,
            address=address,
        )
        return AssistantTurnResult(
            reply=main,
            extra_replies=[offer] if offer else [],
            reply_source="sales_v2_phase1:package_pricing",
            schedule_price_followup=True,
        )

    if analysis.topic == "theme_demo":
        links = select_demo_links(analysis.business_type, limit=3)
        link_text = "\n".join(f"- {url}" for url in links)
        intro = (
            "জি, কিছু live client/demo reference দেখাচ্ছি।"
            if analysis.asks_live_client
            else "জি, কিছু demo/reference দেখাচ্ছি।"
        )
        return AssistantTurnResult(
            reply=f"{intro} design customize করা যাবে।\n{link_text}",
            extra_replies=[],
            reply_source="sales_v2_phase1:theme_demo",
        )

    if analysis.topic == "service_details":
        if analysis.asks_customization:
            return AssistantTurnResult(
                reply="জি, design/theme আপনার brand অনুযায়ী customize করা যাবে।",
                extra_replies=[],
                reply_source="sales_v2_phase1:service_details",
            )
        return AssistantTurnResult(
            reply=_service_description_variant(analysis),
            extra_replies=[],
            reply_source="sales_v2_phase1:service_details",
        )

    if analysis.topic == "clarification" or analysis.confidence < 0.5:
        return AssistantTurnResult(
            reply=_build_unknown_reply(address),
            extra_replies=[],
            reply_source="sales_v2_phase1:unknown",
            is_unknown=True,
        )

    if analysis.topic == "intro":
        if _looks_like_about_question(text, analysis):
            return AssistantTurnResult(
                reply=_build_about_reply(address),
                extra_replies=[],
                reply_source="sales_v2_phase1:about",
            )
        return AssistantTurnResult(
            reply=_build_about_reply(address),
            extra_replies=[],
            reply_source="sales_v2_phase1:intro",
        )

    topic = detect_primary_question_topic(user_message)
    if not topic:
        return AssistantTurnResult(
            reply=_build_unknown_reply(address),
            extra_replies=[],
            reply_source="sales_v2_phase1:unknown",
            is_unknown=True,
        )

    return AssistantTurnResult(
        reply=_service_description_variant(analysis),
        extra_replies=[],
        reply_source=f"sales_v2_phase1:{analysis.topic or 'general'}",
    )


def _looks_like_about_question(text: str, analysis: Phase1TurnAnalysis) -> bool:
    if analysis.topic in {"service_details", "package_pricing", "theme_demo"}:
        return any(
            signal in text
            for signal in ("ecommercex", "e-commerce x", "ebitans", "somporke", "সম্পর্কে", "about")
        )
    return any(signal in text for signal in ABOUT_SIGNALS)


def _looks_like_features_question(text: str, analysis: Phase1TurnAnalysis) -> bool:
    if any(signal in text for signal in FEATURE_SIGNALS):
        return True
    return analysis.wants_service_details and any(signal in text for signal in ("feature", "ফিচার", "admin", "dashboard"))


def _build_about_reply(address: str = "") -> str:
    prefix = f"{address} 🙂 " if address else ""
    return (
        f"{prefix}*{ECOMMERCEX_BRAND_NAME}* হলো AI-powered eCommerce website platform — "
        f"product, order, payment gateway ও courier এক জায়গায় manage করা যায়। "
        f"বিস্তারিত: {ECOMMERCEX_WEBSITE_URL}"
    )


def _build_features_reply(address: str = "") -> str:
    prefix = f"{address} 🙂 " if address else ""
    return (
        f"{prefix}admin panel থেকে product, order, customer, payment gateway ও courier integration "
        f"সহজেই manage করা যায়। dashboard demo: {ECOMMERCEX_ADMIN_INTRO_VIDEO_URL}"
    )


def _build_pricing_messages(
    *,
    session_id: str,
    analysis: Phase1TurnAnalysis,
    address: str = "",
) -> tuple[str, str]:
    prefix = f"{address} 🙂 " if address else ""
    summary = build_short_pricing_summary(
        sku_count=analysis.sku_count,
        asks_monthly_yearly=analysis.asks_monthly_yearly,
    )
    main = f"{prefix}{summary} Full pricing: {ECOMMERCEX_PRICING_URL}"

    package = recommend_live_package(analysis.sku_count)
    package_key = package.key if package else "basic"
    label = package.label if package else package_label(package_key)
    percent = choose_yearly_offer_percent(session_id, package_key)
    offer = (
        f"আপনার জন্য personally *{label} yearly*-তে *{percent}% special offer* manage করা যাবে — "
        f"শুধু আপনার জন্য। package নিতে চাইলে বলুন, আমি next step clear করে দিচ্ছি।"
    )
    return main, offer


def _build_unknown_reply(address: str = "") -> str:
    prefix = f"{address}, " if address else ""
    return (
        f"{prefix}আমি এই প্রশ্নের উত্তর দিতে পারছি না। "
        f"আমি উত্তরটা জেনে আপনাকে জানাচ্ছি — একটু সময় দিবেন।"
    )


def _service_description_variant(analysis: Phase1TurnAnalysis) -> str:
    reason_key = f"{analysis.reason}|{analysis.business_type}|{analysis.confidence}"
    index = sum(ord(ch) for ch in reason_key) % len(SERVICE_DESCRIPTION_VARIANTS)
    text = SERVICE_DESCRIPTION_VARIANTS[index]
    return text.replace("eBitans", ECOMMERCEX_BRAND_NAME)


def _lookup_resolved_learning_answer(user_message: str) -> str:
    question = normalize_text(user_message)
    if not question:
        return ""
    try:
        from bot.db import get_connection
    except Exception:
        return ""

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT manual_answer
            FROM learning_questions
            WHERE status = 'resolved'
              AND bot_type = 'sales'
              AND user_message = ?
              AND COALESCE(manual_answer, '') != ''
            ORDER BY resolved_at DESC, id DESC
            LIMIT 1
            """,
            (question,),
        )
        row = cursor.fetchone()
    if not row:
        return ""
    return normalize_text(row["manual_answer"] if isinstance(row, dict) else row[0])
