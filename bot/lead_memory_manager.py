import re
from datetime import datetime, timedelta

from bot.db import get_connection
from bot.memory import get_sales_history, get_support_history
from bot.gender_hint import (
    infer_gender_from_whatsapp_push_name,
    infer_gender_hint,
    message_gender_respecting_sticky,
)
from bot.lead_manager import get_lead_by_session
from bot.sales.lead_intelligence import (
    detect_explicit_package_selection,
    detect_courier_needed,
    detect_growth_intent,
    detect_payment_gateway_needed,
    determine_package_confidence,
    extract_team_size,
    is_lower_package,
    package_display_name,
    recommend_package_for_context,
)
from bot.sales.conversion import enrich_sales_conversion
from bot.utils import normalize_text


STRUCTURED_MEMORY_DAYS = 7
SUMMARY_MEMORY_DAYS = 30
BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

BUSINESS_TYPE_SYNONYMS = {
    "fashion": ["fashion", "dress", "clothing", "shirt", "pant", "saree", "জামা", "ড্রেস", "কাপড়", "শাড়ি"],
    "food": ["food", "organic food", "restaurant", "cake", "খাবার", "ফুড", "অর্গানিক", "কেক"],
    "agro": ["agro", "farm", "nursery", "এগ্রো", "ফার্ম", "নার্সারি"],
    "cosmetics": ["cosmetics", "beauty", "skincare", "মেকআপ", "কসমেটিকস", "বিউটি"],
    "electronics": ["electronics", "gadget", "mobile", "charger", "ইলেকট্রনিক্স", "গ্যাজেট", "মোবাইল"],
    "service": ["service", "agency", "repair", "consulting", "সার্ভিস", "এজেন্সি"],
}

PRODUCT_CONTEXT_PATTERNS = [
    r"\bproduct\b",
    r"\bproducts\b",
    r"\bsku\b",
    r"\bitem\b",
    r"\bitems\b",
    r"প্রোডাক্ট",
    r"পণ্য",
    r"ক্যাটালগ",
]

PRODUCT_QUESTION_PATTERNS = [
    r"কয়টা\s*(?:product|products|প্রোডাক্ট|পণ্য|sku)?",
    r"কয়টা\s*(?:product|products|প্রোডাক্ট|পণ্য|sku)?",
    r"কতগুলো\s*(?:product|products|প্রোডাক্ট|পণ্য|sku)?",
    r"koyta\s*(?:product|products|sku)?",
    r"koto\s*(?:product|products|sku)?",
    r"how\s+many\s+(?:product|products|sku|items?)",
]

NEGATIVE_NUMERIC_CONTEXT_PATTERNS = [
    r"transaction\s*id",
    r"tranx\s*id",
    r"trx\s*id",
    r"txid",
    r"reference\s*id",
    r"ref\s*(?:id|no|number)",
    r"merchant",
    r"payment",
    r"bkash",
    r"nagad",
    r"rocket",
    r"বিকাশ",
    r"নগদ",
    r"রকেট",
    r"(?:^|[\s:])\d{1,6}\s*(?:taka|tk|৳|টাকা)\b",
    r"(?:logo|লোগো)",
    r"(?:call|কল|phone|ফোন)",
    r"(?:সকাল|দুপুর|বিকাল|সন্ধ্যা|রাত)",
    r"\b(?:2tai|duitai|দুইটাই|দুটাই|both|2টাই)\b",
    r"\b(?:am|pm)\b",
    r"\b\d{1,2}\s*(?:tay|ta|টায়|টার|টা)\s*(?:call|কল|baje|বাজে)?",
    r"\b\d{1,2}\s*(?:baje|বাজে)\b",
]


