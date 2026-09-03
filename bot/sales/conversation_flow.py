"""
Sales conversation pipeline hints + WhatsApp display-name parsing for addressing.

Hints are appended to memory_context so the model stays on the intended flow
without exposing internal labels to the customer.
"""

from __future__ import annotations

import re

from bot.gender_hint import infer_gender_from_whatsapp_push_name, first_bangla_given_token
from bot.lead_manager import get_lead_by_session
from bot.lead_memory_manager import get_active_lead_memory
from bot.utils import normalize_text

_BRANDISH = re.compile(
    r"(shop|store|mart|online|trading|\bbd\b|\.com|ebitans|fashion|collection|house|enterprise|agency|llc|ltd|official)",
    re.I,
)
_LEADING_NAME_PREFIX = re.compile(
    r"^(?:(?:md|mohammad|mohammed|muhammad|mohd|mr|mrs|miss|dr|engr|engineer)"
    r"|(?:মোহাম্মদ|মুহাম্মদ|মো|ডাঃ|ডা|ইঞ্জিঃ|ইঞ্জিনিয়ার))"
    r"\s*[.:ঃ_-]*\s*",
    re.I,
)
_PACKAGE_SKU_LIMITS = {
    "basic": 50,
    "standard": 400,
    "standard plus": 1000,
}

_DIRECT_FACTUAL_QUESTION_PATTERNS = [
    r"(yearly|annual|বাৎসরিক|বার্ষিক).*(আছে|নিতে|বিক্রি|plan|package|subscription)",
    r"(monthly|মাসিক).*(yearly|বার্ষিক|annual)",
    r"(price|cost|package price|দাম|কত টাকা|price range|খরচ)",
    r"(customi[sz]e|customization|কাস্টমাইজ).*(হবে|করেন|করা যায়|যাবে|possible)",
]
_PRICE_SIGNAL_PATTERNS = [
    "price range", "price", "cost", "দাম", "কত টাকা", "koto taka", "koto daam",
    "monthly plan", "yearly plan", "yearly price", "monthly price",
    "monthly naki yearly", "yearly naki monthly",
    "annual", "বার্ষিক", "বাৎসরিক", "subscription",
    "কত মাসে", "মাসে কত", "বছরে কত",
]
_CUSTOMIZATION_SIGNAL_PATTERNS = [
    "customize", "customized", "customization", "কাস্টমাইজ", "custom",
]
_EXPLAIN_MODE_PATTERNS = [
    r"বিস্তারিত",
    r"\bdetails?\b",
    r"\bexplain\b",
    r"(?:কিভাবে|কীভাবে|ki?vabe|kibhabe).*(?:কাজ|kaj|work|চলবে|cholbe)",
    r"(?:website|ওয়েবসাইট|ওয়েবসাইট).*(?:কিভাবে|কীভাবে|ki?vabe|kibhabe)",
    r"(?:order|অর্ডার).*(?:কিভাবে|কীভাবে|ki?vabe|kibhabe|asbe|আসবে)",
    r"(?:admin panel|এডমিন|অ্যাডমিন|management|ম্যানেজ).*(?:কিভাবে|কীভাবে|ki?vabe|kibhabe|করব|করবো|manage)",
    r"(?:payment method|পেমেন্ট মেথড|payment system).*(?:কিভাবে|কীভাবে|ki?vabe|kibhabe|চলবে|kaj)",
    r"(?:courier|delivery|কুরিয়ার|ডেলিভারি).*(?:কিভাবে|কীভাবে|ki?vabe|kibhabe|manage)",
    r"(?:সব|sob).*(?:বলুন|bolen|bolun|বলেন|explain|details)",
]
_MIXED_INFO_SEPARATORS = [" এবং ", " আর ", " plus ", ",", " / ", " with "]


def _detect_direct_factual_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if "?" not in user_message and not any(token in text for token in ["কত", "price", "yearly", "customize", "কাস্টমাইজ", "বার্ষিক", "বাৎসরিক", "দাম", "subscription"]):
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _DIRECT_FACTUAL_QUESTION_PATTERNS)


