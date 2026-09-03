import re
from datetime import datetime

from bot.db import get_connection
from bot.lead_manager import get_lead_by_session
from bot.memory import get_sales_history_records
from bot.outbound_dispatcher import queue_outbound_message
from bot.whatsapp_sender import dispatch_one_outbound
from bot.followup_plan_manager import (
    claim_due_followup_plans,
    mark_followup_plan_sent,
    update_followup_plan_status,
)
from bot.followup_templates import SCENARIO_FOLLOWUP_MESSAGES
from bot.tag_followup_templates import TAG_FOLLOWUP_MESSAGES
from bot.lead_memory_manager import get_active_lead_memory
from bot.offer_manager import (
    build_followup_offer_message,
    record_followup_offer_if_needed,
)
from bot.sales.customer_success import get_payment_confirm_followup
from bot.sales.live_client_portfolio import get_live_client_showcase_items
from bot.sales.trust_reassurance import (
    build_trust_followup_message,
    infer_sales_proof_need,
)
from bot.sales_content_library import find_relevant_sales_content
from bot.handoff_rules import (
    count_agent_messages_after,
    get_due_handoff_reminders,
    mark_handoff_reminder_sent,
)
from bot.manual_takeover import is_manual_takeover_active
from bot.working_hours import is_within_working_hours


def _normalize_text(value: str) -> str:
    return (value or "").strip().lower()


def _pick_variant(options: list[str], seed_text: str) -> str:
    if not options:
        return ""
    index = abs(hash(seed_text or "followup")) % len(options)
    return options[index]


