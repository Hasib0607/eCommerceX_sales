import re

from bot.utils import normalize_text


_EBITANS_OVERVIEW_PATTERNS = [
    r"(?:what|wht)\s+is\s+e?bitans",
    r"e?bitans\s+(?:ki|kita|kire|what)",
    r"e?bitans.*(?:service|সার্ভিস|কি|কী)",
    r"e?bitans.*(?:সম্পর্কে|বিস্তারিত|details?|জানতে\s+চাই|জানতে\s+চাচ্ছি)",
    r"(?:আপনারা|আপনাদের|apnara|apnader).*?(?:ki|কী|কি).*?(?:service|সার্ভিস)",
    r"(?:আপনারা|আপনাদের|apnara|apnader)\s+(?:service|সার্ভিস)\s+(?:ki|কী|কি)",
    r"(?:কি|কী)\s+(?:service|সার্ভিস)\s+(?:den|দেন|দিয়ে\s+থাকেন)",
    r"e?bitans\s+মানে\s+(?:কি|কী)",
]

_PAYMENT_TOPIC_DENIAL_PATTERNS = [
    r"(?:ami|আমি)\s+(?:ki|কি|কী).*?(?:payment|পেমেন্ট).*?(?:kotha|কথা).*?(?:bolsi|বলেছি|বলছি|বললাম)",
    r"(?:payment|পেমেন্ট).*?(?:kotha|কথা).*?(?:boli\s*nai|bolini|বলি\s*নি|বলিনি|বলেনি|বলেননি)",
    r"(?:payment|পেমেন্ট).*?(?:kothao|কোথাও).*?(?:bolsi|বলেছি|বলিনি|বলেনি|বলেননি)",
]

_GENERIC_SERVICE_INFO_PATTERNS = [
    r"\bcan\s+i\s+(?:get|have)\s+(?:some\s+)?more\s+(?:info|information)(?:\s+on\s+this)?\b",
    r"\b(?:can|could)\s+you\s+(?:give|share|send)\s+(?:me\s+)?(?:more\s+)?(?:info|information|details)\b",
    r"\b(?:tell|share)\s+me\s+more(?:\s+about\s+this)?\b",
    r"\bmore\s+(?:info|information|details)\b",
    r"(?:আরও|আরো)\s+(?:তথ্য|বিস্তারিত)\s+(?:চাই|জানতে\s+চাই|দেন|বলুন)",
    r"(?:এটা|এইটা|এটি)\s+(?:সম্পর্কে|সম্বন্ধে)\s+(?:বিস্তারিত|আরও|আরো)\s+(?:বলুন|জানতে\s+চাই)",
]


def looks_like_ebitans_overview_request(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(
        re.search(pattern, text, re.IGNORECASE)
        for pattern in _EBITANS_OVERVIEW_PATTERNS
    )


def looks_like_payment_topic_denial(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(
        re.search(pattern, text, re.IGNORECASE)
        for pattern in _PAYMENT_TOPIC_DENIAL_PATTERNS
    )


def looks_like_generic_service_info_request(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(
        re.search(pattern, text, re.IGNORECASE)
        for pattern in _GENERIC_SERVICE_INFO_PATTERNS
    )


def build_ebitans_overview_reply(address: str = "", business_type: str = "") -> str:
    address = normalize_text(address)
    address_text = f" {address}" if address else ""
    reply = (
        f"অবশ্যই{address_text} 🙂 eBitans দিয়ে coding ছাড়াই নিজের brand-এর complete "
        "eCommerce website তৈরি ও manage করা যায়। Product ও category management, "
        "order tracking, customer information, payment gateway, courier integration, "
        "domain এবং cloud hosting এক জায়গা থেকেই manage করতে পারবেন।"
    )
    if not normalize_text(business_type):
        reply += " আপনার business-এ কী ধরনের product বিক্রি করেন?"
    return reply


def build_service_intent_correction_reply(address: str = "", business_type: str = "") -> str:
    address = normalize_text(address)
    address_text = f" {address}" if address else ""
    overview = build_ebitans_overview_reply(address=address, business_type=business_type)
    overview = overview.removeprefix(f"অবশ্যই{address_text} 🙂 ")
    return (
        f"দুঃখিত{address_text}, আগের replyটা আপনার প্রশ্নের সঙ্গে মেলেনি। "
        f"{overview}"
    )
