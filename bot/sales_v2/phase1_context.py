from __future__ import annotations

from dataclasses import dataclass

from bot.utils import normalize_text


@dataclass(frozen=True)
class ContextIntent:
    topic: str
    confidence: float
    reason: str
    wants_price: bool = False
    wants_demo: bool = False
    wants_service_details: bool = False
    wants_intro: bool = False
    asks_monthly_yearly: bool = False
    asks_customization: bool = False
    asks_live_client: bool = False


PRICE_SIGNALS = (
    "package price",
    "package er price",
    "koto price",
    "koto taka",
    "monthly",
    "yearly",
    "subscription",
    "renew",
    "price",
    "pricing",
    "package",
    "plan",
    "cost",
    "charge",
    "টাকা",
    "দাম",
    "প্রাইস",
    "প্যাকেজ",
    "খরচ",
    "মাসিক",
    "বার্ষিক",
)
DEMO_SIGNALS = (
    "demo dekh",
    "sample dekh",
    "theme dekh",
    "template dekh",
    "website example",
    "site example",
    "demo",
    "sample",
    "theme",
    "template",
    "ডেমো",
    "স্যাম্পল",
    "থিম",
    "টেমপ্লেট",
)
LIVE_CLIENT_SIGNALS = (
    "live client",
    "client site",
    "real website",
    "real site",
    "customer website",
    "লাইভ ক্লায়েন্ট",
    "ক্লায়েন্ট সাইট",
    "রিয়েল সাইট",
)
CUSTOMIZATION_SIGNALS = (
    "customize",
    "customization",
    "change design",
    "brand er moto",
    "নিজের মতো",
    "কাস্টম",
    "কাস্টমাইজ",
    "পরিবর্তন",
)
SERVICE_SIGNALS = (
    "ki service",
    "what service",
    "service details",
    "more info",
    "about",
    "include",
    "feature",
    "website ban",
    "website service",
    "business online",
    "ecommerce website",
    "e-commerce website",
    "সার্ভিস",
    "ফিচার",
    "কি কি",
    "কী কী",
    "সম্পর্কে",
)
INTRO_SIGNALS = ("hi", "hello", "hey", "assalam", "আসসালাম", "হাই", "হ্যালো")
NEGATION_TERMS = (
    "na",
    "nai",
    "no",
    "not",
    "chara",
    "without",
    "না",
    "নাই",
    "নয়",
    "নয়",
    "ছাড়া",
    "ছাড়া",
)


def classify_phase1_context(text: str, *, sku_count: int | None = None) -> ContextIntent:
    normalized = normalize_text(text or "").lower()
    tokens = normalized.split()

    price_score = _score_signals(normalized, PRICE_SIGNALS)
    demo_score = _score_signals(normalized, DEMO_SIGNALS)
    live_score = _score_signals(normalized, LIVE_CLIENT_SIGNALS)
    customization_score = _score_signals(normalized, CUSTOMIZATION_SIGNALS)
    service_score = _score_signals(normalized, SERVICE_SIGNALS)
    intro_score = _score_signals(normalized, INTRO_SIGNALS)

    asks_monthly_yearly = _score_signals(
        normalized,
        ("monthly", "yearly", "renew", "subscription", "মাসিক", "বার্ষিক", "মাস", "বছর"),
    ) > 0
    asks_live_client = live_score > 0
    asks_customization = customization_score > 0

    if sku_count is not None:
        price_score += 3.0

    # Customization is a service capability question unless the full sentence
    # explicitly asks to see demos/templates.
    if asks_customization and demo_score <= 0:
        service_score += 2.0

    # Live client examples are demo/reference intent.
    if live_score > 0:
        demo_score += live_score + 1.0

    scores = {
        "package_pricing": price_score,
        "theme_demo": demo_score,
        "service_details": service_score,
        "intro": intro_score if len(tokens) <= 5 else 0.0,
    }
    topic, top_score = max(scores.items(), key=lambda item: item[1])
    second_score = sorted(scores.values(), reverse=True)[1] if len(scores) > 1 else 0.0

    if top_score <= 0:
        return ContextIntent(
            topic="clarification",
            confidence=0.35,
            reason="full_message_context_unclear",
        )

    # If a long message only contains one weak cue, don't overfit to that word.
    if len(tokens) > 5 and top_score < 2.0 and sku_count is None:
        return ContextIntent(
            topic="clarification",
            confidence=0.42,
            reason="single_weak_signal_in_long_message",
        )

    # If two intents are nearly tied, ask instead of guessing.
    if second_score > 0 and (top_score - second_score) < 0.75:
        return ContextIntent(
            topic="clarification",
            confidence=0.48,
            reason="mixed_intent_needs_clarification",
            wants_price=price_score > 0,
            wants_demo=demo_score > 0,
            wants_service_details=service_score > 0,
            wants_intro=intro_score > 0,
            asks_monthly_yearly=asks_monthly_yearly,
            asks_customization=asks_customization,
            asks_live_client=asks_live_client,
        )

    confidence = min(0.92, 0.58 + (top_score * 0.08))
    return ContextIntent(
        topic=topic,
        confidence=confidence,
        reason=f"full_message_context:{topic}:score={top_score:.1f}",
        wants_price=price_score > 0,
        wants_demo=demo_score > 0,
        wants_service_details=service_score > 0,
        wants_intro=topic == "intro",
        asks_monthly_yearly=asks_monthly_yearly,
        asks_customization=asks_customization,
        asks_live_client=asks_live_client,
    )


def _score_signals(text: str, signals: tuple[str, ...]) -> float:
    score = 0.0
    for signal in signals:
        if signal not in text:
            continue
        if _is_negated_signal(text, signal):
            continue
        score += 2.0 if " " in signal else 1.0
    return score


def _is_negated_signal(text: str, signal: str) -> bool:
    index = text.find(signal)
    if index < 0:
        return False
    before = text[max(0, index - 8):index]
    after = text[index + len(signal):index + len(signal) + 14]
    window = f"{before} {after}"
    return any(term in window.split() for term in NEGATION_TERMS) or any(term in window for term in ("lagbe na", "দরকার নাই"))