def _memory_aware_followup_message(plan: dict, lead: dict | None, memory: dict) -> str:
    reason = _normalize_text((plan or {}).get("reason"))
    note = _normalize_text((plan or {}).get("note") or "")
    stage = _normalize_text(memory.get("sales_stage") or "")
    last_intent = _normalize_text(memory.get("last_intent") or "")
    last_objection = _normalize_text(memory.get("last_objection") or "")
    package_key = (memory.get("suggested_package") or "").strip()
    package_label = package_key.title() if package_key else ""

    if reason in {"janabo", "call_back_later", "stopped_replying", "interested_but_inactive"}:
        if last_objection == "trust":
            return _pick_variant([
                "আপনি চাইলে আগে trust sideটা clear করে নিতে পারেন। আমি short করে office/profile/proof দিকগুলো গুছিয়ে দিতে পারি।",
                "কোনো তাড়া নেই 🙂 decision নেওয়ার আগে চাইলে আমি real client proof আর process sideটা short করে explain করতে পারি।",
            ], f"{plan.get('session_id')}:{reason}:trust")
        if last_intent == "demo":
            return _pick_variant([
                "আপনি চাইলে আপনার business type অনুযায়ী relevant demo বা admin feature partটা short করে share করতে পারি।",
                "Demo sideটা clear করতে চাইলে আমি আপনার দরকারি অংশটাই বেছে দেখাতে পারি, একবার বললেই দিচ্ছি।",
            ], f"{plan.get('session_id')}:{reason}:demo")
        if stage == "package_recommended" and package_label:
            return _pick_variant([
                f"আপনার জন্য যেটা recommend করা হয়েছিল, *{package_label}* দিয়েই শুরু করলে safe হবে। চাইলে আমি next stepটা 2 লাইনে বলে দিই।",
                f"আমার মনে হচ্ছে *{package_label}* আপনার need-এর সাথে এখনো ভালো match করবে। চাইলে শুরু করার processটা short করে দিই।",
            ], f"{plan.get('session_id')}:{reason}:package")
        if stage in {"price_discussed", "objection"}:
            return _pick_variant([
                "price sideটা নিয়ে চাইলে আমি আরেকবার একদম short করে clear করে দিতে পারি, যাতে decision নিতে easy হয়।",
                "আপনার যদি budget বা package side-এ এখনও একটু confusion থাকে, আমি একদম simple করে বুঝিয়ে দিতে পারি।",
            ], f"{plan.get('session_id')}:{reason}:price")
        return _pick_variant([
            "সময় নিয়ে ভেবে দেখতে পারেন 🙂 চাইলে আমি আপনার জন্য পুরো বিষয়টা short summary করে দিতে পারি।",
            "আপনি চাইলে আমি আপনার current need অনুযায়ী next best optionটা একবার গুছিয়ে বলে দিতে পারি।",
        ], f"{plan.get('session_id')}:{reason}:generic")

    if reason in {"after_1_week", "after_1_month", "after_eid"}:
        if last_intent in {"payment", "start_intent"} or stage == "hot_lead":
            return _pick_variant([
                "আপনি চাইলে এখনই processটা resume করা যায়। payment/start step যেটা লাগবে আমি short করে guide করে দিচ্ছি।",
                "এখন যদি শুরু করতে চান, আমি registration/payment sideটা খুব short করে clear করে দিতে পারি।",
            ], f"{plan.get('session_id')}:{reason}:hot")
        if package_label:
            return _pick_variant([
                f"আপনার জন্য *{package_label}* optionটাই এখনো practical মনে হচ্ছে। চাইলে আবার 2 লাইনে reasonটা clear করে দিই।",
                f"আগের discussion অনুযায়ী *{package_label}* দিয়েই শুরু করলে balanced হবে। চাইলে next step বলি?",
            ], f"{plan.get('session_id')}:{reason}:pkg")
        return _pick_variant([
            "এখনো যদি website নিয়ে plan থাকে, আমি আপনার business অনুযায়ী suitable directionটা short করে সাজিয়ে দিতে পারি।",
            "আপনি চাইলে এখান থেকেই আবার শুরু করা যায়। দরকার হলে আমি আপনার জন্য relevant optionটা brief করে বলি।",
        ], f"{plan.get('session_id')}:{reason}:resume")

    if reason == "demo_pending":
        return _pick_variant([
            "আপনি চাইলে demo side থেকে admin panel, design customization বা order flow - যেটা দরকার সেটাই আগে দেখাতে পারি।",
            "সব demo একসাথে না দেখে, আপনার business-এর সাথে যেটা বেশি related সেই অংশটাই আগে share করতে পারি।",
        ], f"{plan.get('session_id')}:{reason}")

    if reason == "price_sensitive_followup":
        if package_label:
            return _pick_variant([
                f"আপনার need অনুযায়ী *{package_label}* package-টাই বেশি fit হচ্ছে। চাইলে price vs value sideটা short করে explain করি।",
                f"*{package_label}* optionটা কেন আপনার জন্য safer হবে, আমি চাইলে খুব ছোট করে point ধরে বুঝিয়ে দিতে পারি।",
            ], f"{plan.get('session_id')}:{reason}:pkg")
        return _pick_variant([
            "আপনার budget অনুযায়ী কোন দিকটা সবচেয়ে value দেবে, সেটা short করে মিলিয়ে দিতে পারি।",
            "চাইলে price, feature আর শুরু করার ease - এই তিনটা মিলিয়ে best optionটা suggest করি।",
        ], f"{plan.get('session_id')}:{reason}:generic")

    if reason == "support_unresolved":
        return _pick_variant([
            "আপনার issueটা যদি এখনও থাকে, exact problemটা বললে আমি resolve করার next stepটা বলে দিতে পারি।",
            "সমস্যাটা এখনো same থাকলে একটু লিখে জানালেই আমি targetedভাবে help করতে পারি।",
        ], f"{plan.get('session_id')}:{reason}")

    if reason == "combined_sales_followup":
        if "topic=trust" in note:
            return _pick_variant([
                "কোনো confusion থাকলে একদম short করে clear করে দিতে পারি। চাইলে আগে trust/proof sideটা মিলিয়ে দেখি।",
                "Decision নেওয়ার আগে চাইলে proof বা process sideটা short করে clear করে দিতে পারি, যাতে comfortable feel করেন।",
            ], f"{plan.get('session_id')}:{reason}:trust")
        if "topic=demo" in note:
            return _pick_variant([
                "চাইলে আপনার business অনুযায়ী relevant demo বা theme sideটা short করে দেখাতে পারি।",
                "যে অংশটা নিয়ে আগ্রহী ছিলেন, সেই demo/reference partটাই আগে share করতে পারি।",
            ], f"{plan.get('session_id')}:{reason}:demo")
        if "topic=payment" in note:
            return _pick_variant([
                "payment বা setup side-এ কোনো confusion থাকলে বলুন, আমি very short করে clear করে দিচ্ছি।",
                "payment side-এ comfortable feel না করলে সমস্যা নেই, যেটুকু confusion আছে সেটা আগে clear করে নিতে পারি।",
            ], f"{plan.get('session_id')}:{reason}:payment")
        return _pick_variant([
            "আপনার আগের কথাগুলো মিলিয়ে follow-up করছি 🙂 চাইলে আমি একবার short করে next best stepটা সাজিয়ে দিতে পারি।",
            "আগের discussion অনুযায়ী চাইলে এখন concise করে বলি, আপনার জন্য safest next step কোনটা হবে।",
        ], f"{plan.get('session_id')}:{reason}:generic")

    if reason == "payment_pending_followup":
        if "step=5m" in note:
            return _pick_variant([
                "জি ভাইজান 🙂 paymentটা complete করেছেন কি? করে থাকলে transaction ID বা screenshot দিলেই আমি check করে confirm করছি।",
                "ভাইজান 🙂 payment হয়ে থাকলে একবার transaction ID বা payment proof পাঠিয়ে দিন, আমি check করে জানাচ্ছি।",
            ], f"{plan.get('session_id')}:{reason}:5m")
        return _pick_variant([
            "জি ভাইজান 🙂 payment করতে কোনো সমস্যা হচ্ছে কি? চাইলে আমি দেখে বলি কোথাও confusion আছে কি না।",
            "ভাইজান 🙂 paymentটা এখনও করা হয়নি নাকি কোনো trust issue বা confusion হচ্ছে? দরকার হলে আমি short করে clear করে দিচ্ছি।",
        ], f"{plan.get('session_id')}:{reason}:1h")

    return ""


