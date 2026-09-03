from datetime import datetime, timedelta
import re

from bot.db import get_connection
from bot.lead_manager import update_lead_chat_summary
from bot.tag_manager import (
    assign_tag_to_lead,
    get_manual_tag_feedback_map,
    get_manual_tags_for_lead,
    get_tag_rows_for_lead,
    remove_auto_tags_from_lead,
)
from bot.followup_plan_manager import auto_create_followup_plan_if_missing
from bot.followup_plan_manager import cancel_pending_followup_plans, has_active_followup_plan
from bot.sales.conversion import detect_sales_intent


INTERACTION_TYPE_PRICE_DISCUSSION = "price_discussion"
INTERACTION_TYPE_TECH_CONFUSION = "tech_confusion"
INTERACTION_TYPE_HOSTING_DISCUSSION = "hosting_discussion"
INTERACTION_TYPE_DEMO_INTEREST = "demo_interest"
INTERACTION_TYPE_OFFICE_VISIT = "office_visit"
INTERACTION_TYPE_PAYMENT_PROMISE = "payment_promise"
INTERACTION_TYPE_CALLBACK_REQUEST = "callback_request"
INTERACTION_TYPE_BUSY_PAUSE = "busy_pause"
INTERACTION_TYPE_SUPPORT_GENERAL = "support_general"

SCENARIO_SEQUENCE_REASON = "scenario_followup"
TAG_SEQUENCE_REASON = "tag_followup"

SCENARIO_FOLLOWUP_SEQUENCE_MAP = {
    INTERACTION_TYPE_PRICE_DISCUSSION: [
        ("5m", timedelta(minutes=5), "normal"),
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "high"),
        ("2d", timedelta(days=2), "high"),
        ("4d", timedelta(days=4), "high"),
        ("1w", timedelta(days=7), "high"),
    ],
    INTERACTION_TYPE_TECH_CONFUSION: [
        ("5m", timedelta(minutes=5), "normal"),
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "normal"),
        ("1w", timedelta(days=7), "high"),
    ],
    INTERACTION_TYPE_HOSTING_DISCUSSION: [
        ("5m", timedelta(minutes=5), "normal"),
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "normal"),
        ("1w", timedelta(days=7), "high"),
    ],
    INTERACTION_TYPE_DEMO_INTEREST: [
        ("5m", timedelta(minutes=5), "normal"),
        ("10m", timedelta(minutes=10), "normal"),
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "high"),
        ("1w", timedelta(days=7), "high"),
    ],
    INTERACTION_TYPE_OFFICE_VISIT: [
        ("1h", timedelta(hours=1), "normal"),
        ("2d", timedelta(days=2), "normal"),
        ("3d", timedelta(days=3), "normal"),
        ("1w", timedelta(days=7), "normal"),
    ],
    INTERACTION_TYPE_PAYMENT_PROMISE: [
        ("at_promise", timedelta(minutes=0), "high"),
        ("5m", timedelta(hours=6), "normal"),
        ("1h", timedelta(days=1), "normal"),
        ("1d", timedelta(days=3), "high"),
        ("1w", timedelta(days=7), "high"),
    ],
    INTERACTION_TYPE_CALLBACK_REQUEST: [],
    INTERACTION_TYPE_BUSY_PAUSE: [],
}

TAG_FOLLOWUP_SEQUENCE_MAP = {
    "price_sensitive": [
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "high"),
        ("2d", timedelta(days=2), "high"),
        ("4d", timedelta(days=4), "high"),
        ("1w", timedelta(days=7), "high"),
    ],
    "demo_interested": [
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "high"),
        ("1w", timedelta(days=7), "high"),
    ],
    "facebook_seller": [
        ("1d", timedelta(days=1), "normal"),
    ],
    "budget_concern": [
        ("1d", timedelta(days=1), "high"),
        ("2d", timedelta(days=2), "high"),
        ("4d", timedelta(days=4), "high"),
        ("1w", timedelta(days=7), "high"),
    ],
    "trust_issue": [
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "normal"),
        ("1w", timedelta(days=7), "normal"),
    ],
    "hosting_concern": [
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "normal"),
    ],
    "tech_confused": [
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "normal"),
    ],
    "custom_design_interest": [
        ("1h", timedelta(hours=1), "normal"),
        ("1d", timedelta(days=1), "normal"),
    ],
    "will_visit_office": [
        ("2d", timedelta(days=2), "normal"),
        ("3d", timedelta(days=3), "normal"),
    ],
    "wants_human_call": [
        ("1h", timedelta(hours=1), "normal"),
    ],
}

WEAK_FOLLOWUP_REASONS = {
    "first_message_only",
    "stopped_replying",
    "interested_but_inactive",
    "after_1_week",
    "after_1_month",
    "after_eid",
    "janabo",
    "demo_pending",
    "call_back_later",
    "price_sensitive_followup",
}

SCENARIO_PRIMARY_TAG_MAP = {
    INTERACTION_TYPE_PRICE_DISCUSSION: "price_sensitive",
    INTERACTION_TYPE_TECH_CONFUSION: "tech_confused",
    INTERACTION_TYPE_HOSTING_DISCUSSION: "hosting_concern",
    INTERACTION_TYPE_DEMO_INTEREST: "demo_interested",
    INTERACTION_TYPE_OFFICE_VISIT: "will_visit_office",
    INTERACTION_TYPE_PAYMENT_PROMISE: "payment_intent",
    INTERACTION_TYPE_CALLBACK_REQUEST: "wants_human_call",
}

COMBINED_SALES_FOLLOWUP_DEFAULTS = {
    "combined_sales_followup": (timedelta(days=1), "normal"),
    "after_1_week": (timedelta(days=7), "high"),
    "after_1_month": (timedelta(days=30), "high"),
    "after_eid": (timedelta(days=14), "high"),
    "will_visit_office": (timedelta(days=2), "normal"),
    "janabo": (timedelta(days=1), "normal"),
    "demo_pending": (timedelta(days=1), "high"),
    "call_back_later": (timedelta(days=1), "normal"),
    "price_sensitive_followup": (timedelta(hours=2), "high"),
}