def _has_regex_match(text: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def _assistant_recently_asked_product_count(history: list[dict] | None) -> bool:
    recent_assistant = [
        _safe_lower(item.get("content") or "")
        for item in (history or [])[-4:]
        if _safe_lower(item.get("role") or "") == "assistant"
    ]
    if not recent_assistant:
        return False
    latest_assistant = recent_assistant[-1]
    if any(
        marker in latest_assistant
        for marker in [
            "facebook", "fb", "ওয়েবসাইটে অর্ডার", "ওয়েবসাইটে অর্ডার",
            "website order", "order asbe", "অর্ডার আসবে", "কোনটা বেশি",
            "which one", "both", "দুইটাই", "দুটাই",
        ]
    ):
        return False
    return _has_regex_match(latest_assistant, PRODUCT_QUESTION_PATTERNS)


def _history_for_bot(bot_type: str, session_id: str):
    if bot_type == "support":
        return get_support_history(session_id)
    return get_sales_history(session_id)


def _normalized_text(text: str) -> str:
    return normalize_text(text).translate(BANGLA_DIGITS)


def _safe_lower(text: str) -> str:
    return _normalized_text(text).lower()


def _contains_keyword(text: str, keyword: str) -> bool:
    lowered = _safe_lower(text)
    key = _safe_lower(keyword)
    if not key:
        return False
    if re.fullmatch(r"[a-z0-9 .+\-]+", key):
        pattern = r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])"
        return bool(re.search(pattern, lowered))
    return key in lowered


