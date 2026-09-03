import re
from datetime import datetime, timedelta

from bot.utils import normalize_text


PACKAGE_ORDER = ["basic", "standard", "standard plus", "premium"]
PACKAGE_CAPS = {
    "basic": {"sku_limit": 50, "staff_limit": 1},
    "standard": {"sku_limit": 400, "staff_limit": 2},
    "standard plus": {"sku_limit": 1000, "staff_limit": 10},
    "premium": {"sku_limit": 1000000, "staff_limit": 25},
}


def normalize_package_key(value: str) -> str:
    text = normalize_text(value).lower()
    aliases = {
        "basic": "basic",
        "standard": "standard",
        "standard plus": "standard plus",
        "standard+": "standard plus",
        "standardplus": "standard plus",
        "premium": "premium",
    }
    return aliases.get(text, text)


def package_display_name(value: str) -> str:
    key = normalize_package_key(value)
    labels = {
        "basic": "Basic",
        "standard": "Standard",
        "standard plus": "Standard Plus",
        "premium": "Premium",
    }
    return labels.get(key, value or "")


def package_rank(value: str) -> int:
    key = normalize_package_key(value)
    if key not in PACKAGE_ORDER:
        return -1
    return PACKAGE_ORDER.index(key)


def is_lower_package(candidate: str, baseline: str) -> bool:
    candidate_rank = package_rank(candidate)
    baseline_rank = package_rank(baseline)
    if candidate_rank < 0 or baseline_rank < 0:
        return False
    return candidate_rank < baseline_rank


def detect_explicit_package_selection(text: str) -> str:
    normalized = normalize_text(text).lower()
    if not normalized:
        return ""

    selection_markers = [
        "nibo", "nebo", "nite chai", "nite chacchi", "nite chassi",
        "diye suru", "diyei suru", "agabo", "choose", "select",
        "shuru korbo", "start korbo",
        "নিব", "নিবো", "নিতে চাই", "নিতে চাচ্ছি", "দিয়ে শুরু",
        "দিয়েই শুরু", "নিয়ে আগাবো", "নিয়ে আগাবো", "নেব", "নেবো",
    ]
    if not any(marker in normalized for marker in selection_markers):
        return ""

    aliases = [
        ("standard plus", ["standard plus", "standard+", "standardplus", "স্ট্যান্ডার্ড প্লাস"]),
        ("standard", ["standard plan", "standard package", "standard", "স্ট্যান্ডার্ড প্যাকেজ", "স্ট্যান্ডার্ড প্ল্যান", "স্ট্যান্ডার্ড"]),
        ("basic", ["basic plan", "basic package", "basic", "বেসিক প্যাকেজ", "বেসিক প্ল্যান", "বেসিক"]),
        ("premium", ["premium plan", "premium package", "premium", "প্রিমিয়াম প্যাকেজ", "প্রিমিয়াম প্ল্যান", "প্রিমিয়াম প্যাকেজ", "প্রিমিয়াম"]),
    ]
    for package_key, variants in aliases:
        if any(variant in normalized for variant in variants):
            return package_key
    return ""