PAYMENT_PENDING_FOLLOWUP_SEQUENCE = [
    ("5m", timedelta(minutes=5), "high"),
    ("1h", timedelta(hours=1), "high"),
]

SMART_FOLLOWUP_WINDOWS = [
    (10, 20),
    (13, 40),
    (16, 15),
    (20, 10),
]


def _safe_lower(text: str) -> str:
    return (text or "").strip().lower()


def _parse_sqlite_datetime(value: str):
    """
    Parse SQLite datetime string safely.
    Example:
    2026-03-27 12:30:45
    """
    if not value:
        return None

    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _fetch_recent_user_message_hours(session_id: str, bot_type: str, limit: int = 12):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT created_at
            FROM messages
            WHERE session_id = ?
              AND bot_type = ?
              AND role = 'user'
            ORDER BY id DESC
            LIMIT ?
        """, (session_id, bot_type, limit))
        rows = cursor.fetchall()

    hours = []
    for row in rows:
        created_at = _parse_sqlite_datetime(row["created_at"])
        if created_at:
            hours.append(created_at.hour)
    return list(reversed(hours))


def _fetch_recent_followup_window_indexes(session_id: str, bot_type: str, limit: int = 12):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT scheduled_for
            FROM followup_plans
            WHERE session_id = ?
              AND bot_type = ?
              AND scheduled_for IS NOT NULL
            ORDER BY id DESC
            LIMIT ?
        """, (session_id, bot_type, limit))
        rows = cursor.fetchall()

    indexes = []
    for row in rows:
        scheduled_for = _parse_sqlite_datetime(row["scheduled_for"])
        if not scheduled_for:
            continue
        closest_index = min(
            range(len(SMART_FOLLOWUP_WINDOWS)),
            key=lambda idx: abs((SMART_FOLLOWUP_WINDOWS[idx][0] * 60 + SMART_FOLLOWUP_WINDOWS[idx][1]) - (scheduled_for.hour * 60 + scheduled_for.minute)),
        )
        indexes.append(closest_index)
    return indexes


def _preferred_window_index_from_history(session_id: str, bot_type: str) -> int:
    user_hours = _fetch_recent_user_message_hours(session_id, bot_type)
    if user_hours:
        average_hour = round(sum(user_hours) / max(len(user_hours), 1))
        return min(
            range(len(SMART_FOLLOWUP_WINDOWS)),
            key=lambda idx: abs(SMART_FOLLOWUP_WINDOWS[idx][0] - average_hour),
        )
    return abs(hash(f"{session_id}:{bot_type}")) % len(SMART_FOLLOWUP_WINDOWS)


def _pick_smart_followup_datetime(
    session_id: str,
    bot_type: str,
    step_code: str,
    anchor_time: datetime,
    raw_target: datetime,
):
    preferred_index = _preferred_window_index_from_history(session_id, bot_type)
    used_indexes = _fetch_recent_followup_window_indexes(session_id, bot_type)

    daily_steps = [item for item in used_indexes if item is not None]
    rotation_seed = len(daily_steps)
    candidate_order = []
    for offset in range(len(SMART_FOLLOWUP_WINDOWS)):
        candidate_order.append((preferred_index + rotation_seed + offset) % len(SMART_FOLLOWUP_WINDOWS))

    if daily_steps:
        last_used = daily_steps[0]
        candidate_order = sorted(
            candidate_order,
            key=lambda idx: (idx == last_used, candidate_order.index(idx)),
        )

    step_text = _safe_lower(step_code)
    if step_text in {"1w", "after_1_week"} and len(candidate_order) > 1:
        candidate_order = candidate_order[1:] + candidate_order[:1]

    now = datetime.now()
    for index in candidate_order:
        hour, minute = SMART_FOLLOWUP_WINDOWS[index]
        candidate = raw_target.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= anchor_time:
            candidate += timedelta(hours=2)
        if candidate <= now:
            continue
        return candidate

    fallback_hour, fallback_minute = SMART_FOLLOWUP_WINDOWS[candidate_order[0] if candidate_order else preferred_index]
    fallback = raw_target.replace(hour=fallback_hour, minute=fallback_minute, second=0, microsecond=0)
    if fallback <= now:
        fallback = now + timedelta(minutes=30)
    return fallback


def resolve_followup_schedule_time(
    session_id: str,
    bot_type: str,
    step_code: str,
    delta: timedelta,
    anchor_time: datetime,
):
    raw_target = anchor_time + delta
    if delta < timedelta(hours=12):
        return raw_target
    return _pick_smart_followup_datetime(
        session_id=session_id,
        bot_type=bot_type,
        step_code=step_code,
        anchor_time=anchor_time,
        raw_target=raw_target,
    )


def _parse_clock_hour_minute(text: str):
    match = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", text)
    if not match:
        return None

    hour = int(match.group(1))
    minute = int(match.group(2) or "0")
    suffix = (match.group(3) or "").lower()

    if suffix == "pm" and hour < 12:
        hour += 12
    elif suffix == "am" and hour == 12:
        hour = 0

    lowered = (text or "").lower()
    if any(marker in lowered for marker in ["sondha", "সন্ধ্যা", "সন্ধায়", "সন্ধ্যায়", "bikal", "বিকাল", "evening"]):
        if 1 <= hour <= 11:
            hour += 12
    elif any(marker in lowered for marker in ["raat", "রাত", "রাতে", "night"]):
        if 1 <= hour <= 11:
            hour += 12
    elif any(marker in lowered for marker in ["dupur", "দুপুর", "দুপুরে", "noon", "afternoon"]):
        if 1 <= hour <= 11:
            hour += 12
    elif any(marker in lowered for marker in ["bela", "বেলা", "sokal", "সকাল", "সকালে", "morning"]):
        if 1 <= hour <= 11:
            hour = hour

    if hour > 23 or minute > 59:
        return None

    return hour, minute