def _extract_sku_count(text: str, existing: dict | None = None, history: list[dict] | None = None):
    normalized = _normalized_text(text)
    lowered = normalized.lower()
    existing = existing or {}
    explicit_product_context = _has_regex_match(lowered, PRODUCT_CONTEXT_PATTERNS)
    awaiting_product_count = (
        normalize_text(existing.get("last_missing_info") or "").lower() == "sku_count"
        or _assistant_recently_asked_product_count(history)
    )
    strong_negative_context = _has_regex_match(lowered, NEGATIVE_NUMERIC_CONTEXT_PATTERNS)
    option_choice_context = bool(re.search(r"\b(?:both|duitai|2tai|দুইটাই|দুটাই|2টাই)\b", lowered, re.IGNORECASE))
    if option_choice_context and not explicit_product_context:
        return None
    if strong_negative_context and not explicit_product_context and not awaiting_product_count:
        return None

    range_patterns = [
        r"\b(\d{1,5})\s*(?:-|–|—|to|theke|থেকে)\s*(\d{1,5})\b",
    ]
    for pattern in range_patterns:
        match = re.search(pattern, normalized, re.IGNORECASE)
        if not match:
            continue
        try:
            left = int(match.group(1))
            right = int(match.group(2))
            upper_bound = max(left, right)
            if 1 <= upper_bound <= 50000:
                snippet = lowered[max(0, match.start() - 25): min(len(lowered), match.end() + 25)]
                permissive_context = bool(re.search(r"(?:টা|টি|ta|tar|মতো|moto|hobe|হবে|ache|আছে|thakbe|থাকবে)", snippet, re.IGNORECASE))
                if explicit_product_context or awaiting_product_count or permissive_context:
                    return upper_bound
                continue
        except Exception:
            continue

    patterns = [
        r"\b(\d{1,5})\s*(?:sku|skus|product|products|item|items|পণ্য|প্রোডাক্ট)\b",
        r"\b(\d{1,5})\s*(?:টা|টি|ta)\s*(?:product|products|পণ্য|প্রোডাক্ট|sku|item|items)\b",
        r"\b(?:প্রায়|প্রায়|around|about)\s*(\d{1,5})\s*(?:টা|টি|ta)?\b",
        r"\b(\d{1,5})\s*(?:টা|টি|ta)\s*(?:মতো|moto)\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, normalized, re.IGNORECASE)
        if not match:
            continue
        try:
            value = int(match.group(1))
            if 1 <= value <= 50000:
                if strong_negative_context and not explicit_product_context and not awaiting_product_count:
                    continue
                return value
        except Exception:
            continue

    if awaiting_product_count and not strong_negative_context and not option_choice_context:
        fallback_match = re.search(r"\b(\d{1,5})\b", normalized)
        if fallback_match:
            try:
                value = int(fallback_match.group(1))
                if 1 <= value <= 50000:
                    return value
            except Exception:
                pass
    return None


def _extract_business_type(text: str):
    lowered = _safe_lower(text)
    for business_type, variants in BUSINESS_TYPE_SYNONYMS.items():
        if any(_contains_keyword(lowered, item) for item in variants):
            return business_type
    return ""


def _extract_business_name(text: str):
    normalized = _normalized_text(text)
    match = re.search(
        r"(?:business name|shop name|brand name|page name|দোকানের নাম|ব্র্যান্ডের নাম)\s*[:\-]?\s*([A-Za-z0-9\u0980-\u09FF _\-]{3,60})",
        normalized,
        re.IGNORECASE,
    )
    if match:
        return normalize_text(match.group(1))
    return ""


def _extract_platform_status(text: str):
    lowered = _safe_lower(text)
    if any(item in lowered for item in ["facebook page", "facebook", "fb", "ফেসবুক"]):
        return "facebook_only"
    if any(item in lowered for item in ["website ache", "ওয়েবসাইট আছে", "ওয়েবসাইট আছে", "already website"]):
        return "has_website"
    if "wordpress" in lowered:
        return "wordpress"
    if "shopify" in lowered:
        return "shopify"
    return ""


def _extract_customer_name(text: str):
    normalized = _normalized_text(text)
    match = re.search(r"(?:আমার নাম|my name is|amar nam)\s*[:\-]?\s*([A-Za-z\u0980-\u09FF]{2,30})", normalized, re.IGNORECASE)
    if match:
        return normalize_text(match.group(1))
    return ""


def _extract_gender_hint(text: str):
    return infer_gender_hint(text)


def _resolve_gender_hint_for_memory(session_id: str, user_text: str, existing: dict) -> str:
    """WhatsApp push name first, then chat (sticky vs memory), then prior memory — matches app.py."""
    push_name = normalize_text((get_lead_by_session(session_id) or {}).get("whatsapp_push_name") or "")
    g_push = infer_gender_from_whatsapp_push_name(push_name) if push_name else ""
    prev = normalize_text(existing.get("gender_hint") or "").lower()
    if prev not in ("male", "female"):
        prev = ""

    established = g_push if g_push in ("male", "female") else prev
    g_msg_raw = infer_gender_hint(user_text)
    g_msg = message_gender_respecting_sticky(established, g_msg_raw, user_text)
    return g_push or g_msg or prev or ""


def _extract_budget_concern(text: str):
    lowered = _safe_lower(text)
    keywords = [
        "কম বাজেট", "budget kom", "low budget", "discount", "ডিসকাউন্ট",
        "দাম বেশি", "price beshi", "কম হবে", "কমিয়ে দেন",
    ]
    return "high" if any(item in lowered for item in keywords) else ""


def _infer_package_from_sku_count(sku_count):
    try:
        value = int(sku_count or 0)
    except Exception:
        return ""
    if value <= 0:
        return ""
    if value <= 50:
        return "basic"
    if value <= 400:
        return "standard"
    if value <= 1000:
        return "standard plus"
    return "premium"


def _extract_payment_gateway_needed(text: str, existing: dict):
    return detect_payment_gateway_needed(text, fallback=existing.get("payment_gateway_needed", 0))


def _extract_courier_needed(text: str, existing: dict):
    return detect_courier_needed(text, fallback=existing.get("courier_needed", 0))


def _extract_growth_intent(text: str, existing: dict):
    return detect_growth_intent(text, fallback=existing.get("growth_intent", 0))


def _detect_pricing_shared(bot_reply: str, existing: dict):
    if existing.get("pricing_sent"):
        return 1
    text = _safe_lower(bot_reply)
    return 1 if any(item in text for item in ["849", "1490", "2500", "3990", "monthly", "yearly", "মাসিক", "বার্ষিক"]) else 0


def _detect_demo_shared(bot_reply: str, existing: dict):
    if existing.get("demo_sent"):
        return 1
    text = _safe_lower(bot_reply)
    return 1 if any(item in text for item in ["demo", "ডেমো", ".ebitans.store"]) else 0


def _build_summary_snapshot(memory: dict):
    parts = []
    if memory.get("gender_hint"):
        parts.append(f"gender: {memory['gender_hint']}")
    if memory.get("business_name"):
        parts.append(f"business name: {memory['business_name']}")
    if memory.get("business_type"):
        parts.append(f"business type: {memory['business_type']}")
    if memory.get("sku_count"):
        parts.append(f"sku: {memory['sku_count']}")
    if memory.get("platform_status"):
        parts.append(f"platform: {memory['platform_status']}")
    if memory.get("budget_concern"):
        parts.append(f"budget: {memory['budget_concern']}")
    if memory.get("suggested_package"):
        parts.append(f"suggested package: {package_display_name(memory['suggested_package'])}")
    if memory.get("customer_selected_package"):
        parts.append(f"customer selected: {package_display_name(memory['customer_selected_package'])}")
    if memory.get("recommended_package_snapshot"):
        parts.append(f"recommended snapshot: {package_display_name(memory['recommended_package_snapshot'])}")
    if memory.get("package_confidence"):
        parts.append(f"package confidence: {memory['package_confidence']}")
    if memory.get("team_size"):
        parts.append(f"team size: {memory['team_size']}")
    if memory.get("payment_gateway_needed"):
        parts.append("needs payment gateway")
    if memory.get("courier_needed"):
        parts.append("needs courier")
    if memory.get("growth_intent"):
        parts.append("growth intent")
    if memory.get("sales_stage"):
        parts.append(f"sales stage: {memory['sales_stage']}")
    if memory.get("lead_score") is not None:
        parts.append(f"lead score: {memory['lead_score']}")
    if memory.get("lead_temperature"):
        parts.append(f"temperature: {memory['lead_temperature']}")
    if memory.get("next_best_action"):
        parts.append(f"next action: {memory['next_best_action']}")
    if memory.get("pricing_sent"):
        parts.append("pricing shared")
    if memory.get("demo_sent"):
        parts.append("demo shared")
    if memory.get("last_missing_info"):
        parts.append(f"missing: {memory['last_missing_info']}")
    return " | ".join(parts)


def get_active_lead_memory(session_id: str, bot_type: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT *
            FROM lead_memory
            WHERE session_id = ?
              AND bot_type = ?
              AND (expires_at IS NULL OR expires_at >= CURRENT_TIMESTAMP)
            ORDER BY id DESC
            LIMIT 1
            """,
            (session_id, bot_type),
        )
        row = cursor.fetchone()
    return dict(row) if row else None


def get_any_active_lead_memory(session_id: str):
    """One row per session_id; bot_type filter can miss — use for cross-bot fields like gender_hint."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT *
            FROM lead_memory
            WHERE session_id = ?
              AND (expires_at IS NULL OR expires_at >= CURRENT_TIMESTAMP)
            ORDER BY id DESC
            LIMIT 1
            """,
            (session_id,),
        )
        row = cursor.fetchone()
    return dict(row) if row else None


def get_latest_lead_summary(session_id: str, bot_type: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT *
            FROM lead_memory_summaries
            WHERE session_id = ?
              AND bot_type = ?
              AND (expires_at IS NULL OR expires_at >= CURRENT_TIMESTAMP)
            ORDER BY id DESC
            LIMIT 1
            """,
            (session_id, bot_type),
        )
        row = cursor.fetchone()
    return dict(row) if row else None


def archive_expired_lead_memory(session_id: str, bot_type: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT *
            FROM lead_memory
            WHERE session_id = ?
              AND bot_type = ?
              AND expires_at IS NOT NULL
              AND expires_at < CURRENT_TIMESTAMP
            ORDER BY id DESC
            LIMIT 1
            """,
            (session_id, bot_type),
        )
        row = cursor.fetchone()
        if not row:
            return None

        memory = dict(row)
        summary_text = memory.get("summary_snapshot") or _build_summary_snapshot(memory)
        if summary_text:
            cursor.execute(
                """
                INSERT INTO lead_memory_summaries (
                    session_id, bot_type, summary_text, source_period_start, source_period_end, expires_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    bot_type,
                    summary_text,
                    memory.get("created_at"),
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    (datetime.now() + timedelta(days=SUMMARY_MEMORY_DAYS)).strftime("%Y-%m-%d %H:%M:%S"),
                ),
            )

        cursor.execute(
            "DELETE FROM lead_memory WHERE session_id = ? AND bot_type = ?",
            (session_id, bot_type),
        )
        conn.commit()

    return summary_text


def update_lead_memory_from_message(session_id: str, bot_type: str, user_message: str, bot_reply: str = ""):
    archive_expired_lead_memory(session_id, bot_type)

    existing = get_active_lead_memory(session_id, bot_type) or {}
    if not existing:
        existing = get_any_active_lead_memory(session_id) or {}
    history = _history_for_bot(bot_type, session_id)
    user_text = normalize_text(user_message)
    extracted = {
        "business_name": _extract_business_name(user_text) or existing.get("business_name", ""),
        "business_type": _extract_business_type(user_text) or existing.get("business_type", ""),
        "sku_count": _extract_sku_count(user_text, existing=existing, history=history) or existing.get("sku_count"),
        "team_size": extract_team_size(user_text, fallback=existing.get("team_size")),
        "platform_status": _extract_platform_status(user_text) or existing.get("platform_status", ""),
        "budget_concern": _extract_budget_concern(user_text) or existing.get("budget_concern", ""),
        "suggested_package": existing.get("suggested_package", ""),
        "customer_selected_package": existing.get("customer_selected_package", ""),
        "recommended_package_snapshot": existing.get("recommended_package_snapshot", ""),
        "package_override_acknowledged": existing.get("package_override_acknowledged", 0),
        "package_override_warning_sent": existing.get("package_override_warning_sent", 0),
        "package_confidence": existing.get("package_confidence", ""),
        "pricing_sent": _detect_pricing_shared(bot_reply, existing),
        "demo_sent": _detect_demo_shared(bot_reply, existing),
        "call_requested": existing.get("call_requested", 0),
        "office_visit_intent": existing.get("office_visit_intent", 0),
        "payment_intent": existing.get("payment_intent", 0),
        "payment_gateway_needed": _extract_payment_gateway_needed(user_text, existing),
        "courier_needed": _extract_courier_needed(user_text, existing),
        "growth_intent": _extract_growth_intent(user_text, existing),
        "reference_shared": existing.get("reference_shared", 0),
        "custom_design_interest": existing.get("custom_design_interest", 0),
        "hosting_concern": existing.get("hosting_concern", 0),
        "tech_concern": existing.get("tech_concern", 0),
        "customer_name": _extract_customer_name(user_text) or existing.get("customer_name", ""),
        "gender_hint": _resolve_gender_hint_for_memory(session_id, user_text, existing),
        "last_missing_info": existing.get("last_missing_info", ""),
    }

    explicit_customer_package = detect_explicit_package_selection(user_text)
    if explicit_customer_package:
        extracted["customer_selected_package"] = explicit_customer_package
        extracted["package_override_acknowledged"] = 1

    inferred_package = recommend_package_for_context(
        extracted,
        existing_package=existing.get("suggested_package", "") or _infer_package_from_sku_count(extracted["sku_count"]),
    )
    extracted["recommended_package_snapshot"] = inferred_package or existing.get("recommended_package_snapshot", "")
    if inferred_package:
        if extracted.get("customer_selected_package") and extracted.get("package_override_acknowledged"):
            extracted["suggested_package"] = extracted["customer_selected_package"]
        else:
            extracted["suggested_package"] = inferred_package
    elif not extracted["suggested_package"]:
        extracted["suggested_package"] = ""
    if (
        extracted.get("customer_selected_package")
        and extracted.get("recommended_package_snapshot")
        and is_lower_package(
            extracted["customer_selected_package"],
            extracted["recommended_package_snapshot"],
        )
    ):
        extracted["package_override_warning_sent"] = 1
    extracted["package_confidence"] = determine_package_confidence(
        extracted,
        extracted["suggested_package"],
    )

    if not extracted["business_type"]:
        extracted["last_missing_info"] = "business_type"
    elif not extracted["sku_count"]:
        extracted["last_missing_info"] = "sku_count"
    elif not extracted["suggested_package"]:
        extracted["last_missing_info"] = "package_fit"
    else:
        extracted["last_missing_info"] = ""

    conversion = enrich_sales_conversion(existing, extracted, user_message, bot_reply) if bot_type == "sales" else {}
    extracted.update({
        "sales_stage": conversion.get("sales_stage") or existing.get("sales_stage", "new"),
        "lead_score": conversion.get("lead_score", existing.get("lead_score", 0) or 0),
        "lead_temperature": conversion.get("lead_temperature") or existing.get("lead_temperature", "cold"),
        "last_intent": conversion.get("last_intent") or existing.get("last_intent", ""),
        "last_objection": conversion.get("last_objection") or existing.get("last_objection", ""),
        "next_best_action": conversion.get("next_best_action") or existing.get("next_best_action", ""),
        "recommended_close_style": conversion.get("recommended_close_style") or existing.get("recommended_close_style", ""),
        "suggested_package": conversion.get("suggested_package") or extracted.get("suggested_package", ""),
        "package_confidence": conversion.get("package_confidence") or extracted.get("package_confidence", ""),
        "intent_signals": conversion.get("intent_signals") or existing.get("intent_signals", ""),
    })

    extracted["summary_snapshot"] = _build_summary_snapshot(extracted)
    expires_at = (datetime.now() + timedelta(days=STRUCTURED_MEMORY_DAYS)).strftime("%Y-%m-%d %H:%M:%S")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO lead_memory (
                session_id, bot_type, business_name, business_type, sku_count,
                team_size, platform_status, budget_concern, suggested_package, package_confidence, pricing_sent,
                demo_sent, call_requested, office_visit_intent, payment_intent,
                payment_gateway_needed, courier_needed, growth_intent,
                sales_stage, lead_score, lead_temperature, last_intent,
                last_objection, next_best_action, recommended_close_style, intent_signals,
                reference_shared, custom_design_interest, hosting_concern,
                tech_concern, customer_name, gender_hint, last_missing_info,
                summary_snapshot, expires_at, updated_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, CURRENT_TIMESTAMP
            )
            ON CONFLICT(session_id) DO UPDATE SET
                bot_type = excluded.bot_type,
                business_name = excluded.business_name,
                business_type = excluded.business_type,
                sku_count = excluded.sku_count,
                team_size = excluded.team_size,
                platform_status = excluded.platform_status,
                budget_concern = excluded.budget_concern,
                suggested_package = excluded.suggested_package,
                package_confidence = excluded.package_confidence,
                pricing_sent = excluded.pricing_sent,
                demo_sent = excluded.demo_sent,
                call_requested = excluded.call_requested,
                office_visit_intent = excluded.office_visit_intent,
                payment_intent = excluded.payment_intent,
                payment_gateway_needed = excluded.payment_gateway_needed,
                courier_needed = excluded.courier_needed,
                growth_intent = excluded.growth_intent,
                sales_stage = excluded.sales_stage,
                lead_score = excluded.lead_score,
                lead_temperature = excluded.lead_temperature,
                last_intent = excluded.last_intent,
                last_objection = excluded.last_objection,
                next_best_action = excluded.next_best_action,
                recommended_close_style = excluded.recommended_close_style,
                intent_signals = excluded.intent_signals,
                reference_shared = excluded.reference_shared,
                custom_design_interest = excluded.custom_design_interest,
                hosting_concern = excluded.hosting_concern,
                tech_concern = excluded.tech_concern,
                customer_name = excluded.customer_name,
                gender_hint = excluded.gender_hint,
                last_missing_info = excluded.last_missing_info,
                summary_snapshot = excluded.summary_snapshot,
                expires_at = excluded.expires_at,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                session_id,
                bot_type,
                extracted["business_name"] or None,
                extracted["business_type"] or None,
                extracted["sku_count"],
                extracted["team_size"],
                extracted["platform_status"] or None,
                extracted["budget_concern"] or None,
                extracted["suggested_package"] or None,
                extracted["package_confidence"] or None,
                extracted["pricing_sent"],
                extracted["demo_sent"],
                extracted["call_requested"],
                extracted["office_visit_intent"],
                extracted["payment_intent"],
                extracted["payment_gateway_needed"],
                extracted["courier_needed"],
                extracted["growth_intent"],
                extracted["sales_stage"],
                extracted["lead_score"],
                extracted["lead_temperature"],
                extracted["last_intent"] or None,
                extracted["last_objection"] or None,
                extracted["next_best_action"] or None,
                extracted["recommended_close_style"] or None,
                extracted["intent_signals"] or None,
                extracted["reference_shared"],
                extracted["custom_design_interest"],
                extracted["hosting_concern"],
                extracted["tech_concern"],
                extracted["customer_name"] or None,
                extracted["gender_hint"] or None,
                extracted["last_missing_info"] or None,
                extracted["summary_snapshot"] or None,
                expires_at,
            ),
        )
        conn.commit()

    return get_active_lead_memory(session_id, bot_type)