def _pick_dynamic_followup_content(memory: dict, reason: str, session_id: str = "") -> dict | None:
    reason = _normalize_text(reason)
    proof_need = infer_sales_proof_need(
        user_message="",
        memory=memory or {},
    )
    feature_tag = _normalize_text(proof_need.get("feature_tag") or "")
    objection_type = _normalize_text(proof_need.get("objection_type") or "")
    business_type = _normalize_text(memory.get("business_type") or "")
    package_key = _normalize_text(memory.get("suggested_package") or "")
    exclude_urls: list[str] = []
    if session_id:
        history_records = get_sales_history_records(session_id, limit=20)
        for history_item in history_records:
            if _normalize_text(history_item.get("role") or "") != "assistant":
                continue
            for found_url in re.findall(r"https?://[^\s)>\]]+", _normalize_text(history_item.get("content") or "")):
                normalized_url = _normalize_text(found_url).rstrip("/")
                if normalized_url and normalized_url not in exclude_urls:
                    exclude_urls.append(normalized_url)

    type_candidates: list[str] = []
    if reason == "demo_pending" or _normalize_text(memory.get("last_intent") or "") == "demo":
        type_candidates = ["admin_demo", "feature_video", "live_client"]
    elif objection_type == "trust":
        type_candidates = ["success_story", "live_client", "admin_demo"]
    elif feature_tag == "payment":
        type_candidates = ["feature_video", "admin_demo"]
    elif objection_type == "technical" or feature_tag == "admin_panel":
        type_candidates = ["admin_demo", "feature_video"]
    elif reason == "price_sensitive_followup" or _normalize_text(memory.get("sales_stage") or "") in {"price_discussed", "package_recommended"}:
        type_candidates = ["offer_note", "live_client", "success_story"]
    else:
        type_candidates = ["live_client", "feature_video"]

    for content_type in type_candidates:
        items = find_relevant_sales_content(
            feature_tag=feature_tag,
            objection_type=objection_type,
            content_type=content_type,
            business_type=business_type,
            package_key=package_key,
            exclude_urls=exclude_urls,
            limit=1,
        )
        if not items and package_key and content_type == "offer_note":
            items = find_relevant_sales_content(
                objection_type=objection_type,
                content_type=content_type,
                business_type=business_type,
                package_key=package_key,
                exclude_urls=exclude_urls,
                limit=3,
            )
            items = [item for item in items if _normalize_text(item.get("package_key") or "") in {"", package_key}]
        if items:
            return items[0]

    live_items = get_live_client_showcase_items(max_items=1)
    if live_items:
        for item in live_items:
            item_url = _normalize_text(item.get("url") or "").rstrip("/")
            if item_url and item_url in exclude_urls:
                continue
            if business_type and business_type not in _normalize_text(item.get("business_type") or ""):
                continue
            return item
        return live_items[0]
    return None


def _build_dynamic_followup_appendix(memory: dict, reason: str, session_id: str = "") -> str:
    item = _pick_dynamic_followup_content(memory, reason, session_id=session_id)
    if not item:
        return ""

    title = (item.get("title") or "").strip() or "Reference"
    content_type = _normalize_text(item.get("content_type") or "")
    url = (item.get("video_url") or item.get("url") or "").strip()
    note = (item.get("description") or "").strip()
    if not url and not note:
        return ""

    if content_type == "offer_note" and note:
        return note
    if content_type in {"admin_demo", "feature_video"} and url:
        return f"এইটা দেখলে বিষয়টা আরও clear হবে: {title} - {url}"
    if content_type == "success_story" and url:
        return f"Confidence-এর জন্য এটা দেখতে পারেন: {title} - {url}"
    if content_type == "live_client" and url:
        return f"Real client reference হিসেবে এটা দেখতেও পারেন: {title} - {url}"
    if url:
        return f"{title}: {url}"
    return note


