from __future__ import annotations

import json
import os
from typing import Any

from bot.sales_v2.assistant_flow import build_assistant_turn
from bot.sales_v2.phase1_analysis import Phase1TurnAnalysis
from bot.sales_v2.phase1_validators import validate_phase1_reply


def build_phase1_reply(
    user_message: str,
    analysis: Phase1TurnAnalysis,
    *,
    memory_snapshot: Any | None = None,
    session_id: str = "",
) -> str:
    llm_reply = _generate_with_openai(user_message, analysis, memory_snapshot=memory_snapshot)
    if llm_reply:
        return sanitize_phase1_reply(llm_reply, analysis, memory_snapshot=memory_snapshot)
    turn = build_assistant_turn(
        user_message,
        analysis,
        memory_snapshot=memory_snapshot,
        session_id=session_id,
    )
    return sanitize_phase1_reply(turn.reply, analysis, memory_snapshot=memory_snapshot)


def sanitize_phase1_reply(
    reply: str,
    analysis: Phase1TurnAnalysis,
    *,
    memory_snapshot: Any | None = None,
) -> str:
    cleaned = " ".join((reply or "").strip().split())
    if not cleaned:
        turn = build_assistant_turn("", analysis, memory_snapshot=memory_snapshot)
        cleaned = turn.reply
    issues = validate_phase1_reply(cleaned, analysis, memory_snapshot=memory_snapshot)
    if issues:
        turn = build_assistant_turn("", analysis, memory_snapshot=memory_snapshot)
        cleaned = turn.reply
    return cleaned[:1600]


def _openai_enabled() -> bool:
    return (
        os.getenv("SALES_V2_OPENAI_ENABLED", "1").strip() == "1"
        and bool(os.getenv("OPENAI_API_KEY"))
    )


def _generate_with_openai(
    user_message: str,
    analysis: Phase1TurnAnalysis,
    *,
    memory_snapshot: Any | None = None,
) -> str:
    if not _openai_enabled():
        return ""
    try:
        from openai import OpenAI
    except Exception:
        return ""

    from bot.config import (
        ECOMMERCEX_ADMIN_INTRO_VIDEO_URL,
        ECOMMERCEX_BRAND_NAME,
        ECOMMERCEX_PRICING_URL,
        ECOMMERCEX_WEBSITE_URL,
    )
    from bot.sales_v2.phase1_knowledge import SERVICE_POINTS, select_demo_links

    knowledge = {
        "brand": ECOMMERCEX_BRAND_NAME,
        "website_url": ECOMMERCEX_WEBSITE_URL,
        "pricing_url": ECOMMERCEX_PRICING_URL,
        "admin_intro_video_url": ECOMMERCEX_ADMIN_INTRO_VIDEO_URL,
        "service_points": SERVICE_POINTS,
        "theme_catalog": select_demo_links("", limit=1)[0] if select_demo_links("", limit=1) else "",
        "demo_links": select_demo_links(analysis.business_type),
        "phase_scope": "new_customer: greeting already sent; answer about/features/pricing/demo briefly with allowed links",
    }
    try:
        client = OpenAI()
        response = client.chat.completions.create(
            model=os.getenv("SALES_V2_REPLY_MODEL", "gpt-4o-mini"),
            temperature=0.35,
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"You are {ECOMMERCEX_BRAND_NAME} sales assistant. Reply in Bangla/Banglish. "
                        "Keep replies very short (1-2 sentences). Share live pricing from knowledge when asked. "
                        "For pricing include pricing_url. For features include admin_intro_video_url. "
                        "For about/intro include website_url. Unknown questions: say you will find out and ask for time. "
                        "Do not push payment in Phase 1."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "customer_message": user_message,
                            "analysis": analysis.to_dict(),
                            "knowledge": knowledge,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
        )
        return response.choices[0].message.content or ""
    except Exception:
        return ""