def build_memory_context_block(session_id: str, bot_type: str) -> str:
    memory = get_active_lead_memory(session_id, bot_type)
    summary = get_latest_lead_summary(session_id, bot_type)
    history = get_sales_history(session_id) if bot_type == "sales" else get_support_history(session_id)
    lead_lines: list[str] = []
    if bot_type == "sales":
        lead = get_lead_by_session(session_id) or {}
        push = normalize_text(lead.get("whatsapp_push_name") or "")
        if push:
            lead_lines.append("Session context:")
            lead_lines.append(f"- whatsapp_display_name: {push}")
            lead_lines.append("")

    lines: list[str] = []
    if memory:
        lines.append("Active Lead Memory:")
        for key in [
            "business_name",
            "business_type",
            "sku_count",
            "team_size",
            "platform_status",
            "budget_concern",
            "suggested_package",
            "customer_selected_package",
            "recommended_package_snapshot",
            "package_override_acknowledged",
            "package_confidence",
            "payment_gateway_needed",
            "courier_needed",
            "growth_intent",
            "sales_stage",
            "lead_score",
            "lead_temperature",
            "last_intent",
            "last_objection",
            "next_best_action",
            "recommended_close_style",
            "pricing_sent",
            "demo_sent",
            "customer_name",
            "gender_hint",
            "last_missing_info",
        ]:
            value = memory.get(key)
            if value not in ("", None, 0):
                lines.append(f"- {key}: {value}")

    if summary and summary.get("summary_text"):
        lines.append("Recent Archived Summary:")
        lines.append(f"- {summary['summary_text']}")

    if history:
        recent_user_messages = [item["content"] for item in history if item.get("role") == "user"][-4:]
        if recent_user_messages:
            lines.append("Recent User Facts:")
            for item in recent_user_messages:
                lines.append(f"- {item}")

    lines = lead_lines + lines

    if not lines:
        return ""

    lines.append("Important Rule:")
    lines.append("- user already যা বলেছে, সেটা invent/change করা যাবে না।")
    lines.append("- known info আবার জিজ্ঞেস করবেন না।")
    return "\n".join(lines)