def _detect_price_buying_signal(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(token in text for token in _PRICE_SIGNAL_PATTERNS)


def _detect_customization_buying_signal(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(token in text for token in _CUSTOMIZATION_SIGNAL_PATTERNS)


def _detect_explain_mode_signal(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _EXPLAIN_MODE_PATTERNS)


def _looks_like_messy_or_voice_input(user_message: str) -> bool:
    text = normalize_text(user_message)
    if len(text) <= 80:
        return False
    topic_hits = 0
    for keywords in (
        ["product", "sku", "প্রোডাক্ট", "পণ্য"],
        ["payment", "gateway", "পেমেন্ট"],
        ["courier", "delivery", "কুরিয়ার", "ডেলিভারি"],
        ["custom", "design", "theme", "কাস্টম", "ডিজাইন", "থিম"],
        ["domain", "hosting", "ডোমেইন", "হোস্টিং"],
    ):
        if any(keyword in text.lower() for keyword in keywords):
            topic_hits += 1
    separator_hits = sum(1 for token in _MIXED_INFO_SEPARATORS if token in text.lower())
    return topic_hits >= 2 or separator_hits >= 2


# ── Reply Mode Detection ───────────────────────────────────────────────────────

_HESITATION_TOKENS = [
    "dekhen", "দেখেন", "দেখি", "hmm", "hmmm", "hmmmm", "হুম", "maybe",
    "হয়তো", "ভাবছি", "ভাবি", "not sure", "কমও", "আপাতত",
    "ekhon na", "এখন না", "pore", "পরে", "later", "bujhte parchina",
    "বুঝতে পারছি না", "bujhchi na", "pabo to", "পাবো তো",
    "sure na", "dekhi", "sob milie", "niw", "tahole dekhi",
    "motamoti", "মোটামুটি", "estimate", "andaaj", "আন্দাজ",
    "komo hote pare", "কম হতে পারে", "beshio hote pare", "বেশিও হতে পারে",
    "dekha jacche", "dekhbo", "দেখবো", "ekhono sure na", "এখনও sure না",
]

_STRONG_BUY_PATTERNS = [
    r"\b(?:nibo|nebo|nib|nib[o]?|niye\s*nibo)\b",
    r"(?:নেব|নিব|নিতে চাই|নিতে চাচ্ছি)",
    r"(?:start|shuru|শুরু).*(?:korbo|korte chai|করব|করবো|করতে চাই)",
    r"(?:payment|পেমেন্ট).*(?:korbo|korte chai|dibo|দিব|দেব|করব|করবো|করতে চাই|দিতে চাই)",
    r"(?:bkash|nagad|rocket|বিকাশ|নগদ|রকেট).*(?:number|নাম্বার|den|din|দেন|দিন)",
    r"(?:final|confirm|ফাইনাল|কনফার্ম).*(?:korun|kori|করুন|করি|hobe|হবে)",
    r"(?:ei|এই).*(?:package|প্যাকেজ|plan|প্ল্যান).*(?:nibo|nebo|নেব|নিব|confirm|কনফার্ম)",
    r"(?:ready|রেডি).*(?:payment|পেমেন্ট|start|শুরু)",
]

_DEMO_TOKENS = [
    "demo", "ডেমো", "reference", "রেফারেন্স", "example", "উদাহরণ",
    "website kemon", "ওয়েবসাইট কেমন", "design kemon",
    "dekhai", "dekhan", "দেখান", "dekhaben", "দেখাবেন", "live site",
    "sample", "showcase", "kiser moto", "কিসের মতো", "ta kemon",
    "er moto", "এর মতো", "any demo", "demo den", "demo দেন",
    "demo chai", "ডেমো চাই", "demo link", "sample site", "website sample",
    "theme demo", "live demo",
]

_DEAD_END_BOT_SIGNALS = [
    "note করা আছে", "office hour", "team থেকে", "team text", "team korbe",
    "কিছুক্ষণের মধ্যে", "জানিয়ে দেব", "জানাবে", "representative জানাবে",
    "arekjon", "আরেকজন", "akjon", "একজন", "call dibe", "pathabe",
]


def _detect_hesitation_signal(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if any(tok in text for tok in _HESITATION_TOKENS):
        return True
    words = set(text.split())
    if "kom" in words and any(w in words for w in {"hote", "pare", "পারে", "হতে"}):
        return True
    return False


def _detect_strong_buy_signal(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(re.search(pattern, text, re.IGNORECASE) for pattern in _STRONG_BUY_PATTERNS)


def _detect_demo_signal(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(tok in text for tok in _DEMO_TOKENS)


def _detect_ok_after_dead_end(user_message: str, history: list | None) -> bool:
    text = normalize_text(user_message).lower().strip().rstrip(".")
    if text not in {"ok", "oke", "okay", "ওকে", "ওক", "ji", "জি", "accha", "আচ্ছা", "thik ache", "ঠিক আছে"}:
        return False
    if not history:
        return False
    for msg in reversed(history[-4:]):
        if normalize_text(msg.get("role") or "") == "assistant":
            content = normalize_text(msg.get("content") or "").lower()
            if any(sig in content for sig in _DEAD_END_BOT_SIGNALS):
                return True
    return False


def _infer_active_reply_mode(
    buy_signal: bool,
    demo_signal: bool,
    explain_signal: bool,
    price_signal: bool,
    direct_q: bool,
    customization_signal: bool,
    hesitation: bool,
    ok_dead_end: bool,
    stage: str,
) -> str:
    if buy_signal:
        return "commitment"
    if hesitation:
        return "hesitation"
    if demo_signal:
        return "demo"
    if explain_signal:
        return "explain"
    if price_signal or direct_q or customization_signal:
        return "price"
    if ok_dead_end:
        return "reengage"
    return "discovery"


def _build_context_bind_hint(user_message: str, history: list | None) -> str:
    if not user_message or not history:
        return ""
    short_answer = normalize_text(user_message).strip()
    if not short_answer or len(short_answer.split()) > 4:
        return ""

    last_bot_question = ""
    for message in reversed(history[-6:]):
        if normalize_text(message.get("role") or "") == "assistant":
            content = normalize_text(message.get("content") or "")
            if "?" in content:
                last_bot_question = content
                break
    if not last_bot_question:
        return ""

    last_question_lower = last_bot_question.lower()
    normalized_answer = short_answer.lower()
    inferred_meaning = ""
    next_step = "Move to the next logical step."

    product_count_question = any(
        token in last_question_lower
        for token in [
            "কয়টা product", "কয়টা product", "কতগুলো product", "কতটা product",
            "কয়টা প্রোডাক্ট", "কয়টা প্রোডাক্ট", "কতগুলো প্রোডাক্ট",
            "product count", "how many product", "how many sku", "sku",
            "আনুমানিক কয়টা", "আনুমানিক কতটা", "মোট কত",
        ]
    )
    demo_question = any(token in last_question_lower for token in ["demo", "ডেমো", "reference", "রেফারেন্স", "sample"])
    explain_part_question = (
        any(token in last_question_lower for token in ["কোন part", "which part", "order flow", "admin panel", "payment/courier", "payment courier"])
        or (
            any(token in last_question_lower for token in ["order", "অর্ডার"])
            and any(token in last_question_lower for token in ["admin", "এডমিন", "অ্যাডমিন"])
            and any(token in last_question_lower for token in ["payment", "পেমেন্ট"])
        )
    )
    category_question = any(
        token in last_question_lower
        for token in [
            "category", "ক্যাটাগরি", "কী ধরনের", "কি ধরনের", "business type",
            "পণ্য/সেবা", "পণ্য বা সেবা", "product/service", "কোন ধরনের পণ্য",
        ]
    )
    business_status_question = any(
        token in last_question_lower
        for token in ["already online", "নতুনভাবে", "newly", "নতুন", "existing", "already business", "start করতে"]
    )

    category_aliases = {
        "gadget/electronics": {"g", "gejet", "gajet", "gadget", "gadgets", "electronics", "electronic", "গ্যাজেট", "ইলেকট্রনিক্স"},
        "clothing/fashion": {"cloth", "clothes", "clothing", "fashion", "dress", "পোশাক", "কাপড়", "কাপড়"},
        "grocery/food": {"grocery", "groceries", "food", "খাবার", "গ্রোসারি"},
        "cosmetics/beauty": {"cosmetic", "cosmetics", "beauty", "skin care", "skincare", "কসমেটিকস", "বিউটি"},
    }
    inferred_category = ""
    for label, aliases in category_aliases.items():
        if normalized_answer in aliases:
            inferred_category = label
            break

    if product_count_question and re.search(r"\d{1,5}", normalized_answer):
        inferred_meaning = f'likely product/SKU count answer = "{short_answer}"'
        next_step = "Recommend only the fitting package and price. Do NOT ask product count again."
    elif demo_question and normalized_answer in {"den", "দেন", "din", "দিন", "pathan", "পাঠান", "send", "share", "জি", "ji", "ha", "yes", "ok", "okay"}:
        inferred_meaning = f'customer accepted demo/reference share = "{short_answer}"'
        next_step = "Share the most relevant demo/reference now. Do NOT switch to package/payment."
    elif explain_part_question and any(token in normalized_answer for token in ["order", "admin", "payment", "courier", "delivery", "অর্ডার", "এডমিন", "পেমেন্ট", "কুরিয়ার", "ডেলিভারি"]):
        inferred_meaning = f'customer selected explanation subtopic = "{short_answer}"'
        next_step = "Explain only that selected subtopic first, then ask one focused follow-up."
    elif category_question and re.search(r"\d", normalized_answer):
        return ""
    elif category_question:
        if inferred_category:
            inferred_meaning = f'likely category/business type = "{inferred_category}" from short answer "{short_answer}"'
        else:
            inferred_meaning = f'likely category/business type = "{short_answer}"'
        next_step = "Ask for approximate product/SKU count next. Do NOT recommend a package yet unless count is known."
    elif business_status_question:
        inferred_meaning = f'likely business status answer = "{short_answer}"'
        next_step = "If new/start, ask product/service category next. If already online, ask what they currently use or what they want to improve."
    elif any(token in last_question_lower for token in ["monthly", "yearly", "বার্ষিক", "মাসিক"]):
        inferred_meaning = f'likely pricing preference answer = "{short_answer}"'
    elif any(token in last_question_lower for token in ["payment", "gateway", "পেমেন্ট", "গেটওয়ে"]):
        inferred_meaning = f'likely payment preference answer = "{short_answer}"'
    elif normalized_answer in {"ji", "জি", "yes", "ok", "okay", "হ্যাঁ", "ha", "han"}:
        inferred_meaning = f'customer confirmed previous question/offer = "{short_answer}"'

    if not inferred_meaning:
        return ""

    return (
        "[CONTEXT BIND] Customer answered previous question.\n"
        f'Answer = "{short_answer}" ({inferred_meaning}).\n'
        "Update your understanding. Do NOT re-ask the same question.\n"
        "Do NOT treat any digit as product count unless the previous bot question asked product/SKU count.\n"
        f"{next_step}"
    )


def _strip_emoji(s: str) -> str:
    return re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u26FF\u2700-\u27BF]+", "", s)


def extract_personal_name_from_push_name(push_name: str) -> str:
    raw = normalize_text(push_name or "")
    if not raw:
        return ""
    raw = _strip_emoji(raw).strip()
    if not raw:
        return ""
    previous = None
    while raw and raw != previous:
        previous = raw
        raw = _LEADING_NAME_PREFIX.sub("", raw, count=1).strip()
    if not raw:
        return ""
    parts = raw.split()
    if len(parts) >= 2 and _BRANDISH.search(parts[1]):
        return ""
    token = parts[0].strip(".,-+")
    if len(token) < 2 or len(token) > 24:
        return ""
    if re.fullmatch(r"[\d\s\W]+", token):
        return ""
    if _BRANDISH.search(token):
        return ""
    return token


def _resolve_customer_display_first_name(memory: dict, push: str) -> str:
    cust = normalize_text(memory.get("customer_name") or "")
    if cust:
        hint = extract_personal_name_from_push_name(cust)
        if hint:
            return hint
    if push:
        hint = extract_personal_name_from_push_name(push)
        if hint:
            return hint
        bn = first_bangla_given_token(push)
        if bn:
            return bn
    return ""


def build_suggested_customer_honorific_form(session_id: str) -> str:
    memory = get_active_lead_memory(session_id, "sales") or {}
    lead = get_lead_by_session(session_id) or {}
    push = normalize_text(lead.get("whatsapp_push_name") or "")
    display = _resolve_customer_display_first_name(memory, push)
    if not display:
        return ""
    cust = normalize_text(memory.get("customer_name") or "")
    g = infer_gender_from_whatsapp_push_name(cust or push or display)
    if g not in ("male", "female"):
        g = infer_gender_from_whatsapp_push_name(display)
    if g == "female":
        return f"{display} \u0986\u09aa\u09c1"
    if g == "male":
        return f"{display} \u09ad\u09be\u0987\u099c\u09be\u09a8"
    return ""


def _safe_hint(fn, *args, **kwargs) -> str:
    try:
        return fn(*args, **kwargs) or ""
    except Exception:
        return ""


def _classify_existing_customer_intent(user_message: str) -> str:
    text = normalize_text(user_message).lower()
    if not text:
        return ""

    support_keywords = [
        "সমস্যা", "problem", "issue", "কাজ হচ্ছে না", "kaj hocche na", "পারছি না",
        "কীভাবে", "কিভাবে", "how do", "login", "dashboard", "admin panel",
        "product add", "product upload", "পণ্য add", "পণ্য আপলোড", "payment setup",
        "payment method", "gateway", "courier", "delivery", "theme", "design change",
        "ssl", "domain", "dns", "setting", "settings", "order আসছে না", "order hocche na",
    ]
    upsell_keywords = [
        "upgrade", "plan change", "higher plan", "আরো product", "আরও product",
        "আরো staff", "আরও staff", "team বেড়েছে", "team বেড়েছে", "growth",
        "scale", "bigger plan", "premium", "standard plus", "add-on", "addon",
    ]

    if any(keyword in text for keyword in support_keywords):
        return "support"
    if any(keyword in text for keyword in upsell_keywords):
        return "upsell"
    return ""


def _should_soft_upgrade_existing_customer(memory: dict) -> bool:
    package_key = normalize_text(memory.get("suggested_package") or "").lower()
    try:
        sku_count = int(memory.get("sku_count") or 0)
    except Exception:
        sku_count = 0
    try:
        team_size = int(memory.get("team_size") or 0)
    except Exception:
        team_size = 0
    try:
        days_conv = int(memory.get("days_since_conversion") or 0)
    except Exception:
        days_conv = 0

    if days_conv < 90:
        return False
    if package_key in _PACKAGE_SKU_LIMITS and sku_count:
        limit = _PACKAGE_SKU_LIMITS[package_key]
        if sku_count >= int(limit * 0.8):
            return True
    if package_key == "basic" and team_size > 1:
        return True
    if package_key == "standard" and team_size > 2:
        return True
    return bool(memory.get("growth_intent"))


def build_sales_pipeline_hint_block(
    session_id: str,
    user_message: str = "",
    history: list | None = None,
    gap_hours: float = 0,
) -> str:
    """
    Short internal checklist. LLM must NOT copy this to customer messages.
    """
    memory = get_active_lead_memory(session_id, "sales") or {}
    lead = get_lead_by_session(session_id) or {}
    push = normalize_text(lead.get("whatsapp_push_name") or "")
    cust = normalize_text(memory.get("customer_name") or "")
    stage = normalize_text(memory.get("sales_stage") or "").lower()
    lead_score = int(memory.get("lead_score") or 0)
    temperature = normalize_text(memory.get("lead_temperature") or "cold")
    objection = normalize_text(memory.get("last_objection") or "")
    lead_status = normalize_text(lead.get("status") or "").lower()
    pkg = memory.get("suggested_package")
    bt = memory.get("business_type")
    sku = memory.get("sku_count")
    price = memory.get("pricing_sent")
    addon_suggested = memory.get("addon_suggested")
    is_converted_customer = stage == "converted" or lead_status == "converted"
    history_len = len(history or [])
    direct_question_detected = _detect_direct_factual_question(user_message or "")
    price_signal_detected = _detect_price_buying_signal(user_message or "")
    customization_signal_detected = _detect_customization_buying_signal(user_message or "")
    explain_signal_detected = _detect_explain_mode_signal(user_message or "")
    messy_input_detected = _looks_like_messy_or_voice_input(user_message or "")
    hesitation_detected = _detect_hesitation_signal(user_message or "")
    buy_signal_detected = _detect_strong_buy_signal(user_message or "")
    demo_signal_detected = _detect_demo_signal(user_message or "")
    ok_dead_end_detected = _detect_ok_after_dead_end(user_message or "", history)
    active_mode = _infer_active_reply_mode(
        buy_signal=buy_signal_detected,
        demo_signal=demo_signal_detected,
        explain_signal=explain_signal_detected,
        price_signal=price_signal_detected,
        direct_q=direct_question_detected,
        customization_signal=customization_signal_detected,
        hesitation=hesitation_detected,
        ok_dead_end=ok_dead_end_detected,
        stage=stage,
    )

    lines = [
        "\u0995\u09a5\u09cb\u09aa\u0995\u09a5\u09a8\u09c7\u09b0 \u09b2\u0995\u09cd\u09b7\u09cd\u09af (internal \u2014 client-facing \u099f\u09c7\u0995\u09cd\u09b8\u09cd\u099f\u09c7 \u0995\u09aa\u09bf \u0995\u09b0\u09ac\u09c7\u09a8 \u09a8\u09be):",
        (
            "\u09ae\u09c2\u09b2 \u09aa\u09cd\u09b0\u09ac\u09be\u09b9: \u09b8\u09be\u09b2\u09be\u09ae/\u09b8\u09ae\u09cd\u09ac\u09cb\u09a7\u09a8 \u2192 \u09ac\u09cd\u09af\u09ac\u09b8\u09be\u09b0 \u0985\u09ac\u09b8\u09cd\u09a5\u09be \u09ac\u09cb\u099d\u09be \u2192 \u09b8\u09ae\u09b8\u09cd\u09af\u09be/\u099a\u09be\u09b9\u09bf\u09a6\u09be \u2192 eBitans \u09b8\u09ae\u09be\u09a7\u09be\u09a8 \u2192 \u09aa\u09cd\u09af\u09be\u0995\u09c7\u099c suggest \u2192 "
            "\u09ac\u09be\u09b0\u09cd\u09b7\u09bf\u0995 \u09b8\u09c1\u09ac\u09bf\u09a7\u09be + special offer tone \u2192 \u09ae\u09be\u09b8\u09bf\u0995 \u09a6\u09bf\u09df\u09c7 \u09b6\u09c1\u09b0\u09c1 \u2192 add-on \u2192 \u0995\u09cd\u09b2\u09cb\u099c/CTA\u0964"
        ),
        "- [HARD RULE] প্রত্যেক reply দেওয়ার আগে current customer message-এর সাথে customer-এর আগের শেষ 2টা message এবং bot-এর আগের শেষ 2টা message mentally compare করে topic বুঝুন। recent context না বুঝে নতুন reply শুরু করা যাবে না।",
    ]

    sug = build_suggested_customer_honorific_form(session_id)
    if sug:
        lines.insert(
            2,
            f"- **\u09b8\u09ae\u09cd\u09ac\u09cb\u09a7\u09a8 \u09b6\u0995\u09cd\u09a4 \u09a8\u09bf\u09df\u09ae:** customer-\u098f\u09b0 \u09a8\u09be\u09ae \u09a7\u09b0\u09c7 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09b2\u09c7 \u0985\u09ac\u09b6\u09cd\u09af\u0987 \u00ab{sug}\u00bb \u099f\u09be\u0987\u09aa \u09ab\u09b0\u09cd\u09ae (\u09a8\u09be\u09ae + *\u0986\u09aa\u09c1* \u09ac\u09be \u09a8\u09be\u09ae + *\u09ad\u09be\u0987\u099c\u09be\u09a8*)\u2014\u09b6\u09c1\u09a7\u09cb \u09a8\u09be\u09ae + \ud83d\ude42/\u0995\u09ae\u09be \u09a6\u09bf\u09df\u09c7 \u09b6\u09c1\u09b0\u09c1 **\u09a8\u09bf\u09b7\u09c7\u09a7**\u0964",
        )

    if cust:
        customer_given_name = extract_personal_name_from_push_name(cust) or cust
        lines.append(
            f'- সম্বোধন: full name "{cust}" বলবেন না; শুধু natural given/ডাক নাম '
            f'"{customer_given_name}" + যৌক্তিক হলে ভাইজান/আপু ব্যবহার করুন।'
        )
    elif push:
        hint_name = extract_personal_name_from_push_name(push)
        if hint_name:
            lines.append(f'- \u09b8\u09ae\u09cd\u09ac\u09cb\u09a7\u09a8: "{push}" \u2014 \u09ae\u09be\u09a8\u09c1\u09b7\u09c7\u09b0 \u09a8\u09be\u09ae \u09ae\u09a8\u09c7 \u09b9\u09b2\u09c7 "{hint_name}" + \u09ad\u09be\u0987\u099c\u09be\u09a8/\u0986\u09aa\u09c1; \u09a6\u09cb\u0995\u09be\u09a8/\u09ac\u09cd\u09b0\u09cd\u09af\u09be\u09a8\u09cd\u09a1 \u09ae\u09a8\u09c7 \u09b9\u09b2\u09c7 \u09b9\u09be\u09b2\u0995\u09be \u09a8\u09be\u09ae \u099c\u09bf\u099c\u09cd\u099e\u09c7\u09b8 \u0995\u09b0\u09c1\u09a8\u0964')
        else:
            lines.append(f'- \u09b8\u09ae\u09cd\u09ac\u09cb\u09a7\u09a8: "{push}" \u09ac\u09cd\u09b0\u09cd\u09af\u09be\u09a8\u09cd\u09a1/\u09b6\u09aa \u09ae\u09a8\u09c7 \u09b9\u09b2\u09c7 \u09b9\u09be\u09b2\u0995\u09be \u09a8\u09be\u09ae \u099c\u09bf\u099c\u09cd\u099e\u09c7\u09b8 \u0995\u09b0\u09c1\u09a8\u0964')
    else:
        lines.append('- \u09b8\u09ae\u09cd\u09ac\u09cb\u09a7\u09a8: \u09a8\u09be\u09ae \u09a8\u09bf\u09b6\u09cd\u099a\u09bf\u09a4 \u09a8\u09be \u09b9\u09b2\u09c7 \u09aa\u09cd\u09b0\u09a5\u09ae reply-\u09a4\u09c7\u0987 \u09a8\u09be\u09ae \u099c\u09bf\u099c\u09cd\u099e\u09c7\u09b8 \u0995\u09b0\u09c1\u09a8\u0964 \u09a8\u09be\u09ae \u09aa\u09be\u0993\u09df\u09be\u09b0 \u09aa\u09b0 \u09a5\u09c7\u0995\u09c7 \u09b8\u09ac\u09b8\u09ae\u09df \u09a8\u09be\u09ae + \u0986\u09aa\u09c1/\u09ad\u09be\u0987\u099c\u09be\u09a8\u0964')

    if history_len == 0 and stage in ("new", ""):
        lines.append(
            "- [HARD RULE — NEW CHAT OPENER] এটি নতুন conversation। customer যাই বলুক, প্রথম reply অবশ্যই 2টি আলাদা message হবে: "
            "(1) সালাম + নিজের নাম introduce + customer-এর নামে সম্বোধন; "
            "(2) custom ও theme-based eCommerce website development service এবং monthly/yearly subscription short করে বলে "
            "একটাই clear intent question: customer নতুন website তৈরি করতে চান, নাকি feature/pricing/demo/process জানতে চান।"
        )
    if history_len > 5:
        lines.append(
            "- [HARD RULE] এটি ongoing conversation। eBitans কী, service intro, package table বা generic sales intro আবার explain করবেন না।"
        )
    if stage != "new" and gap_hours > 2:
        lines.append(
            "- [HARD RULE] Returning lead। reply শুরু করুন আগের কথার সূত্র ধরে; নতুন conversation-এর মতো discovery/pitch restart করবেন না।"
        )

    if is_converted_customer:
        intent_kind = _classify_existing_customer_intent(user_message)
        converted_lines = [
            "\u09aa\u09c7\u0987\u09a1/\u098f\u0995\u09cd\u09b8\u09bf\u09b8\u09cd\u099f\u09bf\u0982 customer context (internal \u2014 client-facing \u09a8\u09df):",
            "- [HARD RULE] Customer already paid/converted। sales discovery, package suggest, price push, FOMO, loss aversion, price anchoring, closing ladder suppress করুন।",
            "- Tone: existing customer support-first। প্রথমে warmly acknowledge করুন যে তিনি already আমাদের client।",
            "- eBitans কী / কোন package / কেন website — এগুলো explain করবেন না, unless customer নিজে specifically জিজ্ঞেস করে।",
            "- Support-type প্রশ্ন হলে direct help tone-এ answer করুন; sales CTA বা offer push করবেন না।",
            "- Upgrade/add-on শুধুমাত্র customer growth/extra need signal দিলে বলবেন; otherwise support/onboarding-first থাকুন।",
        ]
        if intent_kind == "support":
            converted_lines.append("- Current intent: support। direct troubleshooting/help-first reply দিন।")
        elif intent_kind == "upsell":
            converted_lines.append("- Current intent: growth/upgrade। current setup acknowledge করে relevant upgrade/add-on suggest করুন, hard sell না।")
        else:
            converted_lines.append("- Current intent unclear। support-friendly general assistance tone রাখুন।")

        from bot.sales.customer_success import build_onboarding_hint, build_customer_success_hint
        ob = _safe_hint(build_onboarding_hint, memory)
        if ob:
            converted_lines.append(ob)
        days_conv = int(memory.get("days_since_conversion") or 0)
        cs = _safe_hint(build_customer_success_hint, memory, days_conv)
        if cs:
            converted_lines.append(cs)
        if _should_soft_upgrade_existing_customer(memory):
            converted_lines.append(
                "- Existing customer upgrade opportunity: support/need clear হলে softly mention করতে পারেন যে বর্তমান usage/growth অনুযায়ী higher plan বা relevant add-on future-safe হতে পারে।"
            )
        converted_lines.append(
            "- [HARD RULE] এক reply-এ ১টার বেশি question করবেন না। যদি customer support issue বলে, আগে answer/help, পরে clarification."
        )
        return "\n".join(converted_lines)

    # Multi-session continuity (#49)
    if gap_hours > 0:
        from bot.sales.sentiment_engine import build_continuity_hint
        h = _safe_hint(build_continuity_hint, memory, gap_hours)
        if h:
            lines.append(h)

    # Lead temperature style (#2)
    from bot.sales.sentiment_engine import get_temperature_style_hint
    temp_h = _safe_hint(get_temperature_style_hint, temperature)
    if temp_h:
        lines.append(temp_h)

    # Per-message signals: question-first, mirroring (hard), sentiment, exit, hesitation
    if user_message:
        context_bind_hint = _build_context_bind_hint(user_message, history)
        if context_bind_hint:
            lines.append(context_bind_hint)

        if direct_question_detected:
            lines.append(
                "[DIRECT QUESTION DETECTED] Customer সরাসরি factual প্রশ্ন করেছে।\n"
                "Rule: আগে ২ লাইনে সরাসরি উত্তর দাও, তারপর একটাই follow-up question।\n"
                "discovery question এখন করা যাবে না।"
            )

        if price_signal_detected:
            lines.append(
                "[BUYING SIGNAL — PRICE] Customer price জানতে চাইছে।\n"
                "Exact price/amount বলবেন না। current offer আছে বলে mobile number ও suitable call time চাইবেন, যেন representative call করে details explain করতে পারে।\n"
                "Discovery-তে যাওয়া নিষেধ।"
            )

        if customization_signal_detected:
            lines.append(
                "[BUYING SIGNAL — CUSTOMIZATION] Customer customize করা যায় কিনা জিজ্ঞেস করছে।\n"
                "সরাসরি বলুন: হ্যাঁ, 90% থেকে 95% পর্যন্ত customize সম্ভব।\n"
                "তারপর একটাই follow-up: design, feature, নাকি admin flow — কোনটা দরকার?"
            )

        if explain_signal_detected:
            lines.append(
                "[EXPLAIN MODE DETECTED] Customer system/process বুঝতে চাইছে।\n"
                "Rule: package/payment/offer push করবেন না। আগে ২-৪ লাইনে বুঝান website কীভাবে কাজ করে:\n"
                "1) customer website থেকে product দেখে order করবে\n"
                "2) owner admin panel থেকে product/order/customer manage করবে\n"
                "3) payment/courier/manual delivery setup করা যাবে\n"
                "শেষে একটাই focused question করুন।"
            )

        if messy_input_detected:
            lines.append(
                "[MESSY/VOICE INPUT] Customer অনেক কিছু বলেছে।\n"
                "Rule: আগে ২ লাইনে summarize করো কী বুঝলে, তারপর confirm চাও, তারপর একটাই focused question।\n"
                "Multiple question একসাথে করা যাবে না।"
            )


        # Reply mode hints — injected based on active_mode
        if active_mode == "hesitation":
            lines.append(
                "[HESITATION MODE] Customer অনিশ্চিত বা কম committed। এই reply-এ:\n"
                "- কোনো hard package push, payment step, offer escalation, add-on pitch, handoff CTA, FOMO, urgency করা যাবে না\n"
                "- যদি package mention করতেই হয়, safe recommendation tone-এ একটাই package range বলবেন; final close বা payment-এ যাবেন না\n"
                "- এক লাইনে reassurance দিন, তারপর একটাই gentle clarifying question\n"
                "- Customer uncertain হলে conversation slow করুন; same reply-এ package + offer + add-on + payment + handoff stack করা নিষেধ\n"
                "- Example: 'বুঝলাম, কোনো তাড়া নেই। roughly কত product দিয়ে start করতে চাইছেন?'"
            )
        elif active_mode == "demo":
            lines.append(
                "[DEMO MODE] Customer demo/reference/design জানতে চাইছে।\n"
                "- Priority: relevant live site link বা demo share করুন (knowledge-এ আছে)\n"
                "- Package push বা payment step এখন করা যাবে না\n"
                "- Demo share করার পরে একটাই question: কেমন লাগল বা কোন দিকটা বেশি দরকার?"
            )
        elif active_mode == "explain":
            lines.append(
                "[EXPLAIN MODE] Customer website/system/process কীভাবে কাজ করে সেটা বুঝতে চাইছে।\n"
                "- Package recommendation, offer, payment instruction বা handoff CTA এখন করা যাবে না\n"
                "- Concrete overview দিন: coding ছাড়া branded eCommerce website, product/category, order, customer, payment, courier, domain ও hosting\n"
                "- আগে overview দিন; শেষে একটাই discovery question করুন: customer কী ধরনের product বিক্রি করেন\n"
                "- 'কোন part আগে clear করবেন—order/admin/payment/courier?' ধরনের menu question করবেন না"
            )
        elif active_mode == "commitment":
            lines.append(
                "[COMMITMENT MODE] Customer current message-এ clear buy/payment commitment দিয়েছে।\n"
                "- Package confirm করুন, price বলুন, payment step clearly দিন\n"
                "- Discovery বা feature pitch এখন করা যাবে না\n"
                "- Flow: package → price → payment number/method → transaction ID পাঠানোর instruction"
            )
        elif active_mode == "reengage":
            lines.append(
                "[RE-ENGAGE MODE] Customer 'ওকে/জি' বলেছে bot-এর একটা dead-end note-এর পরে।\n"
                "- Team/office hour note repeat করা যাবে না\n"
                "- Conversation resume করুন: আগে কোন topic চলছিল সেটা ধরে এগিয়ে যান\n"
                "- একটা direct, useful question বা relevant next step দিন"
            )

        from bot.sales.sentiment_engine import (
            build_question_first_hint,
            build_mirroring_hint,
            detect_sentiment,
            get_sentiment_tone_hint,
            calculate_hesitation_score,
            get_hesitation_hint,
            build_exit_intent_hint,
        )
        from bot.sales.reply_guardrails import (
            build_mirror_pre_prompt_hint,
            get_fab_hint_for_message,
            get_preemptive_objection_hint,
        )

        # Short affirmative reply — inject bot's last message so it can continue
        _affirmatives = {
            "ji", "জি", "hum", "হুম", "ha", "হ্যাঁ", "han", "হ্যা", "ok", "okay",
            "den", "দেন", "bolen", "বলেন", "koren", "করেন", "bujhan", "বুঝান",
            "thik", "ঠিক", "theek", "accha", "আচ্ছা", "acha", "sure", "yes",
            "bolun", "বলুন", "proceed", "next", "go", "start", "shuru", "শুরু",
        }
        _norm_msg = normalize_text(user_message).lower().strip().rstrip(".")
        _is_short_affirmative = (
            len(_norm_msg.split()) <= 3
            and any(aff in _norm_msg.split() or _norm_msg == aff for aff in _affirmatives)
        )
        if _is_short_affirmative and history:
            _last_bot_msgs = [
                normalize_text(m.get("content") or "")
                for m in reversed(history[-6:])
                if normalize_text(m.get("role") or "") == "assistant"
            ]
            if _last_bot_msgs:
                _last_bot = _last_bot_msgs[0][:300]
                lines.append(
                    f"[HARD RULE — SHORT AFFIRMATIVE DETECTED]\n"
                    f"Customer শুধু '{user_message}' বলেছে — এটা আগের message-এ agree করা বা continue করার signal।\n"
                    f"আপনার আগের message ছিল: «{_last_bot}»\n"
                    f"এখন ওই message-এর সরাসরি continuation দিন — নতুন topic শুরু করবেন না, "
                    f"আগে যা বলেছিলেন বা promise করেছিলেন সেটাই এখন deliver করুন।"
                )

        # #52 Hard mirror enforcement (pre-prompt, not just hint)
        hard_mirror = _safe_hint(build_mirror_pre_prompt_hint, user_message)
        if hard_mirror:
            lines.append(hard_mirror)
        else:
            mir = _safe_hint(build_mirroring_hint, user_message)
            if mir:
                lines.append(mir)

        q_h = _safe_hint(build_question_first_hint, user_message)
        if q_h and not direct_question_detected and not price_signal_detected and not customization_signal_detected:
            lines.append(q_h)
        sentiment = _safe_hint(detect_sentiment, user_message, history) or "unknown"
        s_h = _safe_hint(get_sentiment_tone_hint, sentiment)
        if s_h:
            lines.append(f"[Sentiment: {sentiment}] {s_h}")
        exit_h = _safe_hint(build_exit_intent_hint, user_message, session_id)
        if exit_h:
            lines.append(exit_h)
        try:
            h_score = calculate_hesitation_score(user_message, history, memory)
            if h_score > 15:
                lines.append(get_hesitation_hint(h_score))
        except Exception:
            pass

        # #14 FAB Formula — smart row inject based on detected pain
        fab = _safe_hint(get_fab_hint_for_message, user_message, memory)
        if fab:
            lines.append(fab)

        # #46 Objection Pre-emption
        preempt = _safe_hint(get_preemptive_objection_hint, user_message, stage)
        if preempt:
            lines.append(preempt)

    # Discovery checklist (#1)
    from bot.sales.discovery_engine import build_discovery_hint_block, detect_business_path
    bpath = ""
    if user_message:
        bpath = _safe_hint(detect_business_path, user_message, history)
    bpath = bpath or normalize_text(memory.get("business_path") or "")
    disc = _safe_hint(build_discovery_hint_block, memory, bpath)
    if disc and not direct_question_detected and not price_signal_detected and not customization_signal_detected:
        lines.append(disc)

    # Main focus based on stage
    if price_signal_detected:
        lines.append("- এই reply-এর focus: price/plan question-এর direct answer + 1টা preference question। discovery/pitch reset নয়।")
    elif customization_signal_detected:
        lines.append("- এই reply-এর focus: customization question-এর direct answer + customer ঠিক কোন customization চায় সেটা 1টা question-এ clear করা।")
    elif messy_input_detected:
        lines.append("- এই reply-এর focus: summarize → confirm → 1টা focused question। assumption কম রাখুন।")
    elif not bt and not sku:
        lines.append("- \u098f\u0987 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987\u09b0 \u09ab\u09cb\u0995\u09be\u09b8: \u09ac\u09cd\u09af\u09ac\u09b8\u09be \u0995\u09c0, \u0995\u09c0\u09ad\u09be\u09ac\u09c7 \u099a\u09b2\u099b\u09c7\u2014\u09b8\u09b0\u09cd\u09ac\u09cb\u099a\u09cd\u099a \u09e7\u099f\u09be \u09ae\u09c2\u09b2 \u09aa\u09cd\u09b0\u09b6\u09cd\u09a8\u0964")
    elif not sku:
        lines.append("- \u098f\u0987 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987\u09b0 \u09ab\u09cb\u0995\u09be\u09b8: \u09aa\u09cd\u09b0\u09cb\u09a1\u09be\u0995\u09cd\u099f/SKU \u09b8\u0982\u0996\u09cd\u09af\u09be \u09ac\u09be \u0986\u09a8\u09c1\u09ae\u09be\u09a8\u09bf\u0995 \u09b0\u09c7\u099e\u09cd\u099c (\u09aa\u09cd\u09af\u09be\u0995\u09c7\u099c suggest-\u098f\u09b0 \u099c\u09a8\u09cd\u09af)\u0964")
    elif sku and not pkg:
        lines.append("- \u098f\u0987 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987\u09b0 \u09ab\u09cb\u0995\u09be\u09b8: \u09b8\u0982\u0996\u09cd\u09af\u09be \u0985\u09a8\u09c1\u09af\u09be\u09df\u09c0 \u09aa\u09c1\u09b0\u09cb\u09aa\u09c1\u09b0\u09bf \u09aa\u09cd\u09af\u09be\u0995\u09c7\u099c recommend + \u0995\u09c7\u09a8 \u09ab\u09bf\u099f \u09b8\u0982\u0995\u09cd\u09b7\u09c7\u09aa\u09c7\u0964")
    elif pkg and not price:
        lines.append("- \u098f\u0987 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987\u09b0 \u09ab\u09cb\u0995\u09be\u09b8: \u09ae\u09be\u09b8\u09bf\u0995+\u09ac\u09be\u09b0\u09cd\u09b7\u09bf\u0995 \u09ae\u09c2\u09b2\u09cd\u09af; \u09ac\u09be\u09b0\u09cd\u09b7\u09bf\u0995\u09c7 \u09b8\u09be\u09b6\u09cd\u09b0\u09df + special offer \u09b8\u09ae\u09cd\u09ad\u09be\u09ac\u09a8\u09be\u0964")
    elif stage in ("converted", "hot_lead", "price_discussed") and pkg and not addon_suggested:
        lines.append(
            "- \u098f\u0987 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987\u09b0 \u09ab\u09cb\u0995\u09be\u09b8: package confirmed \u09ac\u09be close-\u098f\u09b0 \u0995\u09be\u099b\u09be\u0995\u09be\u099b\u09bf \u2014 business type \u0985\u09a8\u09c1\u09af\u09be\u09df\u09c0 "
            "\u09e7-\u09e8\u099f\u09be relevant add-on service naturally suggest \u0995\u09b0\u09c1\u09a8\u0964 \u098f\u0995\u09b8\u09be\u09a5\u09c7 \u09b8\u09ac add-on \u099a\u09be\u09aa\u09be\u09ac\u09c7\u09a8 \u09a8\u09be\u0964 "
            "\u0989\u09a6\u09be\u09b9\u09b0\u09a3: \u09a8\u09a4\u09c1\u09a8 \u09ac\u09cd\u09af\u09ac\u09b8\u09be \u09b9\u09b2\u09c7 Ready to SELL + Product Upload; Facebook seller \u09b9\u09b2\u09c7 Advance Payment + SMS Pack; "
            "physical shop \u09b9\u09b2\u09c7 POS; service business \u09b9\u09b2\u09c7 Booking System\u0964 "
            "add-on offer \u0995\u09b0\u09be\u09b0 \u09aa\u09b0\u09c7 addon_suggested = true set \u0995\u09b0\u09c1\u09a8\u0964"
        )
    else:
        lines.append(
            "- \u098f\u0987 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987\u09b0 \u09ab\u09cb\u0995\u09be\u09b8: \u09ae\u09be\u09b8\u09bf\u0995 \u09a6\u09bf\u09df\u09c7 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09c7\u0993 \u09a8\u09c7\u0993\u09df\u09be \u09af\u09be\u09df, yearly-\u09a4\u09c7 upgrade \u099f\u09cb\u09a8; \u09aa\u09b0\u09bf\u09b7\u09cd\u0995\u09be\u09b0 \u0995\u09cd\u09b2\u09cb\u099c\u09bf\u0982 CTA (trial / next step / \u09b9\u09be\u09a4\u09c7 \u09b9\u09be\u09a4\u09c7 \u09b9\u09c7\u09b2\u09cd\u09aa)\u0964"
        )

    # Package justification + Objection bridge + Closing ladder (#33 #34 #35)
    from bot.sales.closing_engine import (
        get_package_justification_hint,
        get_objection_bridge_hint,
        get_closing_hint_block,
    )
    pkg_just = _safe_hint(get_package_justification_hint, memory)
    if pkg_just:
        lines.append(pkg_just)
    if objection and stage == "objection":
        bridge = _safe_hint(get_objection_bridge_hint, objection, memory)
        if bridge:
            lines.append(bridge)
    if stage in ("package_recommended", "price_discussed", "hot_lead", "objection"):
        closing = _safe_hint(get_closing_hint_block, stage, lead_score, objection, memory)
        if closing:
            lines.append(closing)

    # Vertical + Seasonal + Competitor + Loss aversion + FOMO + ROI + Annual (#9 #17 #23 #24 #25 #41 #42 #45)
    from bot.sales.vertical_pitches import (
        build_vertical_pitch_hint,
        build_seasonal_hint,
        build_competitor_hint,
        build_loss_aversion_hint,
        get_fomo_message,
        build_roi_hint,
        build_annual_framing_hint,
        build_price_anchoring_hint,
    )
    if bt:
        v = _safe_hint(build_vertical_pitch_hint, memory)
        if v:
            lines.append(v)
    seasonal = _safe_hint(build_seasonal_hint, memory, user_message)
    if seasonal:
        lines.append(seasonal)
    if user_message:
        comp = _safe_hint(build_competitor_hint, user_message, memory)
        if comp:
            lines.append(comp)
    # Gate loss-aversion + FOMO — suppress in hesitation/demo mode
    if active_mode not in ("hesitation", "demo", "explain"):
        loss = _safe_hint(build_loss_aversion_hint, memory, stage)
        if loss:
            lines.append(loss)
    if pkg and active_mode not in ("hesitation", "demo", "explain"):
        annual = _safe_hint(build_annual_framing_hint, memory)
        if annual:
            lines.append(annual)
        anchoring = _safe_hint(build_price_anchoring_hint, memory)
        if anchoring:
            lines.append(anchoring)
    roi = _safe_hint(build_roi_hint, memory)
    if roi and active_mode not in ("hesitation", "demo", "explain"):
        lines.append(roi)
    if bt and stage in ("exploring", "qualified", "objection") and active_mode not in ("hesitation", "demo", "explain"):
        fomo = _safe_hint(get_fomo_message, bt)
        if fomo:
            lines.append(f"[Competitor FOMO] Naturally mention \u0995\u09b0\u09c1\u09a8: {fomo}")

    # Payment handoff — only when the current customer message clearly commits.
    from bot.sales.customer_success import (
        build_payment_handoff_hint,
        build_onboarding_hint,
        build_customer_success_hint,
    )
    if active_mode == "commitment":
        ph = _safe_hint(build_payment_handoff_hint, memory)
        if ph:
            lines.append(ph)
    ob = _safe_hint(build_onboarding_hint, memory)
    if ob:
        lines.append(ob)
    days_conv = int(memory.get("days_since_conversion") or 0)
    cs = _safe_hint(build_customer_success_hint, memory, days_conv)
    if cs:
        lines.append(cs)

    # Escalation / back-to-bot detection (#20)
    if user_message:
        from bot.sales.sales_followup_sequences import build_escalation_hint
        esc = _safe_hint(build_escalation_hint, user_message, memory)
        if esc:
            lines.append(esc)

    # Handoff outcome classification (#19)
    from bot.sales.sales_followup_sequences import get_handoff_outcome_hint
    ho = _safe_hint(get_handoff_outcome_hint, memory, history)
    if ho:
        lines.append(ho)

    # Analytics action loop (#39)
    from bot.sales.sales_followup_sequences import build_analytics_action_hint
    analytics = _safe_hint(build_analytics_action_hint, memory)
    if analytics:
        lines.append(analytics)

    # Hard guardrails (#38)
    lines.append(
        "- \u098f\u0995 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987\u09a4\u09c7 \u09aa\u09c1\u09b0\u09cb \u09aa\u09cd\u09b0\u09ac\u09be\u09b9 \u09a0\u09c7\u09b2\u09ac\u09c7\u09a8 \u09a8\u09be\u2014\u09aa\u09cd\u09b0\u09a5\u09ae \u09b8\u09be\u09b2\u09be\u09ae\u09c7 \u09aa\u09cd\u09af\u09be\u0995\u09c7\u099c/eBitans push \u0995\u09b0\u09ac\u09c7\u09a8 \u09a8\u09be\u0964"
    )
    lines.append(
        "- Hard enforcement: reply-\u09a4\u09c7 \u09e7-\u098f\u09b0 \u09ac\u09c7\u09b6\u09bf question \u09a8\u09bf\u09b7\u09bf\u09a6\u09cd\u09a7\u0964 Known memory-\u09b0 \u09a4\u09a5\u09cd\u09af repeat \u0995\u09b0\u09c7 \u099c\u09bf\u099c\u09cd\u099e\u09c7\u09b8 \u09a8\u09bf\u09b7\u09bf\u09a6\u09cd\u09a7\u0964"
    )

    return "\n".join(lines)
