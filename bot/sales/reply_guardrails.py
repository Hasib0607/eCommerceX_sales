"""
Hard enforcement layer for reply quality (#38) and message mirroring (#52).

These run as post-processors on the LLM output — not just hints.
Violations are fixed in Python, not left to the LLM to self-correct.
"""

from __future__ import annotations

import re

from bot.utils import normalize_text
from bot.sales.direct_question_answers import (
    build_topic_mismatch_fallback,
    build_package_hosting_inclusion_answer,
    detect_primary_question_topic,
    looks_like_package_hosting_inclusion_question,
    reply_addresses_question_topic,
)
from bot.sales.overview_reply import build_ebitans_overview_reply

# ── #38 Reply Quality Guardrails ──────────────────────────────────────────────

_GREETING_PATTERNS = re.compile(
    r"^(আস্সালামুয়ালাইকুম|assalamualaikum|ওয়ালাইকুম(?:\s+আসসালাম)?|walaikum(?:\s+assalam)?|হ্যালো|hello|হ্যাই|hi\b|"
    r"স্বাগতম|welcome|শুভেচ্ছা|সুপ্রভাত|good morning|good evening|good afternoon)",
    re.I,
)

_QUESTION_SPLIT = re.compile(r"(?<=[?।])\s+")
_REINTRO_SENTENCE_PATTERNS = [
    r"eBitans .*AI পাওয়ার্ড ই-কমার্স ওয়েবসাইট তৈরির প্ল্যাটফর্ম",
    r"eBitans .*ই-কমার্স ওয়েবসাইট তৈরির প্ল্যাটফর্ম",
    r"eBitans .*professional online store",
    r"eBitans .*website builder",
    r"আমরা .*eBitans .*platform",
]

_SELF_REINTRO_PATTERN = re.compile(
    r"আমি\s+[^,।!?]{1,60}(?:\([^)]{1,40}\))?\s*,?\s*eBitans-এ\s+Sales\s+Executive\s+হিসেবে\s+"
    r"(?:কাজ\s+করি|কর্মরত\s+আছি)[—–\-,:\s]*",
    re.IGNORECASE,
)

_OVERPROMISE_CUSTOMIZE_PATTERNS = [
    r"100\s*%\s*(?:customi[sz]e|customized|customization|কাস্টমাইজ)",
    r"পুরোপুরি\s*(?:customi[sz]e|কাস্টমাইজ)",
    r"সম্পূর্ণ\s*(?:customi[sz]e|কাস্টমাইজ)",
]

_FILLER_BAN_PATTERNS = [
    r"আপনার কথা[টা]?\s*note\s*করলাম",
    r"আপনার message[টা]?\s*note\s*করলাম",
    r"আপনার মেসেজ[টা]?\s*note\s*করলাম",
    r"আপনার জন্য\s*note\s*করে?\s*রাখছি",
    r"representative[^\s]*\s*note\s*করে?\s*রাখলাম",
    r"representative[^\s]*\s*note\s*করলাম",
    r"representative[^\n।?]*জানিয়ে\s*দেব",
    r"representative[^\n।?]*জানিয়ে\s*দেব",
    r"note\s*করে\s*রাখলাম",
    r"next step[টা]?\s*short\s*কর[েে]",
    r"next step[টা]?[^\n।?]*বুঝিয়ে\s*দিচ্ছি",
    r"next step[টা]?[^\n।?]*বুঝিয়ে\s*দিচ্ছি",
    r"আমি\s*গুছিয়ে\s*দিতে\s*পারি",
    r"এই\s*topic\s*ধরেই",
    r"এই\s*point[টা]?\s*ধরেই",
    r"point[টা]?\s*ধরেই\s*আগাই",
    r"short\s*কর[েে]\s*দিতে\s*পারি",
    r"গুছিয়ে\s*বলে\s*দিতে\s*পারি",
    r"এক\s*লাইনে\s*বলুন",
    r"ঠিক\s*কোন\s*জিনিসটা\s*নিয়ে\s*বেশি\s*নিশ্চিত\s*হতে\s*চাচ্ছেন",
    r"ঠিক\s*কোন\s*জিনিসটা\s*নিয়ে\s*বেশি\s*নিশ্চিত\s*হতে\s*চাচ্ছেন",
]

_DEAD_END_RESIDUE_PATTERNS = [
    r"^\s*(আচ্ছা|ঠিক আছে|জি|জ্বি)[\s🙂,।-]*$",
    r"আপনি\s*চাইলে\s*(শুধু\s*)?(এক\s*লাইনে)?\s*বলুন",
    r"কোন\s*জায়গাটা\s*নিয়ে\s*বেশি\s*নিশ্চিত",
    r"কোন\s*জায়গাটা\s*নিয়ে\s*বেশি\s*নিশ্চিত",
    r"ঠিক\s*কোন\s*জিনিসটা\s*(নিয়ে|নিয়ে)",
    r"আরও\s*accurate\s*ভাবে\s*help\s*করতে\s*পারব",
]

_FAKE_OPS_PROMISE_PATTERNS = [
    r"এখনই\s*কল\s*দিচ্ছি",
    r"[১1]-[২2]\s*মিনিটের\s*মধ্যে\s*(connect|কানেক্ট|পৌঁছাবে|হবে)",
    r"store\s*নাম\S*\s*(একটু\s*)?reserve\s*করে\s*রাখছি",
    r"store\s*নাম\S*\s*reserve",
    r"team\s*(এখনই|এখন)\s*text\s*করবে",
    r"office\s*hour\s*শুরু\s*হলে\s*(প্রতিনিধি|একজন)\s*জানাবে",
    r"[১1]-[২2]\s*মিনিট.{0,20}contact",
]


def strip_fake_ops_promises(text: str) -> tuple[str, bool]:
    """Remove bot statements that promise operations it cannot actually perform."""
    if not text:
        return text, False
    updated = text
    modified = False
    for pattern in _FAKE_OPS_PROMISE_PATTERNS:
        new_text = re.sub(pattern, "", updated, flags=re.IGNORECASE)
        if new_text != updated:
            modified = True
            updated = new_text
    updated = re.sub(r"\s{2,}", " ", updated).strip(" ,\n।")
    return updated, modified


def count_reply_questions(text: str) -> int:
    """Count how many questions are in a reply (by ? count)."""
    return text.count("?")