def get_all_active_lead_memories(bot_type: str = None):
    query = "SELECT * FROM lead_memory WHERE expires_at IS NULL OR expires_at >= CURRENT_TIMESTAMP"
    params = []
    if bot_type:
        query += " AND bot_type = ?"
        params.append(bot_type)
    query += " ORDER BY updated_at DESC, id DESC"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()
    return [dict(row) for row in rows]


def get_lead_memory_summaries(session_id: str = None, bot_type: str = None):
    query = "SELECT * FROM lead_memory_summaries WHERE 1=1"
    params = []
    if session_id:
        query += " AND session_id = ?"
        params.append(session_id)
    if bot_type:
        query += " AND bot_type = ?"
        params.append(bot_type)
    query += " ORDER BY id DESC"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()
    return [dict(row) for row in rows]


def archive_all_expired_lead_memories(limit: int = 200):
    archived = []
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT session_id, bot_type
            FROM lead_memory
            WHERE expires_at IS NOT NULL
              AND expires_at < CURRENT_TIMESTAMP
            ORDER BY expires_at ASC, id ASC
            LIMIT ?
            """,
            (limit,),
        )
        rows = cursor.fetchall()

    for row in rows:
        summary_text = archive_expired_lead_memory(row["session_id"], row["bot_type"])
        archived.append({
            "session_id": row["session_id"],
            "bot_type": row["bot_type"],
            "summary_text": summary_text,
        })
    return archived


def delete_expired_lead_memory_summaries(limit: int = 500):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            DELETE FROM lead_memory_summaries
            WHERE expires_at IS NOT NULL
              AND expires_at < CURRENT_TIMESTAMP
              AND id IN (
                  SELECT id
                  FROM lead_memory_summaries
                  WHERE expires_at IS NOT NULL
                    AND expires_at < CURRENT_TIMESTAMP
                  ORDER BY expires_at ASC, id ASC
                  LIMIT ?
              )
            """,
            (limit,),
        )
        conn.commit()
        return cursor.rowcount


def run_lead_memory_maintenance(limit: int = 200):
    archived = archive_all_expired_lead_memories(limit=limit)
    deleted_summary_count = delete_expired_lead_memory_summaries(limit=limit * 2)
    return {
        "archived_count": len(archived),
        "archived": archived,
        "deleted_summary_count": deleted_summary_count,
    }
