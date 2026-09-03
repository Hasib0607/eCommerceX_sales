from __future__ import annotations

import re
from typing import Any

from bot.config import (
    ECOMMERCEX_ADMIN_INTRO_VIDEO_URL,
    ECOMMERCEX_PRICING_URL,
    ECOMMERCEX_WEBSITE_URL,
)
from bot.sales_v2.phase1_analysis import Phase1TurnAnalysis
from bot.sales_v2.phase1_knowledge import (
    EBITANS_THEMES_AND_DEMOS_URL,
    PACKAGES,
    select_demo_links,
)
from bot.utils import normalize_text


ALLOWED_URLS = {
    EBITANS_THEMES_AND_DEMOS_URL,
    ECOMMERCEX_WEBSITE_URL,
    ECOMMERCEX_PRICING_URL,
    ECOMMERCEX_ADMIN_INTRO_VIDEO_URL,
    *select_demo_links("", limit=100),
}
PACKAGE_PRICE_NUMBERS = {
    *(str(package.monthly) for package in PACKAGES),
    *(str(package.yearly) for package in PACKAGES),
}
ALLOWED_NUMBERS = {
    *(str(package.product_limit) for package in PACKAGES if package.product_limit is not None),
    "1",
    "2",
    "3",
    "4",
}
PACKAGE_PRICE_MAP = {
    package.label.lower(): {str(package.monthly), str(package.yearly), str(package.product_limit or "")}
    for package in PACKAGES
}


def validate_phase1_reply(
    reply: str,
    analysis: Phase1TurnAnalysis,
    *,
    memory_snapshot: Any | None = None,
) -> list[str]:
    issues: list[str] = []
    cleaned = reply or ""

    if _question_count(cleaned) > 1:
        issues.append("too_many_questions")
    if _has_forbidden_cta(cleaned):
        issues.append("phase1_forbidden_cta")
    if _has_unsupported_claim(cleaned):
        issues.append("unsupported_claim")
    if analysis.topic != "package_pricing" and _has_forbidden_price_amount(cleaned):
        issues.append("forbidden_price_amount")
    if _has_unapproved_url(cleaned):
        issues.append("unapproved_url")
    if analysis.topic != "package_pricing" and _has_price_consistency_issue(cleaned):
        issues.append("price_consistency")
    if _is_repeated_reply(cleaned, memory_snapshot):
        issues.append("repeated_reply")
    if _topic_misaligned(cleaned, analysis):
        issues.append("topic_misaligned")

    return issues


def _question_count(text: str) -> int:
    return text.count("?") + text.count("？")


def _has_forbidden_cta(text: str) -> bool:
    lower = text.lower()
    blocked_phrases = (
        "payment kore",
        "payment করে",
        "bkash",
        "bikash",
        "nagad",
        "advance payment",
        "আজই payment",
        "order confirm",
        "pay kore",
        "invoice",
    )
    return any(phrase.lower() in lower for phrase in blocked_phrases)


def _has_unsupported_claim(text: str) -> bool:
    lower = text.lower()
    unsupported = (
        "free domain",
        "ডোমেইন ফ্রি",
        "lifetime",
        "লাইফটাইম",
        "guaranteed sale",
        "sales guarantee",
        "unlimited free",
    )
    return any(item in lower for item in unsupported)


def _has_forbidden_price_amount(text: str) -> bool:
    lower = text.lower()
    if any(number in re.findall(r"\b\d{2,6}\b", lower) for number in PACKAGE_PRICE_NUMBERS):
        return True
    return bool(re.search(r"(?:৳|টাকা|taka|tk)\s*\d|\d+\s*(?:টাকা|taka|tk)", lower))


def _has_unapproved_url(text: str) -> bool:
    for raw_url in re.findall(r"https?://[^\s)]+", text):
        url = raw_url.rstrip(".,।")
        if url not in ALLOWED_URLS and not url.startswith(ECOMMERCEX_WEBSITE_URL):
            return True
    return False


def _has_price_consistency_issue(text: str) -> bool:
    lower = text.lower()
    numbers = set(re.findall(r"\b\d{2,6}\b", lower))
    if not numbers:
        return False

    unknown_numbers = {
        number for number in numbers
        if number not in ALLOWED_NUMBERS and not (1900 <= int(number) <= 2099)
    }
    if unknown_numbers:
        return True

    mentioned_labels = [label for label in PACKAGE_PRICE_MAP if label in lower]
    if len(mentioned_labels) != 1:
        return False

    for label, allowed in PACKAGE_PRICE_MAP.items():
        if label in lower:
            related_price_numbers = {number for number in numbers if int(number) >= 500}
            if related_price_numbers and not related_price_numbers.issubset(allowed):
                return True
    return False


def _is_repeated_reply(text: str, memory_snapshot: Any | None) -> bool:
    if memory_snapshot is None:
        return False
    history = getattr(memory_snapshot, "history", []) or []
    normalized = normalize_text(text)
    for item in reversed(history[-4:]):
        if item.get("role") == "assistant" and normalize_text(item.get("content", "")) == normalized:
            return True
    return False


def _topic_misaligned(text: str, analysis: Phase1TurnAnalysis) -> bool:
    lower = text.lower()
    if analysis.topic == "theme_demo":
        return "https://" not in lower and "theme" not in lower and "demo" not in lower and "custom" not in lower
    if analysis.topic == "package_pricing":
        return (
            "pricing" not in lower
            and ECOMMERCEX_PRICING_URL not in text
            and "package" not in lower
            and "monthly" not in lower
            and "yearly" not in lower
            and "টাকা" not in text
        )
    if analysis.topic == "service_details":
        return "website" not in lower and "ওয়েবসাইট" not in text and "e-commerce" not in lower
    return False