def strip_extra_questions(text: str) -> str:
    """
    #38 — Keep only the FIRST question in a reply. Extra questions are removed.
    Splits on sentence boundaries and drops sentences after the first '?'.
    """
    if text.count("?") <= 1:
        return text

    sentences = re.split(r"(?<=[?!।])\s+", text)
    kept = []
    question_seen = False
    for sent in sentences:
        if "?" in sent:
            if not question_seen:
                kept.append(sent)
                question_seen = True
            # drop further questions
        else:
            kept.append(sent)
    return " ".join(kept).strip()


_GREETING_PREFIX = re.compile(
    r"^(আস্সালামুয়ালাইকুম[!,\s]*|assalamualaikum[!,\s]*|ওয়ালাইকুম(?:\s+আসসালাম)?[!,\s]*|"
    r"walaikum(?:\s+assalam)?[!,\s]*|হ্যালো[!,\s]*|hello[!,\s]*|হ্যাই[!,\s]*|hi[!,\s]+|"
    r"স্বাগতম[!,\s]*|welcome[!,\s]*|শুভেচ্ছা[!,\s]*|সুপ্রভাত[!,\s]*|"
    r"good morning[!,\s]*|good evening[!,\s]*|good afternoon[!,\s]*)",
    re.I,
)


def strip_greeting_if_mid_conversation(text: str, history: list | None) -> str:
    """
    #38 — Remove greeting prefix from reply if conversation already has messages.
    Strips only the greeting token, preserving the rest of the line.
    Applies when there are 2+ history messages (not first reply).
    """
    if not history or len(history) < 2:
        return text

    lines = text.strip().splitlines()
    if not lines:
        return text

    first_line = lines[0].strip()
    cleaned_first = _GREETING_PREFIX.sub("", first_line).strip(" ,!।")
    if cleaned_first != first_line and cleaned_first:
        lines[0] = cleaned_first
        return "\n".join(lines).strip()
    elif cleaned_first != first_line and not cleaned_first:
        # entire first line was just a greeting — drop it
        remaining = "\n".join(lines[1:]).strip()
        return remaining if remaining else text

    return text


def strip_reintroduced_service_intro(text: str, history: list | None, memory: dict | None = None) -> str:
    """
    Remove generic eBitans/service re-intro in ongoing chats.
    This is a hard guardrail for returning leads and existing customers.
    """
    memory = memory or {}
    stage = normalize_text(memory.get("sales_stage") or "").lower()
    has_prior_assistant_message = any(
        normalize_text((item or {}).get("role") or "").lower() == "assistant"
        for item in (history or [])
    )
    if not has_prior_assistant_message:
        return text
    if (not history or len(history) <= 5) and stage == "new":
        return text

    text = _SELF_REINTRO_PATTERN.sub("", text).strip()
    sentences = re.split(r"(?<=[।!?])\s+|\n+", text)
    cleaned = []
    removed = False
    for sent in sentences:
        normalized = normalize_text(sent)
        lowered = normalized.lower()
        if any(re.search(pattern, normalized, re.IGNORECASE) for pattern in _REINTRO_SENTENCE_PATTERNS):
            removed = True
            continue
        if "eBitans" in normalized and any(token in lowered for token in ["প্ল্যাটফর্ম", "platform", "service", "সার্ভিস", "website builder"]):
            removed = True
            continue
        cleaned.append(sent)
    if removed:
        result = " ".join(part.strip() for part in cleaned if part and part.strip()).strip()
        return result or text
    return text


def normalize_customization_overpromise(text: str) -> str:
    """
    Prevent overpromising customization. We should never say 100% customize.
    Normalize all such wording to 90-95% customization.
    """
    if not text:
        return text

    updated = text
    for pattern in _OVERPROMISE_CUSTOMIZE_PATTERNS:
        updated = re.sub(
            pattern,
            "90% থেকে 95% পর্যন্ত customize",
            updated,
            flags=re.IGNORECASE,
        )

    updated = re.sub(
        r"অনেকটাই\s+customize\s+করা\s+যাবে",
        "90% থেকে 95% পর্যন্ত customize করা যাবে",
        updated,
        flags=re.IGNORECASE,
    )
    updated = re.sub(
        r"অনেকটাই\s+কাস্টমাইজ\s+করা\s+যাবে",
        "90% থেকে 95% পর্যন্ত customize করা যাবে",
        updated,
        flags=re.IGNORECASE,
    )
    return updated


def _build_human_fallback_reply(user_message: str, memory: dict | None = None) -> str:
    memory = memory or {}
    text = normalize_text(user_message).lower()
    suggested_package = normalize_text(memory.get("suggested_package") or "")
    business_type = normalize_text(memory.get("business_type") or "")
    sku_count = memory.get("sku_count")

    if any(token in text for token in ["price", "দাম", "কত টাকা", "yearly", "বার্ষিক", "বাৎসরিক", "monthly", "মাসিক"]):
        if suggested_package and suggested_package.lower() == "basic":
            return "জি 🙂 Basic-এর জন্য monthly আর yearly দুই option-ই আছে। আপনি monthly নাকি yearly prefer করছেন?"
        return "জি 🙂 monthly আর yearly দুই option-ই আছে। আপনি monthly নাকি yearly sideটা জানতে চাচ্ছেন?"
    if any(token in text for token in ["customize", "customization", "কাস্টমাইজ", "custom"]):
        return "জি 🙂 90% থেকে 95% পর্যন্ত customize করা যাবে। design, feature, নাকি admin flow—কোনটা বেশি দরকার?"
    if any(token in text for token in ["category", "ক্যাটাগরি", "কী ধরনের", "কি ধরনের"]):
        return "জি 🙂 এটা clear করি আগে। আপনি ঠিক কোন ধরনের product বা business নিয়ে site করতে চাচ্ছেন?"
    if text in {"ok", "okay", "oke", "ওকে", "জি", "ji", "hmm", "hm", "হুম", "আচ্ছা", "accha"}:
        if business_type and not sku_count:
            return f"{business_type} business ধরে এগোই 🙂 আনুমানিক কয়টা product/SKU দিয়ে start করবেন?"
        if suggested_package:
            return f"তাহলে *{suggested_package.title()}* package ধরেই রাখছি 🙂 আপনি monthly নিতে চান, নাকি yearly optionটা দেখতে চান?"
        return "ঠিক আছে 🙂 তাহলে আগে আপনার business typeটা clear করি—পোশাক, খাবার, gadget, নাকি অন্য কিছু?"
    if business_type and not sku_count:
        return f"{business_type} business ধরে বলছি 🙂 আনুমানিক কয়টা product/SKU থাকবে?"
    return "জি 🙂 আমি clear করে সাহায্য করতে চাই। আপনি price, demo, নাকি setup flow—কোনটা আগে জানতে চান?"