def _parse_sqlite_datetime(value: str):
    if not value:
        return None

    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def parse_scenario_followup_note(note: str):
    parsed = {}

    for part in (note or "").split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        parsed[key.strip()] = value.strip()

    return parsed


def parse_tag_followup_note(note: str):
    return parse_scenario_followup_note(note)


def get_latest_user_message_at(session_id: str, bot_type: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT created_at
            FROM messages
            WHERE session_id = ?
              AND bot_type = ?
              AND role = 'user'
            ORDER BY id DESC
            LIMIT 1
        """, (session_id, bot_type))

        row = cursor.fetchone()

    return _parse_sqlite_datetime(row["created_at"]) if row else None


def get_latest_user_message(session_id: str, bot_type: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT content, created_at
            FROM messages
            WHERE session_id = ?
              AND bot_type = ?
              AND role = 'user'
            ORDER BY id DESC
            LIMIT 1
        """, (session_id, bot_type))

        row = cursor.fetchone()

    if not row:
        return None
    return {
        "content": row["content"],
        "created_at": _parse_sqlite_datetime(row["created_at"]),
    }


def _looks_like_pause_or_callback_request(text: str) -> bool:
    normalized = _normalize_text(text)
    if not normalized:
        return False

    markers = [
        "busy", "byasto", "ব্যস্ত", "busy achi", "ব্যস্ত আছি",
        "ekhon busy", "এখন busy", "এখন ব্যস্ত", "ekhon na", "এখন না",
        "not now", "right now na", "disturb", "free hole", "ফ্রি হলে",
        "later", "pore kotha", "পরে কথা",
        "pore bolbo", "পরে বলবো", "পরে বলব", "pore janabo", "পরে জানাবো",
        "time lagbe", "সময় লাগবে", "সময় লাগবে", "ektu pore", "একটু পরে",
        "call diben", "call korben", "call back", "pore call", "পরে কল",
        "kal call", "কাল call", "kal sokal", "kal sokale", "কাল সকাল", "কাল সকালে",
        "sokal call", "সকাল call", "সকালে call", "sondhay call", "সন্ধ্যায় call", "সন্ধ্যায় call",
        "tomorrow call", "tomorrow morning", "ফোন করবেন", "ফোন দিবেন",
    ]
    return any(marker in normalized for marker in markers)


