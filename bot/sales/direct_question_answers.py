from bot.utils import normalize_text


_QUESTION_TOPIC_TERMS = {
    "hosting": ("hosting", "host", "server", "হোস্টিং", "সার্ভার"),
    "domain": ("domain", "ডোমেইন", ".com", ".shop", ".store"),
    "technology": (
        "technology", "tech stack", "framework", "laravel", "react", "next.js",
        "nextjs", "টেকনোলজি", "ফ্রেমওয়ার্ক", "ফ্রেমওয়ার্ক",
    ),
    "customization": ("custom", "customize", "design change", "কাস্টম", "কাস্টমাইজ", "ডিজাইন পরিবর্তন"),
    "coding": ("coding", "code lagbe", "কোডিং", "কোড লাগবে"),
    "admin_access": ("admin panel", "full access", "control panel", "অ্যাডমিন", "এডমিন", "ফুল অ্যাক্সেস"),
    "delivery": (
        "delivery time", "website ready", "site ready", "website banate", "site banate",
        "time lagbe", "সময় লাগবে", "সময় লাগবে", "ready hobe", "রেডি হবে",
    ),
    "courier": ("courier", "delivery partner", "redx", "pathao", "steadfast", "ecourier", "কুরিয়ার", "কুরিয়ার"),
    "payment": ("payment", "bkash", "nagad", "gateway", "পেমেন্ট", "বিকাশ", "নগদ", "গেটওয়ে", "গেটওয়ে"),
    "demo": ("demo", "reference", "sample", "preview", "theme", "ডেমো", "রেফারেন্স", "স্যাম্পল", "থিম"),
    "pricing": ("price", "pricing", "cost", "budget", "দাম", "খরচ", "বাজেট", "কত টাকা"),
    "subscription": ("monthly", "yearly", "renew", "subscription", "মাসিক", "বার্ষিক", "রিনিউ", "সাবস্ক্রিপশন"),
    "features": ("feature", "সুবিধা", "ফিচার", "কি কি পাব", "কী কী পাব"),
    "service": ("service", "what do you do", "কি সার্ভিস", "কী সার্ভিস", "সেবা"),
}

_TOPIC_PRIORITY = (
    "hosting",
    "domain",
    "technology",
    "customization",
    "coding",
    "admin_access",
    "delivery",
    "courier",
    "payment",
    "demo",
    "subscription",
    "pricing",
    "features",
    "service",
)

_TOPIC_ANSWER_TERMS = {
    "hosting": ("hosting", "host", "server", "হোস্টিং", "সার্ভার"),
    "domain": ("domain", "ডোমেইন", "subdomain"),
    "technology": ("laravel", "react", "next", "technology", "framework", "টেকনোলজি"),
    "customization": (
        "custom", "customize", "90%", "95%", "design change", "কাস্টম", "ডিজাইন পরিবর্তন",
    ),
    "coding": ("coding", "code", "admin panel", "কোডিং", "কোড", "অ্যাডমিন"),
    "admin_access": ("admin", "access", "control", "অ্যাডমিন", "এক্সেস", "অ্যাক্সেস"),
    "delivery": ("day", "days", "দিন", "সময়", "সময়", "delivery", "ready"),
    "courier": ("courier", "redx", "pathao", "steadfast", "ecourier", "কুরিয়ার", "কুরিয়ার", "pickup"),
    "payment": (
        "payment", "bkash", "nagad", "gateway", "sslcommerz", "পেমেন্ট", "বিকাশ", "নগদ", "গেটওয়ে", "গেটওয়ে",
    ),
    "demo": (
        "demo", "reference", "sample", "theme", "link", "http://", "https://", "www.",
        "ডেমো", "রেফারেন্স", "থিম", "লিংক",
    ),
    "pricing": (
        "price", "cost", "package", "plan", "basic", "monthly", "yearly",
        "849", "1490", "2500", "3990", "টাকা", "দাম", "খরচ", "প্যাকেজ", "মাসিক", "বার্ষিক",
    ),
    "subscription": ("monthly", "yearly", "renew", "month", "year", "মাসিক", "বার্ষিক", "রিনিউ", "মাস", "বছর"),
    "features": ("feature", "সুবিধা", "ফিচার", "পাবেন", "থাকবে"),
    "service": ("service", "website", "ecommerce", "সার্ভিস", "ওয়েবসাইট", "ওয়েবসাইট"),
}