def _looks_like_dead_end_residue(reply_text: str) -> bool:
    text = normalize_text(reply_text).lower()
    if not text:
        return True
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _DEAD_END_RESIDUE_PATTERNS)


def strip_banned_filler_phrases(reply_text: str, user_message: str = "", memory: dict | None = None) -> tuple[str, bool]:
    if not reply_text:
        return reply_text, False

    modified = False
    updated = reply_text
    for pattern in _FILLER_BAN_PATTERNS:
        new_text = re.sub(pattern, "", updated, flags=re.IGNORECASE)
        if new_text != updated:
            modified = True
            updated = new_text

    updated = re.sub(r"\s{2,}", " ", updated).strip(" ,\n।")
    if modified and (
        not updated
        or len(normalize_text(updated)) < 18
        or updated.startswith("জি 🙂")
        or "বুঝিয়ে দিচ্ছি" in normalize_text(updated).lower()
        or "বুঝিয়ে দিচ্ছি" in normalize_text(updated).lower()
        or _looks_like_dead_end_residue(updated)
    ):
        updated = _build_human_fallback_reply(user_message, memory)
    return updated, modified


def replace_dead_end_filler_reply(reply_text: str, user_message: str = "", memory: dict | None = None) -> tuple[str, bool]:
    """Replace vague filler-only replies even when no exact banned phrase matched."""
    if not reply_text:
        return reply_text, False
    text = normalize_text(reply_text)
    lowered = text.lower()
    if len(text) > 180:
        return reply_text, False
    if _looks_like_dead_end_residue(text) or (
        any(token in lowered for token in ["note", "নোট", "এই topic", "এই point", "next step"])
        and not any(token in lowered for token in ["price", "দাম", "demo", "ডেমো", "product", "package", "প্যাকেজ", "payment", "পেমেন্ট"])
    ):
        return _build_human_fallback_reply(user_message, memory), True
    return reply_text, False


def detect_repeated_known_facts(text: str, memory: dict) -> list[str]:
    """
    #38 — Detect if the reply re-states facts the customer already told us.
    Returns list of violation labels (for logging/warning, not auto-fix).
    """
    violations = []
    t = normalize_text(text).lower()

    product_count_phrases = ("কতটি পণ্য", "কত প্রোডাক্ট", "product count", "sku count", "how many product")
    business_type_phrases = ("আপনার ব্যবসা কী", "কী ব্যবসা করেন", "what business", "business type")

    if memory.get("sku_count"):
        if any(p.lower() in t for p in product_count_phrases):
            violations.append("re_asking_sku_count")

    if memory.get("business_type"):
        if any(p.lower() in t for p in business_type_phrases):
            violations.append("re_asking_business_type")

    if memory.get("customer_name"):
        pass  # name usage is fine

    return violations


# ── #52 Message Mirroring — hard length enforcement ──────────────────────────

_SHORT_MSG_WORD_LIMIT = 7    # user messages at or under this are "short"
_SHORT_REPLY_LINE_LIMIT = 4  # when user is short, bot reply must be ≤ this many lines


def classify_user_message_length(user_message: str) -> str:
    """Return 'short', 'medium', or 'long' based on word count."""
    words = user_message.strip().split()
    n = len(words)
    if n <= _SHORT_MSG_WORD_LIMIT:
        return "short"
    if n <= 25:
        return "medium"
    return "long"


def enforce_reply_length_for_short_message(reply_text: str, user_message: str) -> str:
    """
    #52 — If user sent a short message (≤7 words), trim reply to max 4 lines.
    Preserves the most important lines (keeps first 4 non-empty lines).
    """
    if classify_user_message_length(user_message) != "short":
        return reply_text

    lines = [l for l in reply_text.strip().splitlines() if l.strip()]
    if len(lines) <= _SHORT_REPLY_LINE_LIMIT:
        return reply_text

    trimmed = "\n".join(lines[:_SHORT_REPLY_LINE_LIMIT])
    return trimmed


def build_mirror_pre_prompt_hint(user_message: str) -> str:
    """
    #52 — Returns a HARD constraint string to prepend into memory_context
    when user sent a short message. This forces the LLM before it generates.
    """
    length_type = classify_user_message_length(user_message)
    if length_type == "short":
        return (
            "[HARD RULE — এই reply-এ strictly follow করুন]\n"
            "Customer মাত্র কয়েকটা word লিখেছে। তাই reply সর্বোচ্চ 3 লাইন হবে। "
            "কোনো paragraph, কোনো list নয়। Direct, warm, এক ভাবনা।"
        )
    return ""


# ── #14 FAB Formula — smart row selection ────────────────────────────────────

_FAB_ROWS = [
    {
        "keywords": ["order miss", "order হারিয়ে", "order track", "অর্ডার মিস", "অর্ডার হারায়"],
        "feature": "Admin panel order management",
        "advantage": "সব order এক জায়গায় দেখা যায়",
        "benefit": "কোনো order miss হবে না, customer-ও সন্তুষ্ট থাকবে",
    },
    {
        "keywords": ["fake", "ফেক", "fraud", "ফ্রড", "return", "রিটার্ন"],
        "feature": "Courier Fraud Check",
        "advantage": "Phone দিয়ে delivery history দেখা যায়",
        "benefit": "Return আর ক্ষতি কমে",
    },
    {
        "keywords": ["payment", "পেমেন্ট", "bkash", "বিকাশ", "nagad", "নগদ", "online pay", "gateway"],
        "feature": "bKash / Nagad / Rocket / SSLCommerz built-in",
        "advantage": "আলাদা setup লাগে না, সাথেই দেওয়া আছে",
        "benefit": "Customer যেকোনো gateway-তে pay করতে পারবে",
    },
    {
        "keywords": ["courier", "কুরিয়ার", "delivery", "ডেলিভারি", "redx", "pathao", "steadfast", "ecourier"],
        "feature": "RedX / Pathao / Steadfast / eCourier integration",
        "advantage": "Admin থেকে one-click pickup request",
        "benefit": "সময় বাঁচে, ভুল কমে",
    },
    {
        "keywords": ["google", "গুগল", "seo", "search", "rank", "organic", "traffic"],
        "feature": "Built-in SEO tools",
        "advantage": "Meta title, sitemap, schema auto-set",
        "benefit": "Google-এ দেখা যাবে, organic traffic বাড়বে",
    },
    {
        "keywords": ["stock", "স্টক", "inventory", "ইনভেন্টরি", "out of stock", "শেষ হয়ে যায়"],
        "feature": "Real-time inventory management",
        "advantage": "Sale-এর পর auto update, low-stock alert",
        "benefit": "Out-of-stock embarrassment এড়ানো যাবে",
    },
    {
        "keywords": ["team", "টিম", "staff", "স্টাফ", "employee", "কর্মচারী", "access", "permission"],
        "feature": "Role-based access control",
        "advantage": "Staff আর manager-এর access আলাদা",
        "benefit": "Data safe থাকে, accountability বাড়ে",
    },
    {
        "keywords": ["analytics", "অ্যানালিটিক্স", "report", "রিপোর্ট", "ad", "বিজ্ঞাপন", "pixel", "conversion"],
        "feature": "GA4 + Facebook Pixel integration",
        "advantage": "Conversion tracking, traffic source analysis",
        "benefit": "কোন ad কাজ করছে সেটা জানা যাবে",
    },
    {
        "keywords": ["advance", "আগাম", "partial payment", "partial", "deposit", "fake order"],
        "feature": "Advance Payment Module",
        "advantage": "Order-এর আগে partial amount নেওয়া যায়",
        "benefit": "Fake order কমবে, cash flow ভালো থাকবে",
    },
    {
        "keywords": ["app", "অ্যাপ", "mobile", "মোবাইল", "android", "play store"],
        "feature": "Android App (Web View)",
        "advantage": "Website-কেই app হিসেবে ব্যবহার করা যায়",
        "benefit": "Mobile users সহজে shop করতে পারবে",
    },
]


