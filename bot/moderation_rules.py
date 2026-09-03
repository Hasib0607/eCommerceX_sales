import re
from bot.utils import normalize_text


ABUSE_KEYWORDS = [
    "fuck", "fucking", "bastard", "shit", "stupid", "idiot", "madarchod",
    "chod", "choda", "chudir", "baler", "bal", "harami", "haramjada", "kuttar baccha",
    "magi", "fuck you", "gali", "sala", "shala",
    "গালি", "চোদ", "চুদি", "বাল", "শালা", "হারামি", "কুত্তার বাচ্চা",
    "মাগী", "ফাক ইউ",
]

SERVICE_KEYWORDS = [
    "ebitans", "website", "site", "store", "ecommerce", "package", "plan", "price",
    "demo", "payment", "hosting", "domain", "design", "custom", "admin panel",
    "courier", "gateway", "pixel", "seo", "facebook", "product", "order",
    "ওয়েবসাইট", "ওয়েবসাইট", "প্যাকেজ", "দাম", "ডেমো", "পেমেন্ট", "হোস্টিং",
    "ডোমেইন", "ডিজাইন", "অ্যাডমিন প্যানেল", "কুরিয়ার", "পণ্য", "অর্ডার",
    "সাপোর্ট", "সার্ভিস", "ট্রায়াল", "ট্রায়াল", "অফিস", "কল",
    "discount", "offer", "budget", "negotiable", "low budget", "high budget",
    "monthly", "yearly", "basic", "standard", "premium", "standard plus",
    "discount দেন", "কম হবে", "কমান", "কমে হবে", "অফার", "ডিসকাউন্ট", "বাজেট",
    "মাসিক", "বার্ষিক", "বেসিক", "স্ট্যান্ডার্ড", "প্রিমিয়াম", "প্রিমিয়াম",
    "trial", "free trial", "sku", "staff", "email", "business email", "product count",
]

IRRELEVANT_SMALL_TALK = [
    "hello", "hi", "hey", "ok", "hmm", "test", "lol", "haha", "what's up",
    "kemon aso", "ki khobor", "good morning", "good night",
    "হ্যালো", "হাই", "আছেন", "কি খবর", "কেমন আছেন", "টেস্ট", "হাহা",
]

GREETING_KEYWORDS = [
    "assalamualaikum", "assalamu alaikum", "assalamuyalakum", "assalamuwalikum",
    "as salamu alaikum", "সালাম", "আসসালামুয়ালাইকুম", "আস্সালামুয়ালাইকুম",
    "আসসালামু আলাইকুম", "আসালামু আলাইকুম", "walaikum", "ওয়ালাইকুম",
    "slm", "slam", "salam", "hello", "hi", "hey", "হ্যালো", "হাই", "নমস্কার", "নমষ্কার",
]

POLITE_SHORT_PHRASES = [
    "vai kemon asen", "ভাই কেমন আছেন", "ভাইজান কেমন আছেন",
    "apu kemon asen", "আপু কেমন আছেন",
    "achhen", "আছেন", "asen", "আসেন", "ji", "জি",
    "hello vai", "hello ভাই", "hi vai", "hi ভাই", "hello apu", "hi apu",
]


NEGOTIATION_KEYWORDS = [
    "কম", "কমান", "কমে", "কম হবে", "কমান", "discount", "ডিসকাউন্ট", "offer",
    "অফার", "budget", "বাজেট", "beshi", "দাম বেশি", "price beshi", "last price",
    "final price", "best price", "special price", "কম দামে", "কমে দিলে",
]

BUSINESS_INTENT_PATTERNS = [
    r"(?:ami|আমি|amar|amra)\s+.+\s+(?:business|bebsha|ব্যবসা)\s+(?:kori|করি|korchi|করছি)",
    r"(?:ami|আমি|amar)\s+.+\s+(?:sell|bechi|বেচি)",
    r"(?:product|products|পণ্য|sku)\s+(?:ache|আছে|thakbe|থাকবে)",
    r"(?:package|plan|প্যাকেজ).+(?:lagbe|নিব|নিতে|fit|ভালো|bhalo)",
    r"(?:payment|পেমেন্ট|demo|ডেমো|price|দাম|budget|বাজেট)",
]

BUSINESS_CONTEXT_HINTS = [
    "ami", "আমি", "amar", "আমার", "sell", "business", "ব্যবসা", "product",
    "পণ্য", "sku", "package", "প্যাকেজ", "price", "দাম", "demo", "ডেমো",
    "payment", "পেমেন্ট", "website", "ওয়েবসাইট", "facebook", "ফেসবুক",
]


def _compile_keyword_regex(keyword: str):
    escaped = re.escape(keyword.lower())
    if re.fullmatch(r"[a-z0-9 _-]+", keyword.lower()):
        return re.compile(rf"(?<![a-z]){escaped}(?![a-z])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


ABUSE_PATTERNS = [_compile_keyword_regex(keyword) for keyword in ABUSE_KEYWORDS]
GREETING_PATTERNS = [_compile_keyword_regex(keyword) for keyword in GREETING_KEYWORDS]
POLITE_SHORT_PATTERNS = [_compile_keyword_regex(keyword) for keyword in POLITE_SHORT_PHRASES]


def is_greeting_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(pattern.search(text) for pattern in GREETING_PATTERNS)


def is_polite_short_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if any(pattern.search(text) for pattern in POLITE_SHORT_PATTERNS):
        return True
    return False


def contains_abuse(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if is_greeting_message(text):
        return False
    return any(pattern.search(text) for pattern in ABUSE_PATTERNS)


def is_service_related_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if any(keyword in text for keyword in NEGOTIATION_KEYWORDS):
        return True
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in BUSINESS_INTENT_PATTERNS):
        return True
    return any(keyword in text for keyword in SERVICE_KEYWORDS)


def is_irrelevant_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return True

    if is_greeting_message(text):
        return False

    if contains_abuse(text):
        return False

    if is_service_related_message(text):
        return False

    if is_polite_short_message(text):
        return False

    if any(keyword in text for keyword in IRRELEVANT_SMALL_TALK):
        return True

    if (
        len(text) >= 8
        and re.search(r"[A-Za-z\u0980-\u09FF]{3,}", text)
        and any(hint in text for hint in BUSINESS_CONTEXT_HINTS)
    ):
        return False

    # Be flexible with short but polite/respectful phrases so they don't get dropped too aggressively.
    # If it does not match any service keyword, treat it as irrelevant for streak tracking.
    return True




def contains_link(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return bool(re.search(r"(https?://|www\.)", text))


def is_unclear_text_message(user_message: str) -> bool:
    text = normalize_text(user_message)
    lowered = text.lower()
    if not text:
        return True

    if is_service_related_message(text):
        return False

    if contains_link(text):
        return False

    if len(text) <= 1:
        return True

    # If the text already contains a meaningful Bangla/English word sequence,
    # do not treat it as unclear.
    if re.search(r"[A-Za-z\u0980-\u09FF]{3,}", text):
        return False

    symbol_count = sum(1 for ch in text if not ch.isalnum() and not ch.isspace())
    if len(text) > 0 and symbol_count / max(len(text), 1) >= 0.45:
        return True

    exact_gibberish_values = {
        "???", "??", "...", "....", "asdf", "qwerty",
        "k", "ki", "hm", "hmm", "🙂🙂🙂", "!!",
    }
    if lowered in exact_gibberish_values:
        return True

    return False
