from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from typing import Any, Mapping

from bot.sales_v2.phase1_context import classify_phase1_context
from bot.utils import normalize_text


PHASE1_TOPICS = {"intro", "service_details", "package_pricing", "theme_demo", "clarification"}


@dataclass(frozen=True)
class Phase1TurnAnalysis:
    topic: str
    confidence: float
    reason: str
    wants_price: bool = False
    wants_demo: bool = False
    wants_service_details: bool = False
    wants_intro: bool = False
    sku_count: int | None = None
    business_type: str = ""
    asks_monthly_yearly: bool = False
    asks_customization: bool = False
    asks_live_client: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_phase1_turn(
    user_message: str,
    *,
    memory_snapshot: Any | None = None,
) -> Phase1TurnAnalysis:
    llm_result = _analyze_with_openai(user_message, memory_snapshot=memory_snapshot)
    if llm_result:
        return llm_result
    return _analyze_locally(user_message, memory_snapshot=memory_snapshot)


def _openai_enabled() -> bool:
    return (
        os.getenv("SALES_V2_OPENAI_ENABLED", "1").strip() == "1"
        and bool(os.getenv("OPENAI_API_KEY"))
    )


def _analyze_with_openai(
    user_message: str,
    *,
    memory_snapshot: Any | None = None,
) -> Phase1TurnAnalysis | None:
    if not _openai_enabled():
        return None

    try:
        from openai import OpenAI
    except Exception:
        return None

    memory = _compact_memory(memory_snapshot)
    prompt = (
        "Analyze the customer's full sentence and conversation context. "
        "Do not route by a single keyword. Return only JSON with: "
        "topic one of intro, service_details, package_pricing, theme_demo, clarification; "
        "confidence 0..1; reason; wants_price; wants_demo; "
        "wants_service_details; wants_intro; sku_count integer/null; business_type string; "
        "asks_monthly_yearly; asks_customization; asks_live_client. "
        "Use package_pricing when the customer asks cost, package, plan, renewal, monthly/yearly, "
        "or says product quantity to choose a plan. Use theme_demo when asking for demo, sample, "
        "theme, template, website example, design look. Use service_details for features, "
        "what is included, hosting, payment/courier/admin/product/order management. "
        "Use intro for greetings or broad 'what is this' before details."
    )
    try:
        client = OpenAI()
        response = client.chat.completions.create(
            model=os.getenv("SALES_V2_ANALYZER_MODEL", "gpt-4o-mini"),
            temperature=0,
            messages=[
                {"role": "system", "content": prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "customer_message": user_message,
                            "memory": memory,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        data = json.loads(content)
        return _coerce_analysis(data)
    except Exception:
        return None


def _coerce_analysis(data: Mapping[str, Any]) -> Phase1TurnAnalysis:
    topic = str(data.get("topic") or "intro").strip()
    if topic not in PHASE1_TOPICS:
        topic = "intro"
    confidence = _float_between(data.get("confidence"), default=0.65)
    sku_count = _coerce_sku_count(data.get("sku_count"))
    return Phase1TurnAnalysis(
        topic=topic,
        confidence=confidence,
        reason=str(data.get("reason") or "full_sentence_analysis").strip()[:240],
        wants_price=bool(data.get("wants_price")),
        wants_demo=bool(data.get("wants_demo")),
        wants_service_details=bool(data.get("wants_service_details")),
        wants_intro=bool(data.get("wants_intro")),
        sku_count=sku_count,
        business_type=str(data.get("business_type") or "").strip()[:80],
        asks_monthly_yearly=bool(data.get("asks_monthly_yearly")),
        asks_customization=bool(data.get("asks_customization")),
        asks_live_client=bool(data.get("asks_live_client")),
    )


def _analyze_locally(
    user_message: str,
    *,
    memory_snapshot: Any | None = None,
) -> Phase1TurnAnalysis:
    text = normalize_text(user_message or "")
    sku_count = _extract_sku_count(text)
    business_type = _infer_business_type(text, memory_snapshot)

    decision = classify_phase1_context(text, sku_count=sku_count)

    return Phase1TurnAnalysis(
        topic=decision.topic,
        confidence=decision.confidence,
        reason=decision.reason,
        wants_price=decision.wants_price,
        wants_demo=decision.wants_demo,
        wants_service_details=decision.wants_service_details,
        wants_intro=decision.wants_intro or decision.topic == "intro",
        sku_count=sku_count,
        business_type=business_type,
        asks_monthly_yearly=decision.asks_monthly_yearly,
        asks_customization=decision.asks_customization,
        asks_live_client=decision.asks_live_client,
    )


def _contains_any(text: str, signals: tuple[str, ...]) -> bool:
    return any(signal in text for signal in signals)


def _extract_sku_count(text: str) -> int | None:
    patterns = [
        r"(\d{1,6})\s*(?:ta|ti|টা|টি)?\s*(?:product|products|item|items|sku|পণ্য|প্রোডাক্ট)",
        r"(?:product|products|item|items|sku|পণ্য|প্রোডাক্ট)\s*(?:around|about|প্রায়|মতো|হবে|থাকবে)?\s*(\d{1,6})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return _coerce_sku_count(match.group(1))
    return None


def _coerce_sku_count(value: Any) -> int | None:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return min(number, 999999)


def _infer_business_type(text: str, memory_snapshot: Any | None) -> str:
    memory_type = ""
    if memory_snapshot is not None:
        lead_memory = getattr(memory_snapshot, "lead_memory", {}) or {}
        memory_type = str(lead_memory.get("business_type") or "").strip()
    if memory_type:
        return memory_type
    mapping = {
        "fashion": ("fashion", "dress", "clothing", "বুটিক", "ফ্যাশন", "ড্রেস"),
        "food": ("food", "spice", "oil", "grocery", "খাবার", "মসলা", "তেল"),
        "beauty": ("beauty", "cosmetic", "skincare", "বিউটি", "কসমেটিক"),
        "gadget": ("gadget", "electronics", "mobile", "গ্যাজেট", "ইলেকট্রনিক"),
    }
    for label, signals in mapping.items():
        if _contains_any(text, signals):
            return label
    return ""


def _float_between(value: Any, *, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, number))


def _compact_memory(memory_snapshot: Any | None) -> dict[str, Any]:
    if memory_snapshot is None:
        return {}
    if hasattr(memory_snapshot, "to_dict"):
        data = memory_snapshot.to_dict()
    else:
        data = {}
    return {
        "lead_memory": data.get("lead_memory", {}),
        "archived_summary": data.get("archived_summary", {}),
        "customer_state": data.get("customer_state", {}),
        "recent_history": data.get("history", [])[-6:],
    }