def get_fab_hint_for_message(user_message: str, memory: dict | None = None) -> str:
    """
    #14 — Detect customer's pain from message, return matching FAB row as a hint.
    Returns empty string if no match found.
    """
    t = normalize_text(user_message or "").lower()
    if not t:
        return ""

    for row in _FAB_ROWS:
        if any(kw.lower() in t for kw in row["keywords"]):
            return (
                f"[FAB HINT — এই reply-এ use করুন]\n"
                f"Customer এর সমস্যা detect হয়েছে। Benefit দিয়ে answer করুন:\n"
                f"- Feature: {row['feature']}\n"
                f"- Advantage: {row['advantage']}\n"
                f"- Benefit (এটাই বলুন): {row['benefit']}"
            )
    return ""


# ── #46 Objection Pre-emption ─────────────────────────────────────────────────

_PREEMPT_TRIGGERS = {
    "price": [
        "দাম", "কত", "price", "cost", "monthly", "মাসে", "বেশি", "সস্তা", "afford",
        "budget", "বাজেট", "টাকা", "expense",
    ],
    "technical": [
        "technical", "টেকনিক্যাল", "coding", "developer", "কোডিং", "কঠিন",
        "জানি না", "পারব", "বুঝব", "শিখতে হবে",
    ],
    "trust": [
        "বিশ্বাস", "trust", "scam", "স্ক্যাম", "real", "রিয়েল", "fake",
        "টাকা নেবে", "proof", "প্রমাণ", "sure", "নিশ্চিত",
    ],
    "facebook": [
        "facebook", "ফেসবুক", "fb page", "পেজ আছে", "page-ই আছে", "already",
        "দরকার নেই", "কী দরকার",
    ],
}

_PREEMPT_MESSAGES = {
    "price": (
        "[PREEMPTIVE OBJECTION HINT]\n"
        "Customer price নিয়ে ভাবছে বলে মনে হচ্ছে। আগে থেকেই address করুন:\n"
        "exact price amount বলবেন না। current offer আছে বলে mobile number ও suitable call time চাইবেন, "
        "যেন representative call করে details explain করতে পারে।"
    ),
    "technical": (
        "[PREEMPTIVE OBJECTION HINT]\n"
        "Customer technical hesitation show করছে। Pre-empt করুন:\n"
        "Technical knowledge লাগে না — admin panel একদম simple, "
        "3 দিনেই comfortable হয়ে যাবেন। Setup-ও আমরা করে দিই।"
    ),
    "trust": (
        "[PREEMPTIVE OBJECTION HINT]\n"
        "Customer trust নিয়ে সন্দেহ করছে। Authority inject করুন:\n"
        "eBitans, ICT Ministry portfolio company, Trade License আছে, BYLC investor-backed। "
        "1,200+ active store বাংলাদেশে।"
    ),
    "facebook": (
        "[PREEMPTIVE OBJECTION HINT]\n"
        "Customer Facebook page-এ comfortable মনে হচ্ছে। Pre-empt করুন:\n"
        "Facebook page আর website দুটো একসাথে চলে — replace না, supplement। "
        "Facebook বন্ধ হলেও নিজের website থাকবে।"
    ),
}


def get_preemptive_objection_hint(user_message: str, stage: str) -> str:
    """
    #46 — Detect likely objection from user message and inject pre-emption hint.
    Only fires in exploring/qualified/price_discussed stages.
    """
    if stage not in ("exploring", "qualified", "price_discussed", "package_recommended", "objection"):
        return ""

    t = normalize_text(user_message or "").lower()
    for objection_type, keywords in _PREEMPT_TRIGGERS.items():
        if any(kw.lower() in t for kw in keywords):
            return _PREEMPT_MESSAGES.get(objection_type, "")
    return ""


# ── #13 Pattern Blacklist — Hard DB-backed enforcement ───────────────────────