def _infer_daypart_default_hour(text: str) -> int | None:
    lowered = _safe_lower(text)
    if any(marker in lowered for marker in ["sondha", "সন্ধ্যা", "সন্ধায়", "সন্ধ্যায়", "evening"]):
        return 18
    if any(marker in lowered for marker in ["bikal", "বিকাল", "afternoon"]):
        return 16
    if any(marker in lowered for marker in ["raat", "রাত", "রাতে", "night"]):
        return 20
    if any(marker in lowered for marker in ["dupur", "দুপুর", "দুপুরে", "noon"]):
        return 14
    if any(marker in lowered for marker in ["sokal", "সকাল", "সকালে", "morning"]):
        return 10
    return None


def detect_promised_payment_at(user_message: str):
    """
    Best-effort parsing for promised payment time.
    Supports simple relative and clock-based phrases.
    """
    text = _safe_lower(user_message)

    if not text:
        return None

    now = datetime.now()

    normalized_digits = text.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    day_match = re.search(
        r"(?:\b(?:after|in)\s+)?(\d{1,2})\s*(?:day|days|din|দিন)\s*(?:por|pore|পর|পরে)?",
        normalized_digits,
    )
    if day_match and any(
        marker in normalized_digits
        for marker in ("after", "in ", "por", "pore", "পর", "পরে")
    ):
        days = int(day_match.group(1))
        if 1 <= days <= 90:
            target = now + timedelta(days=days)
            return target.replace(hour=10, minute=0, second=0, microsecond=0)

    minute_match = re.search(r"\b(?:after|in)\s+(\d{1,3})\s*(?:min|minute|minutes)\b", text)
    if minute_match:
        minutes = int(minute_match.group(1))
        return now + timedelta(minutes=minutes)

    hour_match = re.search(r"\b(?:after|in)\s+(\d{1,2})\s*(?:hour|hours|hr|hrs)\b", text)
    if hour_match:
        hours = int(hour_match.group(1))
        return now + timedelta(hours=hours)

    bangla_minute_match = re.search(r"(\d{1,3})\s*(?:মিনিট|মিনিট পরে)", text)
    if bangla_minute_match and ("পরে" in text or "পর" in text):
        minutes = int(bangla_minute_match.group(1))
        return now + timedelta(minutes=minutes)

    bangla_hour_match = re.search(r"(\d{1,2})\s*(?:ঘন্টা|ঘণ্টা|ঘন্টা পরে|ঘণ্টা পরে)", text)
    if bangla_hour_match and ("পরে" in text or "পর" in text):
        hours = int(bangla_hour_match.group(1))
        return now + timedelta(hours=hours)

    if "tomorrow" in text or "আগামীকাল" in text or "কাল" in text:
        parsed_time = _parse_clock_hour_minute(text)
        tomorrow = now + timedelta(days=1)
        if parsed_time:
            hour, minute = parsed_time
            return tomorrow.replace(hour=hour, minute=minute, second=0, microsecond=0)
        daypart_hour = _infer_daypart_default_hour(text)
        if daypart_hour is not None:
            return tomorrow.replace(hour=daypart_hour, minute=0, second=0, microsecond=0)
        return tomorrow.replace(hour=10, minute=0, second=0, microsecond=0)

    if "today" in text or "আজ" in text:
        parsed_time = _parse_clock_hour_minute(text)
        if parsed_time:
            hour, minute = parsed_time
            candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if candidate < now:
                candidate += timedelta(days=1)
            return candidate
        daypart_hour = _infer_daypart_default_hour(text)
        if daypart_hour is not None:
            candidate = now.replace(hour=daypart_hour, minute=0, second=0, microsecond=0)
            if candidate < now:
                candidate += timedelta(days=1)
            return candidate

    parsed_time = _parse_clock_hour_minute(text)
    if parsed_time:
        hour, minute = parsed_time
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate < now:
            candidate += timedelta(days=1)
        return candidate

    if any(keyword in text for keyword in [
        "later today",
        "today payment",
        "আজকেই",
        "আজ payment",
        "এখন না পরে",
    ]):
        return now + timedelta(hours=2)

    return None


def detect_tags_from_message(user_message: str, bot_type: str = "sales"):
    """
    Detect tags from latest user message.

    Returns a set of tag names.
    """
    text = _safe_lower(user_message)
    tags = set()

    # Sales-related tags
    if any(keyword in text for keyword in ["price", "cost", "package", "plan", "দাম", "কত", "প্ল্যান", "প্যাকেজ"]):
        tags.add("price_sensitive")

    if any(keyword in text for keyword in ["demo", "ডেমো", "trial", "try"]):
        tags.add("demo_interested")

    if any(keyword in text for keyword in ["facebook", "fb", "ফেসবুক"]):
        tags.add("facebook_seller")

    if any(keyword in text for keyword in ["eid", "ঈদ", "ইদ"]):
        tags.add("after_eid")

    if "janabo" in text or "জানাবো" in text or "পরে জানাবো" in text:
        tags.add("janabo")

    if any(keyword in text for keyword in ["office", "অফিস", "visit office", "office e ashbo", "office যাব"]):
        tags.add("will_visit_office")

    if any(keyword in text for keyword in ["call later", "পরে কল", "পরে কথা", "later"]):
        tags.add("call_back_later")

    if any(keyword in text for keyword in ["website korte chai", "start korte chai", "signup", "start now", "করতে চাই"]):
        tags.add("high_intent")

    # Support-specific tag
    if bot_type == "support":
        tags.add("support_active")

    return tags