def get_latest_sent_followup_message(session_id: str, bot_type: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT message_text, sent_at, created_at
            FROM outbound_messages
            WHERE session_id = ?
              AND bot_type = ?
              AND source_type = 'followup'
              AND status = 'sent'
            ORDER BY COALESCE(sent_at, created_at) DESC, id DESC
            LIMIT 1
        """, (session_id, bot_type))

        row = cursor.fetchone()

    if not row:
        return None

    return {
        "message_text": row["message_text"],
        "sent_at": _parse_sqlite_datetime(row["sent_at"] or row["created_at"]),
    }


def get_due_followup_plans(limit: int = 50):
    """
    Return pending follow-up plans whose scheduled_for time is due.
    Only scheduled plans are included.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                reason,
                note,
                scheduled_for,
                priority,
                status,
                last_followup_sent_at,
                created_at,
                updated_at
            FROM followup_plans
            WHERE status = 'pending'
              AND scheduled_for IS NOT NULL
              AND scheduled_for <= CURRENT_TIMESTAMP
            ORDER BY scheduled_for ASC, id ASC
            LIMIT ?
        """, (limit,))

        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def get_unscheduled_pending_followup_plans(limit: int = 50):
    """
    Return pending follow-up plans without a scheduled_for date/time.
    Useful for operator dashboard.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                reason,
                note,
                scheduled_for,
                priority,
                status,
                last_followup_sent_at,
                created_at,
                updated_at
            FROM followup_plans
            WHERE status = 'pending'
              AND scheduled_for IS NULL
            ORDER BY id DESC
            LIMIT ?
        """, (limit,))

        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def _pick_handoff_wait_message(session_id: str, after_hours: bool = False) -> str:
    office_hour_messages = [
        "একটু সময় দিয়ে সাথে থাকবেন ভাইজান। আপনার প্রশ্নটা গুরুত্ব সহকারে দেখা হচ্ছে, আমাদের একজন প্রতিনিধি কিছুক্ষণের মধ্যেই আপনাকে message করবেন ইনশাআল্লাহ।",
        "ভাইজান, সাময়িক wait করার জন্য ধন্যবাদ। আমাদের team এই মুহূর্তে ব্যস্ত আছে, তবে আপনার বিষয়টা দেখে খুব দ্রুত একজন প্রতিনিধি আপনাকে reply করবেন।",
        "আপনার message টা note করা আছে ভাইজান। একটু ধৈর্য রাখবেন, অল্প সময়ের মধ্যেই আমাদের team থেকে একজন আপনাকে text করবে।",
    ]
    after_hour_messages = [
        "ভাইজান, আজকে office hour শেষ। আপনার প্রশ্নটা note করা আছে, কাল office hour শুরু হলে আমাদের একজন প্রতিনিধি আপনাকে message করে বিস্তারিত জানিয়ে দেবে ইনশাআল্লাহ।",
        "সাময়িক দেরির জন্য দুঃখিত ভাইজান। এখন office hour শেষ, তবে কাল শুরুতেই আমাদের team থেকে একজন আপনার সাথে যোগাযোগ করবে।",
        "আপনার বিষয়টা গুরুত্ব সহকারে রাখা হয়েছে ভাইজান। আজ office hour শেষ হয়ে গেছে, কাল শুরুতেই একজন প্রতিনিধি আপনাকে reply করবেন।",
    ]

    variants = after_hour_messages if after_hours else office_hour_messages
    if not variants:
        return ""

    index = abs(hash(normalize_session_id := str(session_id or ""))) % len(variants)
    return variants[index]


def run_due_handoff_reminder_scheduler(limit: int = 20):
    results = []
    due_items = get_due_handoff_reminders(limit=limit)

    for item in due_items:
        session_id = item.get("session_id")
        bot_type = (item.get("bot_type") or "sales").strip().lower() or "sales"
        activated_at = item.get("activated_at")

        sent_after_activation = count_agent_messages_after(session_id, bot_type, activated_at)
        if sent_after_activation >= 2:
            mark_handoff_reminder_sent(session_id)
            continue

        reminder_text = _pick_handoff_wait_message(
            session_id=session_id,
            after_hours=not is_within_working_hours(),
        )
        if not reminder_text:
            continue

        outbound_id = queue_outbound_message(
            session_id=session_id,
            bot_type=bot_type,
            source_type="manual",
            message_type="text",
            message_text=reminder_text,
            source_id=None,
            image_url="",
            scheduled_for=None,
        )
        dispatch_result = dispatch_one_outbound(outbound_id)
        mark_handoff_reminder_sent(session_id)
        results.append({
            "session_id": session_id,
            "bot_type": bot_type,
            "outbound_id": outbound_id,
            "dispatch_result": dispatch_result,
        })

    return results


def build_followup_message_from_plan(plan: dict, lead: dict = None) -> str:
    """
    Generate follow-up message text based on the plan reason.
    """
    reason = (plan.get("reason") or "").strip().lower()
    note = (plan.get("note") or "").strip()
    memory = get_active_lead_memory(plan["session_id"], plan.get("bot_type") or "sales") or {}

    def with_dynamic_appendix(message: str) -> str:
        if not message or "http://" in message or "https://" in message:
            return message
        appendix = _build_dynamic_followup_appendix(memory, reason, session_id=plan["session_id"])
        if not appendix:
            return message
        return f"{message}\n{appendix}"

    if reason == "scenario_followup":
        parsed_note = parse_scenario_followup_note(note)
        scenario = parsed_note.get("scenario", "")
        step = parsed_note.get("step", "")

        if (scenario, step) in SCENARIO_FOLLOWUP_MESSAGES:
            template = SCENARIO_FOLLOWUP_MESSAGES[(scenario, step)]
            if template == "__DYNAMIC_PRICE_OFFER__":
                lead_score = int(memory.get("lead_score") or (lead or {}).get("lead_score") or 0)
                message, _percent = build_followup_offer_message(
                    session_id=plan["session_id"],
                    package_key=memory.get("suggested_package") or "",
                    step=step,
                    lead_score=lead_score,
                )
                return with_dynamic_appendix(message)
            return with_dynamic_appendix(template) if scenario in {"demo_interest", "tech_confusion", "hosting_discussion"} else template

        if scenario:
            return f"জি 🙂 {scenario} scenario অনুযায়ী follow-up করছি। Placeholder content পরে update করা হবে।"

    if reason == "tag_followup":
        parsed_note = parse_tag_followup_note(note)
        tag_name = parsed_note.get("tag", "")
        step = parsed_note.get("step", "")

        if tag_name == "trust_issue":
            memory = get_active_lead_memory(plan["session_id"], plan.get("bot_type") or "sales") or {}
            return build_trust_followup_message(
                plan["session_id"],
                step=step or "1h",
                user_message=(lead or {}).get("last_user_message") or "",
                memory=memory,
            )

        if (tag_name, step) in TAG_FOLLOWUP_MESSAGES:
            return TAG_FOLLOWUP_MESSAGES[(tag_name, step)]

        if tag_name:
            return f"জি 🙂 {tag_name} বিষয়ে follow-up করছি। চাইলে আমি এই অংশটা আরও clear করে বুঝিয়ে দিতে পারি।"

    if reason == "after_1_week":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনি বলেছিলেন এক সপ্তাহ পরে যোগাযোগ করতে। এখন কি আমরা আপনার জন্য eCommerce website setup নিয়ে এগোতে পারি?"
        )

    if reason == "after_1_month":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনি বলেছিলেন এক মাস পরে যোগাযোগ করতে। এখন কি আমরা আপনার business এর জন্য website setup নিয়ে কথা বলতে পারি?"
        )

    if reason == "after_eid":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনি বলেছিলেন ঈদের পরে কথা বলবেন। এখন কি আমরা আপনার জন্য website/demo নিয়ে এগোতে পারি?"
        )

    if reason == "will_visit_office":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনি বলেছিলেন আমাদের অফিসে আসবেন। এখন কি আপনার জন্য কোনো time fix করতে পারি?"
        )

    if reason == "janabo":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনি বলেছিলেন পরে জানাবেন। এখন কি আমরা আপনার জন্য কোনো demo বা plan suggest করতে পারি?"
        )

    if reason == "demo_pending":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনি demo দেখতে আগ্রহী ছিলেন। চাইলে আমরা এখনই demo/guide দিয়ে help করতে পারি।"
        )

    if reason == "call_back_later":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনি পরে যোগাযোগ করতে বলেছিলেন। এখন কি আমরা আপনার সাথে আবার কথা বলতে পারি?"
        )

    if reason == "price_sensitive_followup":
        note = _normalize_text(plan.get("note") or "")
        if "price_asked_no_reply_2h" in note:
            return with_dynamic_appendix(
                _memory_aware_followup_message(plan, lead, memory)
                or "আপনি আগে price জানতে চেয়েছিলেন — package নিতে চাইলে বলুন, আমি আপনার জন্য best offer সহ next step clear করে দিচ্ছি।"
            )
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনার budget অনুযায়ী best option suggest করতে পারি। চাইলে আপনার business type বলুন।"
        )

    if reason == "combined_sales_followup":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আগের discussion অনুযায়ী আবার follow-up করছি। চাইলে আমি short করে next stepটা clear করে দিই।"
        )

    if reason == "payment_pending_followup":
        return _memory_aware_followup_message(plan, lead, memory) or get_payment_confirm_followup(
            session_id=plan["session_id"],
            attempt=1 if "step=5m" in note else 2,
        )

    if reason == "first_message_only":
        note_lower = _normalize_text(plan.get("note") or "")
        business_type = (memory.get("business_type") or "").strip()
        bt = f"*{business_type}*" if business_type else "আপনার ব্যবসা"

        if "attempt=2" in note_lower:
            msg = _pick_variant([
                (
                    f"ভাইজান, একটু ভাবুন — এখন প্রতিদিন হাজার হাজার মানুষ Google আর online-এ পণ্য খুঁজছে। "
                    f"তারা Facebook page দেখে সহজে বিশ্বাস করে না, কিন্তু নিজের website দেখলে professional মনে হয় — order দেয়। "
                    f"{bt}-এর জন্য নিজের website মানে রাত ১২টায়ও order আসবে, আপনি ঘুমিয়ে থাকলেও। "
                    f"এই সুযোগটা কি নিতে চান?"
                ),
                (
                    f"ভাইজান, আমাদের যে client রা Facebook থেকে eBitans-এ এসেছেন — তারা প্রথম ৩ মাসেই "
                    f"বিক্রি ২ গুণ পর্যন্ত বাড়িয়েছেন। কারণ একটাই — নিজের website-এ customer বেশি বিশ্বাস করে, "
                    f"বেশি order করে, বারবার ফিরে আসে। {bt}-এর জন্যও এটা possible। জানতে চান কীভাবে?"
                ),
                (
                    f"ভাইজান, শুধু Facebook-এ থাকলে আপনি প্রতিদিন অনেক potential customer হারাচ্ছেন — "
                    f"যারা online-এ search করে কিন্তু আপনাকে খুঁজে পায় না। নিজের website থাকলে Google-এ "
                    f"আসবে, brand হিসেবে দাঁড়াবে, আর sales বাড়বে। current offer details জানতে একবার কথা বলবেন?"
                ),
            ], plan.get("session_id") or "")

        elif "attempt=3" in note_lower:
            msg = _pick_variant([
                (
                    f"ভাইজান, একটা সত্যি কথা বলি — Bangladesh-এ online shopping এখন বছরে ৩০% এর বেশি হারে বাড়ছে। "
                    f"যারা এখন নিজের website নিয়ে এগিয়ে যাচ্ছে, তারাই এই growth-টা ধরতে পারবে। "
                    f"আর যারা শুধু Facebook-এ থাকবে — তারা পিছিয়ে পড়বে। "
                    f"আপনি কোন দলে থাকতে চান? এখনই শুরু করার জন্য current offer details জেনে নিতে পারেন।"
                ),
                (
                    f"ভাইজান, ভাবুন ৬ মাস পরের কথা — আপনার নিজের website, নিজের brand, "
                    f"Google-এ নাম, হাজার হাজার customer, রাতদিন order। এই স্বপ্নটা কি সত্যি হতে পারে? "
                    f"হ্যাঁ পারে — এবং শুরু করার current offer details call-এ clear করে জানানো যাবে। "
                    f"শেষবার জিজ্ঞেস করছি — শুরু করবেন?"
                ),
                (
                    f"ভাইজান, আপনার কাছের কেউ কি ইতিমধ্যে online business শুরু করেছে? "
                    f"দেখবেন তারা এগিয়ে যাচ্ছে — কারণ online-এ যে আগে আসে সে বেশি সুবিধা পায়। "
                    f"এখনই সুযোগ আছে {bt}-কে একটা real brand বানানোর। "
                    f"আমি help করতে ready — শুধু একটু বলুন।"
                ),
            ], plan.get("session_id") or "")

        else:
            # attempt=1 (default) — 30 min after silence
            if business_type:
                msg = _pick_variant([
                    (
                        f"ভাইজান, {bt} ব্যবসায় নিজের website থাকলে যা হয় — "
                        f"customer রাত ২টায়ও order দিতে পারে, আপনি ঘুমিয়ে থাকলেও বিক্রি হয়। "
                        f"Facebook-এ যে মানুষ একবার দেখে চলে যায়, website-এ সে ফিরে আসে। "
                        f"আমি কি আপনার জন্য best planটা বলে দিই — মাত্র ২ মিনিট লাগবে?"
                    ),
                    (
                        f"ভাইজান, {bt}-এর business online করলে কী পাবেন জানেন? "
                        f"নিজের brand website, সারাদেশে delivery, automatic order tracking, "
                        f"online payment — সব এক জায়গায়। "
                        f"৩ দিন free trial-এ নিজে দেখুন — কোনো ঝুঁকি নেই। দেখবেন?"
                    ),
                ], plan.get("session_id") or "")
            else:
                msg = _pick_variant([
                    (
                        "ভাইজান, একটা কথা ভাবুন — প্রতিদিন লক্ষ লক্ষ মানুষ online-এ product search করছে। "
                        "এই মানুষগুলো কি আপনার business খুঁজে পাচ্ছে? নিজের website ছাড়া পাচ্ছে না। "
                        "eBitans-এ মাত্র ১ মিনিটে store ready, ৩ দিন সম্পূর্ণ free। "
                        "আমি কি আপনার জন্য শুরু করার পথটা বলে দিই?"
                    ),
                    (
                        "ভাইজান 🙂 যারা শুধু Facebook-এ বিক্রি করেন তারা মাসে গড়ে যা আয় করেন, "
                        "নিজের website থাকলে সেটা ৪০-৬০% বেশি হতে পারে — কারণ নতুন customer পায়, "
                        "repeat customer বাড়ে, brand হিসেবে দাঁড়ায়। "
                        "current offer details জেনে দেখবেন, এই investment আপনার জন্য worth it কি না?"
                    ),
                    (
                        "ভাইজান, সফল online business-এর পিছনে একটাই secret — নিজের website। "
                        "Facebook page দিয়ে brand হয় না, website দিয়ে হয়। "
                        "আজকে ৩ দিনের free trial-এ শুরু করুন — ভালো না লাগলে ছেড়ে দিন, কোনো কথা নেই। "
                        "কিন্তু ভালো লাগলে আপনার business বদলে যাবে। দেখবেন?"
                    ),
                ], plan.get("session_id") or "")
        return with_dynamic_appendix(msg)

    if reason == "stopped_replying":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 কিছুদিন আগে আমাদের কথা হচ্ছিল। এখনও interested থাকলে আমরা আপনাকে এগোতে help করতে পারি।"
        )

    if reason == "interested_but_inactive":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনি আগ্রহ দেখিয়েছিলেন। চাইলে এখন আমরা next step নিয়ে এগোতে পারি।"
        )

    if reason == "support_unresolved":
        return with_dynamic_appendix(
            _memory_aware_followup_message(plan, lead, memory) or "জি 🙂 আপনার support issue নিয়ে আবার follow up করছি। যদি এখনও সমস্যা থাকে, বিস্তারিত বলুন।"
        )

    if note:
        return f"জি 🙂 follow-up regarding: {note}"

    if lead and lead.get("bot_type") == "support":
        return "জি 🙂 আপনার issue নিয়ে follow up করছি। যদি এখনও সমস্যা থাকে, বিস্তারিত বলুন।"

    return "জি 🙂 follow-up হিসেবে জানাচ্ছি, চাইলে আমরা আপনাকে পরবর্তী ধাপে help করতে পারি।"


def should_cancel_due_plan(plan: dict, message_text: str, lead: dict | None = None):
    plan_created_at = _parse_sqlite_datetime(plan.get("created_at"))
    latest_user = get_latest_user_message(plan["session_id"], plan["bot_type"])
    latest_user_message_at = latest_user.get("created_at") if latest_user else None

    if latest_user and _looks_like_pause_or_callback_request(latest_user.get("content") or ""):
        return "Customer asked for time / said busy; automated follow-up suppressed."

    promised_at = _parse_sqlite_datetime((lead or {}).get("promised_payment_at") or "")
    if promised_at and promised_at > datetime.now():
        return "Customer has a future promised/callback time; automated follow-up suppressed until then."

    if latest_user_message_at and plan_created_at and latest_user_message_at > plan_created_at:
        return "User replied after this follow-up plan was created."

    latest_sent_followup = get_latest_sent_followup_message(plan["session_id"], plan["bot_type"])
    if latest_sent_followup and latest_sent_followup.get("message_text") == message_text:
        latest_sent_at = latest_sent_followup.get("sent_at")
        if latest_sent_at and (not latest_user_message_at or latest_user_message_at <= latest_sent_at):
            return "Same follow-up message was already sent without a new user reply."

    return None


def run_due_followup_scheduler(dispatch_immediately: bool = False, limit: int = 50):
    """
    Convert due scheduled follow-up plans into outbound messages.
    Optionally dispatch immediately.
    """
    plans = claim_due_followup_plans(limit=limit)
    results = []

    for plan in plans:
        try:
            if is_manual_takeover_active(plan["session_id"]):
                update_followup_plan_status(plan["id"], "cancelled")
                results.append({
                    "plan_id": plan["id"],
                    "session_id": plan["session_id"],
                    "cancelled": True,
                    "reason": "Manual host takeover is active.",
                })
                continue

            lead = get_lead_by_session(plan["session_id"])
            message_text = build_followup_message_from_plan(plan, lead=lead)
            cancel_reason = should_cancel_due_plan(plan, message_text, lead=lead)

            if cancel_reason:
                update_followup_plan_status(plan["id"], "cancelled")
                results.append({
                    "plan_id": plan["id"],
                    "session_id": plan["session_id"],
                    "cancelled": True,
                    "reason": cancel_reason,
                })
                continue

            outbound_id = queue_outbound_message(
                session_id=plan["session_id"],
                bot_type=plan["bot_type"],
                source_type="followup",
                source_id=plan["id"],
                message_type="text",
                message_text=message_text,
                image_url="",
                scheduled_for=None,
            )
            record_followup_offer_if_needed(plan, lead, message_text)

            mark_followup_plan_sent(plan["id"])
            update_followup_plan_status(plan["id"], "done")

            dispatch_result = None
            if dispatch_immediately:
                from bot.whatsapp_sender import dispatch_one_outbound
                dispatch_result = dispatch_one_outbound(outbound_id)

            results.append({
                "plan_id": plan["id"],
                "session_id": plan["session_id"],
                "outbound_id": outbound_id,
                "dispatch_result": dispatch_result,
            })
        except Exception as e:
            update_followup_plan_status(plan["id"], "pending")
            results.append({
                "plan_id": plan["id"],
                "session_id": plan["session_id"],
                "error": str(e),
            })

    return results