def _fetch_blacklisted_excerpts(bot_type: str = "sales", min_count: int = 1) -> list:
    """Pull disliked reply excerpts from feedback DB."""
    try:
        from bot.db import get_connection
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT reply_excerpt, COUNT(*) AS freq
                FROM reply_feedback
                WHERE bot_type = ?
                  AND verdict = 'dislike'
                  AND approval_status IN ('approved_guidance', 'approved_template', 'approved_exact')
                  AND LENGTH(COALESCE(reply_excerpt, '')) > 10
                GROUP BY reply_excerpt
                HAVING COUNT(*) >= ?
                ORDER BY COUNT(*) DESC, reply_excerpt ASC
                LIMIT 20
                """,
                (bot_type, min_count),
            )
            return [row["reply_excerpt"] for row in cursor.fetchall()]
    except Exception:
        return []


def apply_pattern_blacklist_hard(reply_text: str, bot_type: str = "sales") -> tuple:
    """
    #13 — Hard blacklist: remove sentences from LLM reply that match
    disliked patterns recorded in the feedback DB.
    Returns (corrected_reply, was_modified).
    """
    if not reply_text:
        return reply_text, False

    blacklisted = _fetch_blacklisted_excerpts(bot_type)
    if not blacklisted:
        return reply_text, False

    modified = False
    sentences = re.split(r"(?<=[।?!\n])\s*", reply_text)

    for pattern in blacklisted:
        norm_pattern = normalize_text(pattern).lower()
        if not norm_pattern or len(norm_pattern) < 10:
            continue
        # Use first 28 chars as fingerprint (robust to minor trailing differences)
        fingerprint = norm_pattern[:28]
        cleaned = []
        for sent in sentences:
            if fingerprint in normalize_text(sent).lower():
                modified = True  # drop this sentence
            else:
                cleaned.append(sent)
        sentences = cleaned

    corrected = " ".join(s for s in sentences if s.strip()).strip()
    return (corrected if corrected else reply_text), modified


def strip_irrelevant_topic_jump(reply_text: str, user_message: str) -> tuple[str, str]:
    """
    Remove obviously irrelevant topic jumps from replies when the user is
    discussing a narrow topic like courier/delivery but the reply drifts into
    SMS/add-on/notification upsell without being asked.
    Returns (corrected_reply, fix_label).
    """
    user_text = normalize_text(user_message or "").lower()
    reply_text_norm = normalize_text(reply_text or "")
    if not reply_text_norm:
        return reply_text, ""

    delivery_context = any(
        token in user_text
        for token in [
            "courier", "delivery", "কুরিয়ার", "কুরিয়ার", "ডেলিভারি",
            "pathao", "redx", "steadfast", "নিজে দিবো", "নিজে দেব", "local",
        ]
    )
    user_asked_sms = any(
        token in user_text
        for token in ["sms", "notification", "নোটিফিকেশন", "message", "বার্তা"]
    )

    if delivery_context and not user_asked_sms:
        sentences = re.split(r"(?<=[।?!\n])\s*", reply_text)
        cleaned = []
        removed = False
        for sent in sentences:
            lowered = normalize_text(sent).lower()
            if any(
                token in lowered
                for token in [
                    "sms", "notification", "নোটিফিকেশন", "sms pack",
                    "order notification", "delivery charge", "খরচ sms",
                    "customerকে sms", "কাস্টমারকে sms",
                ]
            ):
                removed = True
                continue
            cleaned.append(sent)

        corrected = " ".join(s for s in cleaned if s.strip()).strip()
        if removed and corrected:
            corrected = re.sub(r"\s+\?$", "।", corrected).strip()
            return corrected, "stripped_irrelevant_sms_jump"

    return reply_text, ""


_UNCERTAIN_REPLY_PATTERNS = [
    r"\bmaybe\b",
    r"\bdekhen\b",
    r"\bdekhi\b",
    r"\bhmm+\b",
    r"\bmotamoti\b",
    r"\bnot sure\b",
    r"\bsure na\b",
    r"\bkomo?\s+hote\s+pare\b",
    r"\bestimate\b",
    r"দেখেন",
    r"দেখি",
    r"মোটামুটি",
    r"কমও হতে পারে",
    r"কম হতে পারে",
    r"বেশিও হতে পারে",
    r"হয়তো",
    r"হয়তো",
    r"ভাবছি",
    r"আপাতত",
]

_MAJOR_ACTION_PATTERNS = {
    "demo": [
        r"\bdemo\b", r"ডেমো", r"reference", r"রেফারেন্স", r"live site", r"sample",
        r"theme", r"থিম", r"https?://", r"ebitans\.store", r"ebitans\.com\.bd",
    ],
    "package": [
        r"\bbasic\b", r"\bstandard plus\b", r"\bstandard\b", r"\bpremium\b",
        r"প্যাকেজ", r"package", r"monthly", r"yearly", r"মাসিক", r"বার্ষিক", r"বাৎসরিক",
    ],
    "offer": [
        r"special offer", r"\boffer\b", r"discount", r"bonus", r"%", r"ছাড়(?!াই)", r"অফার",
    ],
    "addon": [
        r"add-?on", r"logo", r"product upload service", r"landing page", r"domain add", r"extra service",
        r"লোগো", r"অ্যাড-অন", r"add on",
    ],
    "payment": [
        r"payment", r"bkash", r"nagad", r"rocket", r"merchant", r"transaction id", r"\btrx\b", r"\btxid\b",
        r"পেমেন্ট", r"বিকাশ", r"নগদ", r"ট্রানজেকশন", r"merchant number",
    ],
    "handoff": [
        r"representative", r"sales team", r"consultant", r"human team", r"call arrange",
        r"(?:sales|human|team|representative|consultant).{0,20}connect",
        r"connect.{0,20}(?:sales|human|team|representative|consultant)",
        r"manual\s*(?:handoff|reply|support|agent|team)", r"কল", r"call",
        r"team\s*(?:connect|call|contact|talk|কথা|কল)", r"প্রতিনিধি", r"কনসালটেন্ট",
    ],
}

_CLEAR_COMMITMENT_PATTERNS = [
    r"\b(?:nibo|nebo|nib|niye\s*nibo)\b",
    r"(?:নেব|নিব|নিতে চাই|নিতে চাচ্ছি)",
    r"(?:start|shuru|শুরু).*(?:korbo|korte chai|করব|করবো|করতে চাই)",
    r"(?:payment|পেমেন্ট).*(?:korbo|korte chai|dibo|দিব|দেব|করব|করবো|করতে চাই|দিতে চাই)",
    r"(?:bkash|nagad|rocket|বিকাশ|নগদ|রকেট).*(?:number|নাম্বার|den|din|দেন|দিন)",
    r"(?:final|confirm|ফাইনাল|কনফার্ম).*(?:korun|kori|করুন|করি|hobe|হবে)",
    r"(?:ei|এই).*(?:package|প্যাকেজ|plan|প্ল্যান).*(?:nibo|nebo|নেব|নিব|confirm|কনফার্ম)",
    r"(?:ready|রেডি).*(?:payment|পেমেন্ট|start|শুরু)",
]

_PAYMENT_INSTRUCTION_PATTERNS = [
    r"(?:bkash|nagad|rocket|বিকাশ|নগদ|রকেট).{0,35}(?:number|নাম্বার|merchant|মার্চেন্ট|send|পাঠ|করুন|করবেন)",
    r"(?:merchant|মার্চেন্ট).{0,25}(?:number|নাম্বার)",
    r"(?:transaction\s*id|trx|txid|tranx|ট্রানজেকশন).{0,35}(?:send|পাঠ|দিন|দেন|den|din)",
    r"(?:payment|পেমেন্ট).{0,35}(?:করুন|করবেন|করে দিন|complete|send|পাঠান|পাঠিয়ে)",
    r"(?:টাকা|taka).{0,30}(?:পাঠান|send|করুন|করবেন)",
    r"(?:payment\s*step|payment\s*instruction|payment\s*process).{0,30}(?:পাঠাই|দিই|দিচ্ছি|send|share)",
]

_EXPLAIN_USER_PATTERNS = [
    r"বিস্তারিত",
    r"\bdetails?\b",
    r"\bexplain\b",
    r"(?:কিভাবে|কীভাবে|kibhabe|kivabe).*(?:কাজ|kaj|work|চলবে|cholbe)",
    r"(?:website|ওয়েবসাইট|ওয়েবসাইট).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|কেমন|kemon)",
    r"(?:order|অর্ডার).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|asbe|আসবে|manage)",
    r"(?:admin panel|এডমিন|অ্যাডমিন|management|ম্যানেজ).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|manage|করব|করবো)",
    r"(?:payment method|পেমেন্ট মেথড|payment system).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|চলবে|কাজ)",
    r"(?:সব|sob).*(?:বলুন|bolen|bolun|বলেন|details|explain)",
    r"\bcan\s+i\s+(?:get|have)\s+(?:some\s+)?more\s+(?:info|information)(?:\s+on\s+this)?\b",
    r"\b(?:tell|share)\s+me\s+more(?:\s+about\s+this)?\b",
    r"\bmore\s+(?:info|information|details)\b",
]

_PRICE_USER_PATTERNS = [
    r"\bprice\b",
    r"\bcost\b",
    r"খরচ",
    r"দাম",
    r"কত টাকা",
    r"kmn khoroc",
    r"kemon khoroc",
    r"price range",
    r"monthly",
    r"yearly",
    r"মাসিক",
    r"বার্ষিক",
    r"বাৎসরিক",
]

_DISCOVERY_ONLY_PATTERNS = [
    r"আপনি কি already",
    r"already online",
    r"কোন ধরনের",
    r"কি ধরনের",
    r"কী ধরনের",
    r"business করছেন",
    r"product থাকবে",
    r"প্রোডাক্ট থাকবে",
    r"category",
    r"ক্যাটাগরি",
    r"বলুন, কী জানতে",
]


def _detect_uncertain_user_reply(user_message: str) -> bool:
    text = normalize_text(user_message or "").lower()
    if not text:
        return False
    for pattern in _UNCERTAIN_REPLY_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return True
    return False


def _detect_clear_commitment_signal(user_message: str) -> bool:
    text = normalize_text(user_message or "").lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _CLEAR_COMMITMENT_PATTERNS)


def _sentence_has_payment_instruction(sentence: str) -> bool:
    text = normalize_text(sentence or "").lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _PAYMENT_INSTRUCTION_PATTERNS)


def strip_payment_instruction_without_commitment(
    reply_text: str,
    user_message: str = "",
    memory: dict | None = None,
) -> tuple[str, str]:
    """
    Remove payment collection instructions unless the current customer message
    clearly commits to buy/pay.
    """
    if not reply_text or _detect_clear_commitment_signal(user_message):
        return reply_text, ""

    sentences = [s for s in re.split(r"(?<=[।?!\n])\s*", reply_text) if s and s.strip()]
    if not sentences:
        return reply_text, ""

    cleaned: list[str] = []
    removed = False
    for sentence in sentences:
        if _sentence_has_payment_instruction(sentence):
            removed = True
            continue
        cleaned.append(sentence)

    if not removed:
        return reply_text, ""

    corrected = " ".join(part.strip() for part in cleaned if part and part.strip()).strip()
    corrected = re.sub(r"\s{2,}", " ", corrected).strip()
    if not corrected:
        corrected = "জি 🙂 আগে package আর requirementটা clear করি, তারপর payment step দেওয়া যাবে। আপনি কোন packageটা নিতে চাচ্ছেন?"
    return corrected, "stripped_payment_without_commitment"


def _detect_demo_user_request(user_message: str) -> bool:
    text = normalize_text(user_message or "").lower()
    if not text:
        return False
    return any(
        token in text
        for token in [
            "demo", "ডেমো", "reference", "রেফারেন্স", "sample", "preview",
            "live site", "live demo", "website sample", "theme", "থিম",
            "website dekhan", "site dekhan", "দেখান",
        ]
    )


def _detect_explain_user_request(user_message: str) -> bool:
    text = normalize_text(user_message or "").lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _EXPLAIN_USER_PATTERNS)


def _detect_price_user_request(user_message: str) -> bool:
    text = normalize_text(user_message or "").lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _PRICE_USER_PATTERNS)


def _reply_is_discovery_only(reply_text: str) -> bool:
    text = normalize_text(reply_text or "").lower()
    if not text:
        return False
    has_price = any(re.search(pattern, text, re.IGNORECASE) for pattern in _MAJOR_ACTION_PATTERNS["package"])
    has_demo = any(re.search(pattern, text, re.IGNORECASE) for pattern in _MAJOR_ACTION_PATTERNS["demo"])
    has_payment = any(re.search(pattern, text, re.IGNORECASE) for pattern in _MAJOR_ACTION_PATTERNS["payment"])
    if has_price or has_demo or has_payment:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _DISCOVERY_ONLY_PATTERNS)


def _build_mode_drift_fallback(user_intent: str, user_message: str, memory: dict | None = None) -> str:
    memory = memory or {}
    package_key = normalize_text(memory.get("suggested_package") or "").lower()
    if user_intent == "demo":
        return "অবশ্যই 🙂 demo/reference দেখা যাবে। আপনার business category বললে আমি সবচেয়ে relevant 1-2টা demo পাঠাচ্ছি।"
    if user_intent == "explain":
        return build_ebitans_overview_reply(
            business_type=memory.get("business_type") or "",
        )
    if user_intent == "price":
        if package_key:
            return "জি 🙂 এই package নিয়ে current offer details call-এ clear করে বলা ভালো হবে। আপনার mobile number আর suitable time share করবেন?"
        return "জি 🙂 বর্তমানে আমাদের কিছু offer চলছে। বিস্তারিত জানতে আপনার mobile number ও কথা বলার suitable time share করলে representative call করে বুঝিয়ে বলবেন।"
    if user_intent == "converted_support":
        return "জি 🙂 আপনি যেটা নিয়ে help চান সেটা এক লাইনে বলুন, আমি support tone-এ guide করছি।"
    return "জি 🙂 বুঝতে পারছি। এই জায়গাটা আগে clear করি।"


def enforce_mode_drift_guard(reply_text: str, user_message: str = "", memory: dict | None = None) -> tuple[str, str]:
    """
    Keep the reply aligned to the customer's current intent.
    Example: demo request should not drift into package/payment.
    """
    if not reply_text:
        return reply_text, ""

    memory = memory or {}
    user_intent = ""
    if normalize_text(memory.get("sales_stage") or "").lower() == "converted":
        user_intent = "converted_support"
    elif _detect_demo_user_request(user_message):
        user_intent = "demo"
    elif _detect_explain_user_request(user_message):
        user_intent = "explain"
    elif _detect_price_user_request(user_message):
        user_intent = "price"

    if not user_intent:
        return reply_text, ""

    sentences = [s for s in re.split(r"(?<=[।?!\n])\s*", reply_text) if s and s.strip()]
    if not sentences:
        return reply_text, ""

    cleaned: list[str] = []
    removed = False

    for sentence in sentences:
        actions = _sentence_major_actions(sentence)
        if user_intent == "demo" and actions & {"package", "offer", "addon", "payment", "handoff"}:
            removed = True
            continue
        if user_intent == "explain" and (
            actions & {"package", "offer", "addon", "handoff"}
            or _sentence_has_payment_instruction(sentence)
        ):
            removed = True
            continue
        if user_intent == "converted_support" and (
            actions & {"package", "offer"}
            or _sentence_has_payment_instruction(sentence)
        ):
            removed = True
            continue
        cleaned.append(sentence)

    corrected = " ".join(part.strip() for part in cleaned if part and part.strip()).strip()
    corrected = re.sub(r"\s{2,}", " ", corrected).strip()

    if user_intent == "price" and _reply_is_discovery_only(reply_text):
        return _build_mode_drift_fallback("price", user_message, memory), "mode_drift_price_replaced"

    if removed:
        if not corrected or len(normalize_text(corrected)) < 18:
            corrected = _build_mode_drift_fallback(user_intent, user_message, memory)
        return corrected, f"mode_drift_{user_intent}_trimmed"

    return reply_text, ""


def _sentence_major_actions(sentence: str) -> set[str]:
    normalized = normalize_text(sentence or "")
    lowered = normalized.lower()
    tags: set[str] = set()
    if not lowered:
        return tags
    for action, patterns in _MAJOR_ACTION_PATTERNS.items():
        if any(re.search(pattern, lowered, re.IGNORECASE) for pattern in patterns):
            tags.add(action)
    return tags


def _infer_primary_sales_action(user_message: str, reply_text: str, uncertain: bool) -> str:
    user_text = normalize_text(user_message or "").lower()
    reply_actions: set[str] = set()
    for sentence in re.split(r"(?<=[।?!\n])\s*", reply_text or ""):
        reply_actions.update(_sentence_major_actions(sentence))

    if uncertain and "package" in reply_actions:
        return "package"
    if _detect_demo_user_request(user_message) and "demo" in reply_actions:
        return "demo"
    if any(token in user_text for token in ["payment", "পেমেন্ট", "bkash", "নগদ", "nagad", "transaction", "trx"]):
        if "payment" in reply_actions:
            return "payment"
    if any(token in user_text for token in ["call", "কল", "representative", "human", "consultant", "team"]):
        if "handoff" in reply_actions:
            return "handoff"
    if any(token in user_text for token in ["price", "cost", "দাম", "কত টাকা", "package", "প্যাকেজ", "yearly", "monthly", "বার্ষিক"]):
        if "package" in reply_actions:
            return "package"
    for action in ("demo", "package", "payment", "handoff", "offer", "addon"):
        if action in reply_actions:
            return action
    return ""


def _count_major_action_types(reply_text: str) -> set[str]:
    actions: set[str] = set()
    for sentence in re.split(r"(?<=[।?!\n])\s*", reply_text or ""):
        actions.update(_sentence_major_actions(sentence))
    return actions


def _build_stack_limiter_fallback(primary_action: str, memory: dict | None = None) -> str:
    memory = memory or {}
    package_key = normalize_text(memory.get("suggested_package") or "").lower()
    details = {
        "basic": "Basic",
        "standard": "Standard",
        "standard plus": "Standard Plus",
        "premium": "Premium",
    }.get(package_key)

    if primary_action == "demo":
        return "অবশ্যই 🙂 আগে demo/reference দেখে নেওয়াই ভালো। আপনার business category বললে relevant demo পাঠাচ্ছি।"
    if primary_action == "package":
        if details:
            return f"*{details}* package আপনার জন্য fit হতে পারে। current offer details জানতে আপনার mobile number ও suitable time share করলে representative call করে বুঝিয়ে বলবেন।"
        return "Package ঠিক করতে product count দরকার। আনুমানিক কয়টা product/SKU থাকবে?"
    if primary_action == "offer":
        return "Yearly plan নিলে offer sideটা দেখা যায়। আপনি কোন package yearly নিতে ভাবছেন?"
    if primary_action == "addon":
        return "এই add-on/serviceটা আলাদাভাবে করা যায়। আপনি কোন add-onটা নিতে চাচ্ছেন?"
    if primary_action == "payment":
        return "Payment step দেওয়ার আগে package confirm করা দরকার। আপনি কোন packageটা নিতে চান?"
    if primary_action == "handoff":
        return "আপনি চাইলে human team-এর সাথে কথা বলা যাবে। কোন বিষয়টা নিয়ে কথা বলতে চান?"
    return "জি 🙂 একবারে একটাই বিষয় clear করি। আপনি কোন sideটা আগে জানতে চান?"


def limit_stacked_sales_actions(reply_text: str, user_message: str = "", memory: dict | None = None) -> tuple[str, str]:
    """
    Prevent one reply from stacking too many major sales actions.
    Also slows the bot down when the customer sounds uncertain.
    """
    if not reply_text:
        return reply_text, ""

    memory = memory or {}
    uncertain = _detect_uncertain_user_reply(user_message)
    primary_action = _infer_primary_sales_action(user_message, reply_text, uncertain)
    all_actions = _count_major_action_types(reply_text)
    stacked = len(all_actions) > 1
    if not primary_action and all_actions:
        for candidate in ("demo", "package", "offer", "addon", "payment", "handoff"):
            if candidate in all_actions:
                primary_action = candidate
                break
    if not primary_action and not uncertain and not stacked:
        return reply_text, ""
    if not stacked and not uncertain:
        return reply_text, ""

    sentences = [s for s in re.split(r"(?<=[।?!\n])\s*", reply_text) if s and s.strip()]
    if not sentences:
        return reply_text, ""

    cleaned: list[str] = []
    removed_any = False
    primary_kept = False
    neutral_after_primary = 0

    for sentence in sentences:
        actions = _sentence_major_actions(sentence)
        if not actions:
            if primary_kept:
                neutral_after_primary += 1
                if neutral_after_primary > 1:
                    removed_any = True
                    continue
            cleaned.append(sentence)
            continue

        if uncertain and any(tag in actions for tag in {"offer", "addon", "payment", "handoff"}):
            removed_any = True
            continue

        if primary_action:
            extra_actions = actions - {primary_action}
            if extra_actions:
                removed_any = True
                continue
            if primary_action in actions and not primary_kept:
                cleaned.append(sentence)
                primary_kept = True
                continue
            removed_any = True
            continue

        cleaned.append(sentence)

    corrected = " ".join(part.strip() for part in cleaned if part and part.strip()).strip()
    corrected = re.sub(r"\s{2,}", " ", corrected).strip()

    if removed_any:
        if not corrected or not primary_kept:
            corrected = _build_stack_limiter_fallback(primary_action, memory)
        if uncertain:
            return corrected, "slowed_uncertain_reply"
        return corrected, "trimmed_stacked_sales_actions"
    return reply_text, ""


# ── Main enforcer — call this on every LLM reply ─────────────────────────────

def apply_reply_guardrails(
    reply_text: str,
    user_message: str = "",
    history: list | None = None,
    memory: dict | None = None,
) -> tuple[str, list[str]]:
    """
    #38 + #52 — Apply all hard enforcement rules to an LLM reply.
    Returns (corrected_reply, list_of_applied_fixes).
    """
    if not reply_text:
        return reply_text, []

    memory = memory or {}
    fixes = []
    is_first_contact_intro = (
        "sales executive" in normalize_text(reply_text).lower()
        and not any(
            normalize_text((item or {}).get("role") or "").lower() in {"assistant", "agent"}
            for item in (history or [])
            if isinstance(item, dict)
        )
    )

    # Direct factual questions must not be replaced by a nearby sales intent
    # such as generic package pricing.
    if is_first_contact_intro:
        pass
    elif looks_like_package_hosting_inclusion_question(user_message):
        direct_answer = build_package_hosting_inclusion_answer()
        if normalize_text(reply_text) != direct_answer:
            fixes.append("aligned_package_hosting_inclusion_answer")
            reply_text = direct_answer
    else:
        primary_topic = detect_primary_question_topic(user_message)
        if primary_topic and not reply_addresses_question_topic(reply_text, primary_topic):
            fixes.append(f"blocked_misaligned_{primary_topic}_answer")
            reply_text = build_topic_mismatch_fallback(primary_topic)

    # 1. Strip greeting if mid-conversation
    cleaned = strip_greeting_if_mid_conversation(reply_text, history)
    if cleaned != reply_text:
        fixes.append("stripped_mid_conversation_greeting")
        reply_text = cleaned

    # 1b. Strip repeated service intro for returning leads / existing customers
    cleaned = strip_reintroduced_service_intro(reply_text, history, memory)
    if cleaned != reply_text:
        fixes.append("stripped_reintroduced_service_intro")
        reply_text = cleaned

    # 2. Enforce single question rule
    fixed = strip_extra_questions(reply_text)
    if fixed != reply_text:
        fixes.append("stripped_extra_questions")
        reply_text = fixed

    # 3. Enforce message mirroring length
    mirrored = enforce_reply_length_for_short_message(reply_text, user_message)
    if mirrored != reply_text:
        fixes.append("enforced_mirror_length")
        reply_text = mirrored

    # 4. Prevent customization overpromise
    normalized = normalize_customization_overpromise(reply_text)
    if normalized != reply_text:
        fixes.append("normalized_customize_claim")
        reply_text = normalized

    # 4b. Ban filler phrases; replace with human fallback if needed
    no_filler, filler_modified = strip_banned_filler_phrases(reply_text, user_message, memory)
    if filler_modified and no_filler:
        fixes.append("stripped_banned_filler_phrase")
        reply_text = no_filler

    no_dead_end, dead_end_modified = replace_dead_end_filler_reply(reply_text, user_message, memory)
    if dead_end_modified and no_dead_end:
        fixes.append("replaced_dead_end_filler")
        reply_text = no_dead_end

    # 4c. Strip fake operational promises
    no_fake, fake_modified = strip_fake_ops_promises(reply_text)
    if fake_modified and no_fake:
        fixes.append("stripped_fake_ops_promise")
        reply_text = no_fake
    # 5. Hard pattern blacklist from feedback DB
    bl_text, bl_modified = apply_pattern_blacklist_hard(reply_text)
    if bl_modified and bl_text:
        fixes.append("pattern_blacklist_applied")
        reply_text = bl_text

    # 6. Strip irrelevant topic jumps
    topical_text, topical_fix = strip_irrelevant_topic_jump(reply_text, user_message)
    if topical_fix and topical_text:
        fixes.append(topical_fix)
        reply_text = topical_text

    # 6b. Keep reply action aligned with the current customer intent
    drift_text, drift_fix = enforce_mode_drift_guard(reply_text, user_message, memory)
    if drift_fix and drift_text:
        fixes.append(drift_fix)
        reply_text = drift_text

    # 6c. Payment instructions only after a clear current-message commitment
    no_payment_text, payment_fix = strip_payment_instruction_without_commitment(reply_text, user_message, memory)
    if payment_fix and no_payment_text:
        fixes.append(payment_fix)
        reply_text = no_payment_text

    # 6d. Slow down uncertain replies and prevent stacked major sales actions
    limited_text, limited_fix = limit_stacked_sales_actions(reply_text, user_message, memory)
    if limited_fix and limited_text:
        fixes.append(limited_fix)
        reply_text = limited_text

    # 7. Log (not auto-fix) repeated memory facts
    violations = detect_repeated_known_facts(reply_text, memory)
    if violations:
        fixes.extend([f"warn:{v}" for v in violations])

    return reply_text, fixes