def _get_full_conversation_rows(session_id: str, bot_type: str):
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT role, content, created_at
            FROM messages
            WHERE session_id = ? AND bot_type = ?
            ORDER BY id ASC
        """, (session_id, bot_type))

        return [dict(row) for row in cursor.fetchall()]


def _extract_user_messages(rows):
    return [row["content"] for row in rows if row.get("role") == "user"]


def build_chat_summary_from_history(session_id: str, bot_type: str):
    rows = _get_full_conversation_rows(session_id, bot_type)
    user_messages = _extract_user_messages(rows)
    combined = " ".join(user_messages).strip()
    lowered = _safe_lower(combined)

    if not lowered:
        return "এখনও meaningful chat history পাওয়া যায়নি।"

    signals = []

    if any(word in lowered for word in ["price", "দাম", "কত", "package", "plan", "budget"]):
        signals.append("client price বা package নিয়ে আগ্রহী")
    if any(word in lowered for word in ["demo", "ডেমো", "see demo", "watch demo"]):
        signals.append("client demo দেখতে চেয়েছে")
    if any(word in lowered for word in ["facebook", "fb", "ফেসবুক"]):
        signals.append("client Facebook-based selling করছে বা করেছে")
    if any(word in lowered for word in ["hosting", "হোস্টিং", "cpanel", "server"]):
        signals.append("client hosting নিয়ে concern দেখিয়েছে")
    if any(word in lowered for word in ["react", "laravel", "next", "technology", "wordpress"]):
        signals.append("client technology comparison বা confusion দেখিয়েছে")
    if any(word in lowered for word in ["office", "অফিস", "visit"]):
        signals.append("client office visit বা in-person discussion-এ interested")
    if any(word in lowered for word in ["payment", "পেমেন্ট", "bkash", "nagad"]):
        signals.append("client payment intent বা payment discussion করেছে")
    if any(word in lowered for word in ["custom", "design", "reference", "রেফারেন্স", "ডিজাইন"]):
        signals.append("client customization বা reference design নিয়ে কথা বলেছে")
    if any(word in lowered for word in ["support", "problem", "issue", "সমস্যা"]):
        signals.append("client support/help oriented query দিয়েছে")

    if not signals:
        signals.append("client general business enquiry করেছে")

    return " | ".join(signals[:6])


def detect_tags_from_full_chat(session_id: str, bot_type: str = "sales"):
    rows = _get_full_conversation_rows(session_id, bot_type)
    user_messages = _extract_user_messages(rows)
    combined = " ".join(user_messages).strip()
    text = _safe_lower(combined)

    if not text:
        return set()

    tags = set()

    if any(keyword in text for keyword in ["price", "cost", "package", "plan", "দাম", "কত", "প্যাকেজ", "প্ল্যান"]):
        tags.add("price_sensitive")

    if any(keyword in text for keyword in ["demo", "ডেমো", "trial", "দেখতে চাই", "see demo", "watch demo"]):
        tags.add("demo_interested")

    if any(keyword in text for keyword in ["facebook", "fb", "ফেসবুক", "page", "পেইজ"]):
        tags.add("facebook_seller")

    if any(keyword in text for keyword in ["office", "অফিস", "visit", "অফিসে আসবো", "অফিসে যাব"]):
        tags.add("will_visit_office")

    if any(keyword in text for keyword in ["payment", "পেমেন্ট", "bkash", "nagad", "merchant"]):
        tags.add("payment_intent")

    if any(keyword in text for keyword in ["hosting", "হোস্টিং", "cloud hosting", "shared hosting", "cpanel"]):
        tags.add("hosting_concern")

    if any(keyword in text for keyword in ["react", "laravel", "next", "wordpress", "technology", "tech stack"]):
        tags.add("tech_confused")

    if any(keyword in text for keyword in ["custom", "customize", "reference", "রেফারেন্স", "ডিজাইন", "ui"]):
        tags.add("custom_design_interest")

    if any(keyword in text for keyword in ["call", "phone", "কল", "ফোনে কথা", "call me", "phone a kotha"]):
        tags.add("wants_human_call")

    if any(keyword in text for keyword in ["janabo", "জানাবো", "পরে জানাবো", "later"]):
        tags.add("followup_later")

    if any(keyword in text for keyword in ["budget kom", "কম খরচ", "কম বাজেট", "discount", "অফার", "ডিসকাউন্ট"]):
        tags.add("budget_concern")

    if any(keyword in text for keyword in ["trust", "ভরসা", "হাওয়া", "real", "fake"]):
        tags.add("trust_issue")

    if any(keyword in text for keyword in ["ready", "start now", "package nibo", "করতে চাই", "নিবো", "শুরু করবো"]):
        tags.add("high_intent")

    if bot_type == "support":
        tags.add("support_active")

    return tags


def sync_lead_tags_from_history(session_id: str, bot_type: str = "sales"):
    chat_summary = build_chat_summary_from_history(session_id, bot_type)
    auto_tags = detect_tags_from_full_chat(session_id, bot_type=bot_type)
    manual_tags = set(get_manual_tags_for_lead(session_id))
    manual_feedback_map = get_manual_tag_feedback_map(session_id)

    suppressed_auto_tags = {
        tag_name
        for tag_name, item in manual_feedback_map.items()
        if item.get("action") == "remove"
    }

    auto_tags = {
        tag_name
        for tag_name in auto_tags
        if tag_name not in suppressed_auto_tags
    }

    remove_auto_tags_from_lead(session_id)

    for tag_name in sorted(auto_tags):
        assign_tag_to_lead(
            session_id=session_id,
            tag_name=tag_name,
            source="auto",
            confidence=0.8,
            note="Auto-detected from full chat history",
        )

    update_lead_chat_summary(session_id, chat_summary)

    final_rows = get_tag_rows_for_lead(session_id)
    return {
        "chat_summary": chat_summary,
        "auto_tags": sorted(auto_tags),
        "manual_tags": sorted(manual_tags),
        "suppressed_auto_tags": sorted(suppressed_auto_tags),
        "final_tags": [row["tag_name"] for row in final_rows],
        "tag_rows": final_rows,
    }


def detect_interaction_type(user_message: str, bot_type: str = "sales") -> str:
    """
    Detect the most relevant conversation scenario for follow-up planning.
    """
    text = _safe_lower(user_message)

    if not text:
        return ""

    if any(keyword in text for keyword in [
        "busy", "byasto", "ব্যস্ত", "ekhon busy", "এখন busy", "এখন ব্যস্ত", "ekhon na",
        "এখন না", "not now", "disturb", "pore kotha hobe", "পরে কথা হবে",
    ]):
        return INTERACTION_TYPE_BUSY_PAUSE

    if any(keyword in text for keyword in [
        "call diben", "call dienen", "call dien", "call korben", "কল দিবেন", "কল দিবেন",
        "কল করবেন", "phone diben", "phone korben", "ফোন দিবেন", "ফোন করবেন",
        "kal call", "কাল call", "tomorrow call", "call arrange", "call back",
    ]):
        return INTERACTION_TYPE_CALLBACK_REQUEST

    if any(keyword in text for keyword in [
        "payment korbo",
        "payment dibo",
        "payment debo",
        "bkash korbo",
        "nagad korbo",
        "send money",
        "pay later",
        "pay korbo",
        "payment today",
        "পেমেন্ট করবো",
        "পেমেন্ট দিবো",
        "পেমেন্ট দেবো",
        "বিকাশ করবো",
        "নগদ করবো",
    ]):
        return INTERACTION_TYPE_PAYMENT_PROMISE

    if any(keyword in text for keyword in [
        "office",
        "visit office",
        "office e ashbo",
        "office যাব",
        "অফিস",
        "অফিসে আসবো",
        "অফিসে যাব",
    ]):
        return INTERACTION_TYPE_OFFICE_VISIT

    if any(keyword in text for keyword in [
        "hosting",
        "cloud hosting",
        "shared hosting",
        "cpanel",
        "server",
        "hostinger",
        "namecheap",
        "own hosting",
        "নিজের হোস্টিং",
        "হোস্টিং",
        "সার্ভার",
    ]):
        return INTERACTION_TYPE_HOSTING_DISCUSSION

    if any(keyword in text for keyword in [
        "react",
        "next",
        "nextjs",
        "next.js",
        "laravel",
        "technology",
        "tech stack",
        "frontend",
        "backend",
    ]):
        return INTERACTION_TYPE_TECH_CONFUSION

    if any(keyword in text for keyword in [
        "demo",
        "trial",
        "try",
        "see demo",
        "watch demo",
        "ডেমো",
        "ট্রায়াল",
        "দেখতে চাই",
    ]):
        return INTERACTION_TYPE_DEMO_INTEREST

    if any(keyword in text for keyword in [
        "price",
        "cost",
        "package",
        "plan",
        "budget",
        "discount",
        "offer",
        "দাম",
        "কত",
        "প্যাকেজ",
        "প্ল্যান",
        "অফার",
        "ডিসকাউন্ট",
    ]):
        return INTERACTION_TYPE_PRICE_DISCUSSION

    if bot_type == "support":
        return INTERACTION_TYPE_SUPPORT_GENERAL

    return ""


def detect_followup_rules_from_message(user_message: str, bot_type: str = "sales"):
    """
    Detect follow-up plans directly from user message.

    Returns list of dict:
    [
        {
            "reason": "...",
            "note": "...",
            "scheduled_for": "... or None",
            "priority": "normal/high"
        }
    ]
    """
    text = _safe_lower(user_message)
    results = []

    now = datetime.now()

    # After 1 week
    if any(keyword in text for keyword in [
        "1 week", "one week", "next week", "week por", "1 সপ্তাহ", "এক সপ্তাহ", "সপ্তাহ পরে"
    ]):
        results.append({
            "reason": "after_1_week",
            "note": "Auto-detected from user message: follow up after 1 week",
            "scheduled_for": (now + timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S"),
            "priority": "high",
        })

    # After 1 month
    if any(keyword in text for keyword in [
        "1 month", "one month", "month por", "1 মাস", "এক মাস", "মাস পরে", "next month"
    ]):
        results.append({
            "reason": "after_1_month",
            "note": "Auto-detected from user message: follow up after 1 month",
            "scheduled_for": (now + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S"),
            "priority": "high",
        })

    # After Eid
    if any(keyword in text for keyword in [
        "eid", "ঈদ", "ইদ", "eid er por", "ঈদের পর", "ইদের পর"
    ]):
        results.append({
            "reason": "after_eid",
            "note": "Auto-detected from user message: follow up after Eid",
            "scheduled_for": None,
            "priority": "high",
        })

    # Office visit
    if any(keyword in text for keyword in [
        "office", "অফিস", "office e ashbo", "অফিসে আসবো", "visit office"
    ]):
        results.append({
            "reason": "will_visit_office",
            "note": "Auto-detected from user message: client said they will visit office",
            "scheduled_for": None,
            "priority": "high",
        })

    # Janabo
    if "janabo" in text or "জানাবো" in text or "পরে জানাবো" in text:
        results.append({
            "reason": "janabo",
            "note": "Auto-detected from user message: client said they will inform later",
            "scheduled_for": None,
            "priority": "normal",
        })

    # Demo pending
    if any(keyword in text for keyword in ["demo", "ডেমো", "demo dekhbo", "ডেমো দেখবো"]):
        results.append({
            "reason": "demo_pending",
            "note": "Auto-detected from user message: demo interest found",
            "scheduled_for": None,
            "priority": "high",
        })

    # Call back later
    if any(keyword in text for keyword in [
        "call later", "পরে কল", "পরে কথা", "later", "not now", "এখন না"
    ]):
        results.append({
            "reason": "call_back_later",
            "note": "Auto-detected from user message: callback later requested",
            "scheduled_for": None,
            "priority": "normal",
        })

    # Price-sensitive follow-up
    if any(keyword in text for keyword in ["price", "cost", "দাম", "কত", "budget", "কম খরচ"]):
        results.append({
            "reason": "price_sensitive_followup",
            "note": "Auto-detected from user message: price-sensitive lead",
            "scheduled_for": None,
            "priority": "normal",
        })

    # Support unresolved
    if bot_type == "support":
        results.append({
            "reason": "support_unresolved",
            "note": "Auto-detected from support conversation",
            "scheduled_for": None,
            "priority": "high",
        })

    return results


def _build_combined_sales_followup_note(
    user_message: str,
    interaction_type: str,
    final_tags: list[str] | None = None,
) -> str:
    text = _safe_lower(user_message)
    note_parts = []

    if interaction_type:
        note_parts.append(f"interaction={interaction_type}")

    if any(marker in text for marker in ["price", "দাম", "package", "plan", "budget", "offer"]):
        note_parts.append("topic=price")
    if any(marker in text for marker in ["demo", "ডেমো", "theme", "reference"]):
        note_parts.append("topic=demo")
    if any(marker in text for marker in ["trust", "proof", "real client", "ভরসা", "বিশ্বাস"]):
        note_parts.append("topic=trust")
    if any(marker in text for marker in ["payment", "পেমেন্ট", "gateway", "bkash", "nagad"]):
        note_parts.append("topic=payment")

    final_tags = [tag for tag in (final_tags or []) if tag]
    if final_tags:
        note_parts.append(f"tags={','.join(sorted(set(final_tags))[:4])}")

    return ";".join(note_parts[:6]) or "topic=general"


def _select_combined_sales_followup_rule(
    user_message: str,
    interaction_type: str,
    followup_rules: list[dict],
    final_tags: list[str] | None = None,
):
    now = datetime.now()
    text = _safe_lower(user_message)
    meaningful_tags = {"price_sensitive", "demo_interested", "trust_issue", "budget_concern", "high_intent", "hosting_concern", "tech_confused"}
    if (
        not (followup_rules or [])
        and not interaction_type
        and not any(tag in meaningful_tags for tag in (final_tags or []))
    ):
        return None
    if len(text.split()) <= 4 and not any(token in text for token in ["price", "package", "demo", "payment", "offer", "website", "business", "ডেমো", "পেমেন্ট", "প্যাকেজ", "ওয়েবসাইট", "ওয়েবসাইট"]):
        return None

    explicit_reason_priority = [
        "after_1_month",
        "after_1_week",
        "after_eid",
        "will_visit_office",
        "call_back_later",
        "janabo",
        "demo_pending",
        "price_sensitive_followup",
    ]

    rules_by_reason = {item["reason"]: item for item in (followup_rules or []) if item.get("reason")}
    for reason in explicit_reason_priority:
        item = rules_by_reason.get(reason)
        if not item:
            continue
        schedule = item.get("scheduled_for")
        if not schedule:
            delta, _priority = COMBINED_SALES_FOLLOWUP_DEFAULTS.get(reason, (timedelta(days=1), "normal"))
            schedule = (now + delta).strftime("%Y-%m-%d %H:%M:%S")
        return {
            "reason": reason,
            "note": item.get("note") or _build_combined_sales_followup_note(user_message, interaction_type, final_tags),
            "scheduled_for": schedule,
            "priority": item.get("priority") or COMBINED_SALES_FOLLOWUP_DEFAULTS.get(reason, (timedelta(days=1), "normal"))[1],
        }

    delta, priority = COMBINED_SALES_FOLLOWUP_DEFAULTS["combined_sales_followup"]
    if interaction_type in {INTERACTION_TYPE_DEMO_INTEREST, INTERACTION_TYPE_OFFICE_VISIT}:
        delta = timedelta(days=1)
        priority = "high"
    elif interaction_type in {INTERACTION_TYPE_PRICE_DISCUSSION, INTERACTION_TYPE_TECH_CONFUSION, INTERACTION_TYPE_HOSTING_DISCUSSION}:
        delta = timedelta(days=1)
        priority = "normal"

    if any(tag in set(final_tags or []) for tag in ["high_intent", "price_sensitive", "demo_interested", "trust_issue"]):
        priority = "high"

    return {
        "reason": "combined_sales_followup",
        "note": _build_combined_sales_followup_note(user_message, interaction_type, final_tags),
        "scheduled_for": (now + delta).strftime("%Y-%m-%d %H:%M:%S"),
        "priority": priority,
    }


def _create_payment_pending_followups(
    session_id: str,
    bot_type: str,
    base_time: datetime | None = None,
):
    created = []
    anchor_time = base_time or datetime.now()
    cancel_pending_followup_plans(session_id=session_id, bot_type=bot_type)

    for step_code, delta, priority in PAYMENT_PENDING_FOLLOWUP_SEQUENCE:
        scheduled_at = anchor_time + delta
        note = f"step={step_code};anchor=payment_pending"
        plan_id = auto_create_followup_plan_if_missing(
            session_id=session_id,
            bot_type=bot_type,
            reason="payment_pending_followup",
            note=note,
            scheduled_for=scheduled_at.strftime("%Y-%m-%d %H:%M:%S"),
            priority=priority,
        )
        if plan_id:
            created.append({
                "plan_id": plan_id,
                "reason": "payment_pending_followup",
                "step": step_code,
            })
    return created


def get_followup_reasons_to_cancel_for_new_intent(
    user_message: str,
    bot_type: str = "sales",
    memory: dict | None = None,
):
    memory = memory or {}
    reasons = {"scenario_followup", "tag_followup"}
    text = _safe_lower(user_message)

    if bot_type != "sales":
        reasons.update({"first_message_only", "stopped_replying", "interested_but_inactive"})
        return sorted(reasons)

    intent_info = detect_sales_intent(user_message)
    intents = set(intent_info.get("intents") or [])
    primary = _safe_lower(intent_info.get("primary_intent") or "")
    stage = _safe_lower(memory.get("sales_stage") or "")
    next_action = _safe_lower(memory.get("next_best_action") or "")
    looks_like_payment_or_start = any(marker in text for marker in [
        "payment", "bkash", "nagad", "merchant", "number den", "num den", "payment kivabe",
        "process", "registration", "start korte chai", "akhon start", "nibo", "nite chai",
        "shuru korte chai", "kivabe nibo", "ki vabe nibo", "ready", "payment step",
        "order korte chai", "ekhon nebo", "ajkei nibo",
    ])
    looks_like_demo_or_proof = any(marker in text for marker in [
        "demo", "video", "admin panel", "live client", "client link", "website link",
        "proof", "real client", "dekhbo", "dekhan", "reference", "case study",
        "success story", "portfolio", "about page", "trade license", "dbid",
    ])
    looks_like_human = any(marker in text for marker in [
        "call", "phone", "representative", "human", "office", "dekha korbo", "office ashbo",
        "office jabo", "call den", "phone den", "representative lagbe",
    ])
    looks_like_offer_negotiation = any(marker in text for marker in [
        "offer", "discount", "best price", "last price", "kom hobe", "aro kom",
        "special offer", "yearly", "barshik", "বার্ষিক", "ডিসকাউন্ট",
    ])

    if (
        primary in {"payment", "start_intent", "human_contact"}
        or intents & {"payment", "start_intent", "human_contact"}
        or stage in {"hot_lead", "handoff_needed"}
        or next_action in {"payment_or_sales_handoff", "connect_human_closer"}
        or looks_like_payment_or_start
        or looks_like_human
    ):
        reasons.update(WEAK_FOLLOWUP_REASONS | {"will_visit_office", "trust_issue"})
    elif primary in {"demo", "trust_proof"} or intents & {"demo", "trust_proof"} or looks_like_demo_or_proof:
        reasons.update({
            "first_message_only",
            "stopped_replying",
            "interested_but_inactive",
            "janabo",
            "call_back_later",
            "after_1_week",
            "after_1_month",
            "after_eid",
            "price_sensitive_followup",
        })
    elif (
        primary in {"price", "package", "renewal", "product_count"}
        or intents & {"price", "package", "renewal", "product_count"}
        or looks_like_offer_negotiation
    ):
        reasons.update({
            "first_message_only",
            "stopped_replying",
            "interested_but_inactive",
            "janabo",
            "call_back_later",
            "after_1_week",
            "after_1_month",
            "after_eid",
            "demo_pending",
        })
    elif intent_info.get("objection") in {"trust", "price", "technical", "feature", "monthly_commitment", "competitor"}:
        reasons.update({
            "first_message_only",
            "stopped_replying",
            "interested_but_inactive",
            "janabo",
            "call_back_later",
        })

    return sorted(reasons)


def build_scenario_followup_note(interaction_type: str, step_code: str) -> str:
    return f"scenario={interaction_type};step={step_code}"


def build_tag_followup_note(tag_name: str, step_code: str) -> str:
    return f"tag={tag_name};step={step_code}"


def create_scenario_followup_sequence(
    session_id: str,
    bot_type: str,
    interaction_type: str,
    base_time: datetime = None,
):
    """
    Create a standard multi-step follow-up sequence for a detected scenario.
    Uses placeholder template steps for now; content will be finalized later.
    """
    sequence = SCENARIO_FOLLOWUP_SEQUENCE_MAP.get(interaction_type, [])
    if not sequence:
        return []

    created = []
    anchor_time = base_time or datetime.now()

    for step_code, delta, priority in sequence:
        note = build_scenario_followup_note(interaction_type, step_code)
        scheduled_at = resolve_followup_schedule_time(
            session_id=session_id,
            bot_type=bot_type,
            step_code=step_code,
            delta=delta,
            anchor_time=anchor_time,
        )
        scheduled_for = scheduled_at.strftime("%Y-%m-%d %H:%M:%S")

        plan_id = auto_create_followup_plan_if_missing(
            session_id=session_id,
            bot_type=bot_type,
            reason=SCENARIO_SEQUENCE_REASON,
            note=note,
            scheduled_for=scheduled_for,
            priority=priority,
        )

        if plan_id:
            created.append({
                "plan_id": plan_id,
                "reason": SCENARIO_SEQUENCE_REASON,
                "interaction_type": interaction_type,
                "step": step_code,
                "scheduled_for": scheduled_for,
            })

    return created


def create_tag_followup_sequences(
    session_id: str,
    bot_type: str,
    tag_names: list[str],
    base_time: datetime = None,
):
    created = []
    anchor_time = base_time or datetime.now()

    for tag_name in tag_names:
        sequence = TAG_FOLLOWUP_SEQUENCE_MAP.get(tag_name, [])
        for step_code, delta, priority in sequence:
            note = build_tag_followup_note(tag_name, step_code)
            scheduled_at = resolve_followup_schedule_time(
                session_id=session_id,
                bot_type=bot_type,
                step_code=step_code,
                delta=delta,
                anchor_time=anchor_time,
            )
            scheduled_for = scheduled_at.strftime("%Y-%m-%d %H:%M:%S")

            plan_id = auto_create_followup_plan_if_missing(
                session_id=session_id,
                bot_type=bot_type,
                reason=TAG_SEQUENCE_REASON,
                note=note,
                scheduled_for=scheduled_for,
                priority=priority,
            )

            if plan_id:
                created.append({
                    "plan_id": plan_id,
                    "reason": TAG_SEQUENCE_REASON,
                    "tag_name": tag_name,
                    "step": step_code,
                    "scheduled_for": scheduled_for,
                })

    return created


def apply_automatic_tags_and_followups(session_id: str, bot_type: str, user_message: str):
    """
    Apply automatic tags and follow-up plans for one incoming user message.

    Returns:
    {
        "tags_added": [...],
        "plans_created": [...]
    }
    """
    tags_added = []
    plans_created = []
    interaction_type = detect_interaction_type(user_message, bot_type=bot_type)
    base_time = None
    if interaction_type == INTERACTION_TYPE_PAYMENT_PROMISE:
        base_time = detect_promised_payment_at(user_message)

    tag_sync = sync_lead_tags_from_history(session_id=session_id, bot_type=bot_type)
    tags_added.extend(tag_sync["auto_tags"])
    followup_rules = detect_followup_rules_from_message(user_message, bot_type=bot_type)

    if bot_type == "sales":
        if interaction_type == INTERACTION_TYPE_PAYMENT_PROMISE:
            plans_created.extend(
                _create_payment_pending_followups(
                    session_id=session_id,
                    bot_type=bot_type,
                    base_time=base_time,
                )
            )
        else:
            selected_rule = _select_combined_sales_followup_rule(
                user_message=user_message,
                interaction_type=interaction_type,
                followup_rules=followup_rules,
                final_tags=tag_sync["final_tags"],
            )
            if selected_rule:
                cancel_pending_followup_plans(session_id=session_id, bot_type=bot_type)
                plan_id = auto_create_followup_plan_if_missing(
                    session_id=session_id,
                    bot_type=bot_type,
                    reason=selected_rule["reason"],
                    note=selected_rule["note"],
                    scheduled_for=selected_rule["scheduled_for"],
                    priority=selected_rule["priority"],
                )
                if plan_id:
                    plans_created.append({
                        "plan_id": plan_id,
                        "reason": selected_rule["reason"],
                    })
    else:
        for item in followup_rules:
            plan_id = auto_create_followup_plan_if_missing(
                session_id=session_id,
                bot_type=bot_type,
                reason=item["reason"],
                note=item["note"],
                scheduled_for=item["scheduled_for"],
                priority=item["priority"],
            )
            if plan_id:
                plans_created.append({
                    "plan_id": plan_id,
                    "reason": item["reason"]
                })

        if interaction_type:
            plans_created.extend(
                create_scenario_followup_sequence(
                    session_id=session_id,
                    bot_type=bot_type,
                    interaction_type=interaction_type,
                    base_time=base_time,
                )
            )

        tag_names_for_followup = list(tag_sync["final_tags"])
        covered_tag = SCENARIO_PRIMARY_TAG_MAP.get(interaction_type)
        if covered_tag:
            tag_names_for_followup = [
                tag_name for tag_name in tag_names_for_followup
                if tag_name != covered_tag
            ]

        plans_created.extend(
            create_tag_followup_sequences(
                session_id=session_id,
                bot_type=bot_type,
                tag_names=tag_names_for_followup,
            )
        )

    return {
        "tags_added": tags_added,
        "plans_created": plans_created,
        "chat_summary": tag_sync["chat_summary"],
        "final_tags": tag_sync["final_tags"],
    }


def get_user_message_count(session_id: str, bot_type: str):
    """
    Count how many user messages exist for this session.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM messages
            WHERE session_id = ? AND bot_type = ? AND role = 'user'
        """, (session_id, bot_type))

        row = cursor.fetchone()

    return row["total"] if row else 0


def auto_detect_smart_followup_candidates():
    """
    Smart auto detection based on lead inactivity and message patterns.

    Rules:
    - new lead + only 1 user message + inactive 30 min => first_message_only
    - active lead + more than 1 user message + inactive 24h => stopped_replying
    - support lead + inactive 12h => support_unresolved
    - converted sales lead => skipped
    """
    created = []
    now = datetime.now()

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                status,
                first_seen,
                last_seen,
                last_user_message,
                last_bot_reply,
                follow_up_required
            FROM leads
            ORDER BY id DESC
        """)

        leads = [dict(row) for row in cursor.fetchall()]

    for lead in leads:
        session_id = lead["session_id"]
        bot_type = lead["bot_type"]
        status = lead["status"]

        if has_active_followup_plan(
            session_id=session_id,
            bot_type=bot_type,
            exclude_reasons=["payment_pending_followup"],
        ):
            continue

        # Skip converted sales leads
        if bot_type == "sales" and status == "converted":
            continue

        last_seen_dt = _parse_sqlite_datetime(lead.get("last_seen"))
        if not last_seen_dt:
            continue

        inactive_minutes = (now - last_seen_dt).total_seconds() / 60.0
        user_message_count = get_user_message_count(session_id, bot_type)

        # Rule 1: first message only — 3 attempts at different intervals
        # attempt=1: 30 min, attempt=2: 3 hours, attempt=3: next day
        if user_message_count == 1 and bot_type == "sales":
            if inactive_minutes >= 30:
                plan_id = auto_create_followup_plan_if_missing(
                    session_id=session_id,
                    bot_type=bot_type,
                    reason="first_message_only",
                    note="attempt=1: first message only, 30min inactive",
                    scheduled_for=None,
                    priority="high",
                )
                if plan_id:
                    created.append({"plan_id": plan_id, "session_id": session_id, "reason": "first_message_only"})
            if inactive_minutes >= 3 * 60:
                plan_id = auto_create_followup_plan_if_missing(
                    session_id=session_id,
                    bot_type=bot_type,
                    reason="first_message_only",
                    note="attempt=2: first message only, 3hr inactive",
                    scheduled_for=None,
                    priority="normal",
                )
                if plan_id:
                    created.append({"plan_id": plan_id, "session_id": session_id, "reason": "first_message_only"})
            if inactive_minutes >= 24 * 60:
                plan_id = auto_create_followup_plan_if_missing(
                    session_id=session_id,
                    bot_type=bot_type,
                    reason="first_message_only",
                    note="attempt=3: first message only, 24hr inactive",
                    scheduled_for=None,
                    priority="normal",
                )
                if plan_id:
                    created.append({"plan_id": plan_id, "session_id": session_id, "reason": "first_message_only"})

        # Rule 2: stopped replying
        if bot_type == "sales" and user_message_count > 1 and inactive_minutes >= 24 * 60:
            plan_id = auto_create_followup_plan_if_missing(
                session_id=session_id,
                bot_type=bot_type,
                reason="stopped_replying",
                note="Smart auto-detected: active conversation stopped",
                scheduled_for=None,
                priority="high",
            )
            if plan_id:
                created.append({
                    "plan_id": plan_id,
                    "session_id": session_id,
                    "reason": "stopped_replying",
                })

        # Rule 3: support unresolved
        if bot_type == "support" and inactive_minutes >= 12 * 60:
            plan_id = auto_create_followup_plan_if_missing(
                session_id=session_id,
                bot_type=bot_type,
                reason="support_unresolved",
                note="Smart auto-detected: support conversation inactive/unresolved",
                scheduled_for=None,
                priority="high",
            )
            if plan_id:
                created.append({
                    "plan_id": plan_id,
                    "session_id": session_id,
                    "reason": "support_unresolved",
                })

    return created
