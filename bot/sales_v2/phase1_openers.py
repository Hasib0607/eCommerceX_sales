from __future__ import annotations

from typing import Any

from bot.sales.agent_persona import build_sales_agent_self_intro
from bot.sales.conversation_flow import extract_personal_name_from_push_name
from bot.config import ECOMMERCEX_BRAND_NAME
from bot.utils import normalize_text


DEFAULT_AD_MESSAGES = {
    "hello! can i get more info on this?",
    "hi, আমি চাই আমার নিজের e-commerce website",
    "hi, আমি চাই আমার নিজের e-commer",
}

DEFAULT_AGENT_INTRO = f"আমি রাইদা (Raida), {ECOMMERCEX_BRAND_NAME}-এ Sales Executive হিসেবে কর্মরত আছি।"

AD_DEFAULT_FOLLOWUP = (
    "আপনার business online নাকি offline, এবং কী ধরনের service প্রয়োজন, "
    "তা জানালে আমরা আপনার জন্য suitable plan বা solution সাজেস্ট করতে পারব।"
)


def build_agent_intro(memory_snapshot: Any | None = None, persona: dict[str, str] | None = None) -> str:
    address = _customer_address(memory_snapshot)
    address_text = f" {address}" if address else " ভাইজান"
    agent_intro = build_sales_agent_self_intro(persona) or DEFAULT_AGENT_INTRO
    return f"আসসালামু আলাইকুম{address_text} 🙂 {agent_intro}"


def is_default_ad_message_only(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if text in DEFAULT_AD_MESSAGES:
        return True
    return (
        text.startswith("hello! can i get more info on this")
        or text.startswith("hi, আমি চাই আমার নিজের e-commerce")
    )


def _customer_address(memory_snapshot: Any | None) -> str:
    if memory_snapshot is None:
        return ""
    lead_memory = getattr(memory_snapshot, "lead_memory", {}) or {}
    lead = getattr(memory_snapshot, "lead", {}) or {}
    raw_name = (
        lead_memory.get("customer_name")
        or lead.get("whatsapp_push_name")
        or lead.get("customer_name")
        or ""
    )
    display = extract_personal_name_from_push_name(raw_name)
    if display:
        return f"{display} ভাইজান"
    return ""