_TOPIC_LABELS = {
    "hosting": "hosting",
    "domain": "domain",
    "technology": "technology/tech stack",
    "customization": "customization",
    "coding": "coding লাগবে কি না",
    "admin_access": "admin access",
    "delivery": "website delivery time",
    "courier": "courier integration",
    "payment": "payment",
    "demo": "demo/reference",
    "pricing": "price",
    "subscription": "monthly/yearly subscription",
    "features": "features",
    "service": "service",
}


def detect_primary_question_topic(user_message: str) -> str:
    text = normalize_text(user_message).lower()
    if not text:
        return ""

    for topic in _TOPIC_PRIORITY:
        if any(term in text for term in _QUESTION_TOPIC_TERMS[topic]):
            return topic
    return ""


def reply_addresses_question_topic(reply_text: str, topic: str) -> bool:
    text = normalize_text(reply_text).lower()
    if not text or topic not in _TOPIC_ANSWER_TERMS:
        return False
    return any(term in text for term in _TOPIC_ANSWER_TERMS[topic])


def build_question_answer_contract(user_message: str) -> str:
    topic = detect_primary_question_topic(user_message)
    if not topic:
        return ""

    label = _TOPIC_LABELS[topic]
    return (
        "CURRENT QUESTION ANSWER CONTRACT (internal - never show this block):\n"
        f"- Primary topic: {label}\n"
        f"- Exact current customer message: {normalize_text(user_message)}\n"
        "- First sentence must directly answer this exact question.\n"
        "- Do not substitute a nearby intent such as package price, demo, offer, payment, or discovery.\n"
        "- Only after the direct answer may you add one short, directly related clarification question.\n"
        "- If the question is genuinely ambiguous, ask one precise clarification question instead of guessing."
    )


def build_topic_mismatch_fallback(topic: str) -> str:
    label = _TOPIC_LABELS.get(topic, "এই বিষয়")
    return (
        f"আপনি *{label}* নিয়ে জানতে চাচ্ছেন—ভুল কিছু ধরে answer দিতে চাই না। "
        "এই বিষয়টার ঠিক কোন অংশটি জানতে চাচ্ছেন, একটু specific করে বলবেন?"
    )


_HOSTING_TERMS = ("hosting", "host", "হোস্টিং")
_PACKAGE_TERMS = ("package", "plan", "subscription", "প্যাকেজ", "প্ল্যান", "সাবস্ক্রিপশন")
_INCLUSION_TERMS = (
    "include",
    "included",
    "within",
    "thakbe",
    "thake",
    "ache",
    "pabo",
    "alada",
    "extra",
    "cost",
    "charge",
    "সব",
    "থাকবে",
    "থাকে",
    "আছে",
    "পাব",
    "মধ্যে",
    "ভেতরে",
    "আলাদা",
    "খরচ",
    "চার্জ",
)


def looks_like_package_hosting_inclusion_question(user_message: str) -> bool:
    """Detect package-hosting inclusion questions regardless of word order."""
    text = normalize_text(user_message).lower()
    if not text:
        return False

    has_hosting = any(term in text for term in _HOSTING_TERMS)
    has_package = any(term in text for term in _PACKAGE_TERMS)
    asks_inclusion = any(term in text for term in _INCLUSION_TERMS)
    return has_hosting and has_package and asks_inclusion


def build_package_hosting_inclusion_answer(address: str = "") -> str:
    address_text = f" {normalize_text(address)}" if normalize_text(address) else ""
    return (
        f"জি{address_text} 🙂 *সব subscription package-এর মধ্যেই cloud hosting included* থাকে। "
        "তাই website চালানোর জন্য আলাদা hosting cost বা hosting charge দিতে হবে না।"
    )