def _safe_int(value, default=0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _bump_package(base_key: str, minimum_key: str) -> str:
    base_key = normalize_package_key(base_key)
    minimum_key = normalize_package_key(minimum_key)
    if minimum_key not in PACKAGE_ORDER:
        return base_key
    if base_key not in PACKAGE_ORDER:
        return minimum_key
    if PACKAGE_ORDER.index(base_key) < PACKAGE_ORDER.index(minimum_key):
        return minimum_key
    return base_key


def extract_team_size(text: str, fallback=None):
    normalized = normalize_text(text).lower()
    patterns = [
        r"(\d{1,3})\s*(?:জন|staff|staf|employee|employees|team member|team|login|logins)",
        r"(?:team|staff|employee|login)[^\d]{0,12}(\d{1,3})",
    ]
    for pattern in patterns:
        match = re.search(pattern, normalized, re.IGNORECASE)
        if match:
            try:
                value = int(match.group(1))
                if 0 < value <= 500:
                    return value
            except Exception:
                continue
    return fallback


def detect_payment_gateway_needed(text: str, fallback=0) -> int:
    normalized = normalize_text(text).lower()
    keywords = [
        "online payment",
        "payment gateway",
        "ssl",
        "sslcommerz",
        "card payment",
        "bkash payment",
        "nagad payment",
        "online payment gateway",
        "অনলাইন পেমেন্ট",
        "পেমেন্ট গেটওয়ে",
        "পেমেন্ট গেটওয়ে",
        "কার্ড পেমেন্ট",
    ]
    return 1 if any(keyword in normalized for keyword in keywords) else int(fallback or 0)


def detect_courier_needed(text: str, fallback=0) -> int:
    normalized = normalize_text(text).lower()
    keywords = [
        "courier",
        "delivery",
        "pathao",
        "redx",
        "steadfast",
        "ecourier",
        "কুরিয়ার",
        "ডেলিভারি",
        "পাঠাও",
    ]
    return 1 if any(keyword in normalized for keyword in keywords) else int(fallback or 0)


def detect_growth_intent(text: str, fallback=0) -> int:
    normalized = normalize_text(text).lower()
    keywords = [
        "grow",
        "scal",
        "expand",
        "aro product",
        "future",
        "barbe",
        "beshi hobe",
        "business grow",
        "growth",
        "বাড়বে",
        "আরো প্রোডাক্ট",
        "ভবিষ্যতে",
        "ব্যবসা grow",
        "গ্রো",
    ]
    return 1 if any(keyword in normalized for keyword in keywords) else int(fallback or 0)


def recommend_package_for_context(memory: dict, existing_package: str = "") -> str:
    memory = memory or {}
    sku_count = _safe_int(memory.get("sku_count"), 0)
    team_size = _safe_int(memory.get("team_size"), 0)
    growth_intent = _safe_int(memory.get("growth_intent"), 0)
    current = normalize_package_key(existing_package or memory.get("suggested_package") or "")

    if sku_count > 1000:
        package_key = "premium"
    elif sku_count > 400:
        package_key = "standard plus"
    elif sku_count > 50:
        package_key = "standard"
    elif sku_count > 0:
        package_key = "basic"
    else:
        package_key = current or ""

    if team_size > 10:
        package_key = _bump_package(package_key, "premium")
    elif team_size > 2:
        package_key = _bump_package(package_key, "standard plus")
    elif team_size > 1:
        package_key = _bump_package(package_key, "standard")

    if growth_intent:
        if 35 <= sku_count <= 50:
            package_key = _bump_package(package_key, "standard")
        elif 320 <= sku_count <= 400:
            package_key = _bump_package(package_key, "standard plus")
        elif 850 <= sku_count <= 1000:
            package_key = _bump_package(package_key, "premium")

    return package_key


def determine_package_confidence(memory: dict, package_key: str) -> str:
    package_key = normalize_package_key(package_key)
    if not package_key:
        return "low"

    sku_count = _safe_int(memory.get("sku_count"), 0)
    team_size = _safe_int(memory.get("team_size"), 0)

    if sku_count and team_size:
        return "high"
    if sku_count:
        if package_key == "premium" and sku_count <= 1000:
            return "medium"
        return "high"
    if team_size:
        return "medium"
    return "low"


def select_close_style(
    sales_stage: str,
    primary_intent: str = "",
    objection_type: str = "",
    suggested_package: str = "",
    lead_score: int = 0,
    memory: dict | None = None,
) -> str:
    memory = memory or {}
    stage = normalize_text(sales_stage).lower()
    primary = normalize_text(primary_intent).lower()
    objection = normalize_text(objection_type).lower()
    package_key = normalize_package_key(suggested_package or memory.get("suggested_package") or "")

    if stage == "handoff_needed" or primary == "human_contact":
        return "handoff_close"
    if stage == "hot_lead" or primary in {"payment", "start_intent"}:
        return "direct_close"
    if objection in {"price", "monthly_commitment", "competitor"}:
        return "offer_close"
    if objection in {"trust", "technical", "feature"} or primary in {"demo", "trust_proof"}:
        return "trial_close"
    if package_key and stage in {"qualified", "package_recommended", "price_discussed"}:
        return "soft_close"
    if lead_score >= 70:
        return "direct_close"
    if package_key:
        return "soft_close"
    return "discovery_close"


def build_package_fit_summary(memory: dict, package_key: str) -> str:
    package_key = normalize_package_key(package_key)
    if not package_key:
        return ""

    sku_count = _safe_int(memory.get("sku_count"), 0)
    team_size = _safe_int(memory.get("team_size"), 0)
    growth_intent = _safe_int(memory.get("growth_intent"), 0)

    reasons = []
    if sku_count:
        if package_key == "basic":
            reasons.append(f"প্রায় {sku_count}টা product দিয়ে safe start")
        elif package_key == "standard":
            reasons.append(f"প্রায় {sku_count}টা product comfortably manage করা যাবে")
        elif package_key == "standard plus":
            reasons.append(f"product count {sku_count} হওয়ায় growth space থাকবে")
        elif package_key == "premium":
            reasons.append(f"product scale {sku_count}+ হওয়ায় future limitation থাকবে না")
    if team_size:
        reasons.append(f"team size {team_size} জন ধরেও practical থাকবে")
    if growth_intent:
        reasons.append("future growth ধরেও safer option হবে")

    return ", ".join(reasons[:3])


def select_next_best_action(
    sales_stage: str,
    objection_type: str = "",
    close_style: str = "",
    primary_intent: str = "",
) -> str:
    stage = normalize_text(sales_stage).lower()
    objection = normalize_text(objection_type).lower()
    close_style = normalize_text(close_style).lower()
    primary = normalize_text(primary_intent).lower()

    if stage == "handoff_needed":
        return "connect_human_closer"
    if stage == "hot_lead":
        return "send_payment_and_close"
    if objection == "trust":
        return "share_trust_proof_then_offer_call"
    if objection in {"price", "monthly_commitment", "competitor"}:
        return "justify_value_then_offer_yearly"
    if objection in {"technical", "feature"}:
        return "share_feature_demo_then_soft_close"
    if primary in {"demo", "trust_proof"}:
        return "share_best_proof_then_ask_permission"
    if close_style == "trial_close":
        return "share_demo_then_check_comfort"
    if close_style == "offer_close":
        return "present_yearly_offer_carefully"
    if close_style == "direct_close":
        return "ask_for_start_confirmation"
    if close_style == "soft_close":
        return "soft_close_with_best_fit_package"
    return "continue_need_discovery"


def handoff_priority(lead_score: int, sales_stage: str, objection_type: str = "") -> str:
    stage = normalize_text(sales_stage).lower()
    objection = normalize_text(objection_type).lower()
    score = _safe_int(lead_score, 0)
    if stage in {"hot_lead", "handoff_needed"} or score >= 80:
        return "high"
    if objection in {"trust", "price"} or score >= 50:
        return "medium"
    return "normal"


def handoff_sla_deadline(sales_stage: str, lead_score: int, activated_at: datetime | None = None):
    base = activated_at or datetime.now()
    priority = handoff_priority(lead_score, sales_stage)
    if priority == "high":
        return base + timedelta(minutes=15)
    if priority == "medium":
        return base + timedelta(minutes=30)
    return base + timedelta(minutes=60)


def build_recommended_closer_action(lead: dict, handoff_reason: str = "") -> str:
    lead = lead or {}
    stage = normalize_text(lead.get("sales_stage") or "").lower()
    objection = normalize_text(lead.get("last_objection") or "").lower()
    action = normalize_text(lead.get("next_best_action") or "").lower()

    if stage == "hot_lead":
        return "Payment step clear করে same conversation-এ close করার চেষ্টা করুন"
    if objection == "trust":
        return "Trust proof share করে short call offer করুন"
    if objection in {"price", "monthly_commitment", "competitor"}:
        return "Value justify করে yearly special offer direction-এ নিন"
    if action == "share_relevant_demo_or_live_client":
        return "Relevant demo/video share করে comfort check করুন"
    if "office" in normalize_text(handoff_reason).lower():
        return "Office visit / direct contact detail confirm করুন"
    return "Lead context ধরে short manual close attempt নিন"


def build_closer_brief(lead: dict, handoff_reason: str = "") -> str:
    lead = lead or {}
    parts = []
    if lead.get("business_type"):
        parts.append(f"business type {lead['business_type']}")
    if lead.get("sku_count"):
        parts.append(f"approx product {lead['sku_count']}")
    if lead.get("team_size"):
        parts.append(f"team size {lead['team_size']}")
    if lead.get("suggested_package"):
        parts.append(f"suggested {package_display_name(lead['suggested_package'])}")
    if lead.get("last_objection"):
        parts.append(f"objection {lead['last_objection']}")
    if lead.get("recommended_close_style"):
        parts.append(f"close style {format_tag_label(lead['recommended_close_style'])}")
    if handoff_reason:
        parts.append(f"handoff reason {normalize_text(handoff_reason)}")
    return " | ".join(parts)


def build_suggested_manual_reply(lead: dict) -> str:
    lead = lead or {}
    package_name = package_display_name(lead.get("suggested_package") or "")
    objection = normalize_text(lead.get("last_objection") or "").lower()
    if objection == "trust":
        return "ভাইজান, নিশ্চিন্তে থাকতে পারেন। চাইলে আমি office details, trade license/DBID proof আর real client reference একসাথে দিচ্ছি।"
    if objection in {"price", "monthly_commitment", "competitor"} and package_name:
        return f"আমি বুঝতে পারছি ভাইজান। *{package_name}* আপনার need অনুযায়ী better fit হচ্ছে, চাইলে yearly side-এ আমি personally একটা special offer দেখে দিতে পারি।"
    if normalize_text(lead.get("sales_stage") or "").lower() == "hot_lead":
        return "চাইলে আমরা এখনই processটা final করে দিতে পারি। আপনি যেই payment method prefer করেন, আমি সেটা ধরে next step বলে দিচ্ছি।"
    if package_name:
        return f"আপনার current need অনুযায়ী *{package_name}* দিকটাই safest মনে হচ্ছে। চাইলে আমি short করে next stepটা বলে দিচ্ছি।"
    return "জি ভাইজান, আমি আছি। আপনি যেই pointটা নিয়ে decide করতে চাইছেন, সেটা ধরে আমি short করে clear করে দিচ্ছি।"


def format_tag_label(value: str) -> str:
    return normalize_text(value).replace("_", " ").replace("-", " ").strip()
