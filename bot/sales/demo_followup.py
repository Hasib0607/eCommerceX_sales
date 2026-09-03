"""
After a sales reply that includes demo URLs:
1. Send a customization clarification (demo is reference, not mandatory)
2. Queue a "কেমন লাগলো?" interest-check follow-up (#3) for ~10 minutes later
"""

from __future__ import annotations

from bot.memory import append_sales_history_message
from bot.outbound_dispatcher import queue_outbound_message
from bot.utils import normalize_text
from bot.whatsapp_sender import dispatch_one_outbound

# Substrings (lowercase) that indicate demo links were shared.
_DEMO_URL_MARKERS = (
    "ebitans.store",
    "ebitans.com.bd/en/solutions/all-theme",
)

# If the primary reply already states customization / not forced to pick demo, skip extra message.
_CLARIFICATION_MARKERS = (
    "সম্পূর্ণ customizable",
    "সম্পূর্ণ কাস্টমাইজ",
    "fully customizable",
    "শুধো রেফারেন্স",
    "শুধু রেফারেন্স",
    "ইনস্পিরেশন",
    "inspiration",
    "ডেমোর মতোই হতে হবে না",
    "এই ডেমোই নিতে হবে না",
    "একই ডেমো লাগবে না",
    "বাধ্যতামূলক নয়",
    "বাধ্যতামূলক নয়",
    "ঠিক একই হবে না",
    "change করতে পারবেন",
    "চেঞ্জ করতে পারবেন",
    "পছন্দমতো",
    "নিজের মতো করে",
)

_FOLLOWUP_VARIANTS = [
    (
        "আরেকটা কথা পরিষ্কার করে বলি 🙂 যে ডেমো/লিংক দেখালাম—সেটা *ধারণা দেখানোর জন্য*, "
        "আপনার সাইট *ঠিক ওই রকমই* হবে বা *ওই ডেমোই বেছে নিতে হবে*—এমন কিছু না। "
        "আমাদের কাছ থেকে *সম্পূর্ণ customizable* ই-কমার্স সাইট পাবেন; লেআউট, রং, ক্যাটাগরি, পেমেন্ট, কুরিয়ার—সব আপনার *পছন্দমতো* সাজিয়ে নিতে পারবেন।"
    ),
    (
        "একটু clarify করে রাখি 🙂 ডেমোগুলো *শুধো রেফারেন্স*—মনে করবেন না যে *একই টেমপ্লেটই* নিতে হবে। "
        "আপনি আমাদের কাছ থেকে *ফুল কাস্টমাইজেবল* ওয়েবসাইট নেবেন, নিজের ব্র্যান্ড আর স্টাইলে গুছিয়ে নিতে পারবেন।"
    ),
    (
        "ডেমো দেখানোর পর একটা জিনিস বলে রাখি 🙂 এগুলো *ইনস্পিরেশন*; *মানে না* যে আপনার লাইভ সাইট *একদম এভাবেই* হবে। "
        "*Total customization*—চাইলে ধাপে ধাপে আমরা আপনার সঙ্গে মিলিয়ে বের করব কীভাবে সবচেয়ে ভালো লাগে।"
    ),
]


def reply_contains_demo_links(text: str) -> bool:
    t = (text or "").lower()
    return any(m in t for m in _DEMO_URL_MARKERS)


def reply_already_clarifies_demo_vs_customization(text: str) -> bool:
    """True when the assistant reply already carries the 'not locked to demo' message."""
    n = normalize_text(text or "").lower()
    if not n:
        return False
    if "সম্পূর্ণ customizable" in n or "fully customizable" in n:
        return True
    customization = any(
        x in n
        for x in (
            "কাস্টমাইজ",
            "customizable",
            "কাস্টমাইজেবল",
            "customization",
            "total customization",
        )
    )
    not_forced = any(x.lower() in n for x in _CLARIFICATION_MARKERS)
    return customization and not_forced


def _pick_followup_text(session_id: str) -> str:
    h = sum(ord(c) for c in (session_id or "")) % len(_FOLLOWUP_VARIANTS)
    return _FOLLOWUP_VARIANTS[h]


# Post-demo interest-check messages — "কেমন লাগলো?" (#3)
_POST_DEMO_INTEREST_VARIANTS = [
    (
        "\u09a1\u09c7\u09ae\u09cb\u099f\u09be \u09a6\u09c7\u0996\u09b2\u09c7\u09a8? \u0995\u09c7\u09ae\u09a8 \u09b2\u09be\u0997\u09b2\u09cb \u0986\u09aa\u09a8\u09be\u09b0? \u0995\u09cb\u09a8\u09cb \u09aa\u09cd\u09b0\u09b6\u09cd\u09a8 \u09a5\u09be\u0995\u09b2\u09c7 \u09ac\u09b2\u09c1\u09a8 \u2014 \u0986\u09ae\u09bf \u09b8\u09be\u09a5\u09c7\u0987 \u0986\u099b\u09bf \u09a1\u09bf\u099c\u09be\u0987\u09a8, \u09aa\u09cd\u09b0\u09be\u0987\u09b8, \u09ac\u09be \u09ab\u09bf\u099a\u09be\u09b0 \u09af\u09be \u099c\u09be\u09a8\u09a4\u09c7 \u099a\u09be\u09a8 \u09b8\u09ac\u09a8\u09bf\u09af\u09bc\u09c7\u0987 \u09b9\u09c7\u09b2\u09cd\u09aa \u0995\u09b0\u09ac\u09cb \ud83d\ude0a"
    ),
    (
        "\u09b8\u09be\u0987\u099f\u099f\u09be \u09a6\u09c7\u0996\u09b2\u09c7\u09a8 \u09a4\u09cb? \u09aa\u09cd\u09b0\u09a5\u09ae \u09a6\u09c7\u0996\u09c7 \u0995\u09c0 \u09ae\u09a8\u09c7 \u09b9\u09b2\u09cb? \u0986\u09aa\u09a8\u09be\u09b0 \u09ac\u09cd\u09af\u09ac\u09b8\u09be\u09b0 \u099c\u09a8\u09cd\u09af \u0995\u09cb\u09a8\u099f\u09be \u09b8\u09ac\u099a\u09c7\u09af\u09bc\u09c7 \u09ac\u09c7\u09b6\u09bf \u09ae\u09bf\u09b2\u09b2 \u09ac\u09b2\u09c1\u09a8 \u2014 \u09b8\u09c7\u0987 \u0985\u09a8\u09c1\u09af\u09be\u09af\u09bc\u09c0 customize \u0995\u09b0\u09c7 \u09a6\u09bf\u09a4\u09c7 \u09aa\u09be\u09b0\u09ac\u09cb \ud83d\ude4c"
    ),
    (
        "\u0986\u09aa\u09a8\u09be\u09b0 \u0995\u09be\u099b\u09c7 \u09a1\u09c7\u09ae\u09cb\u099f\u09be \u09b6\u09c7\u09af\u09bc\u09be\u09b0 \u0995\u09b0\u09c7\u099b\u09bf\u09b2\u09be\u09ae \u2014 \u09a6\u09c7\u0996\u09be\u09b0 \u09b8\u09c1\u09af\u09cb\u0997 \u09b9\u09af\u09bc\u09c7\u099b\u09c7? \u09a6\u09c7\u0996\u09b2\u09c7 \u099c\u09be\u09a8\u09be\u09ac\u09c7\u09a8, \u0995\u09c0 \u09ad\u09be\u09b2\u09cb \u09b2\u09be\u0997\u09b2\u09cb, \u0995\u09c0 \u099c\u09be\u09a8\u09a4\u09c7 \u099a\u09be\u09a8 \u09ac\u09be \u0995\u09cb\u09a8\u09cb \u09b8\u09cd\u09aa\u09c7\u09b6\u09be\u09b2 \u09a1\u09bf\u099c\u09be\u0987\u09a8 \u09ae\u09be\u09a5\u09be\u09af\u09bc \u0986\u09a8\u09c7 \u0995\u09bf\u09a8\u09be \ud83d\ude0a"
    ),
]

# Keywords in reply text that already ask for demo feedback — skip duplicate followup
_DEMO_FEEDBACK_ASK_MARKERS = (
    "\u0995\u09c7\u09ae\u09a8 \u09b2\u09be\u0997\u09b2\u09cb",
    "\u0995\u09c7\u09ae\u09a8 \u09b2\u09be\u0997\u09b2",
    "\u0995\u09c7\u09ae\u09a8 \u09b2\u09be\u0997\u09bf\u09b2",
    "demo \u09a6\u09c7\u0996\u09b2\u09c7\u09a8",
    "\u09a1\u09c7\u09ae\u09cb \u09a6\u09c7\u0996\u09b2\u09c7\u09a8",
    "what do you think",
    "how does it look",
)


def _reply_already_asks_demo_feedback(text: str) -> bool:
    n = (text or "").lower()
    return any(m.lower() in n for m in _DEMO_FEEDBACK_ASK_MARKERS)


def get_post_demo_interest_followup(session_id: str) -> str:
    """Return a 'কেমন লাগলো?' message variant for the given session."""
    h = sum(ord(c) for c in (session_id or "")) % len(_POST_DEMO_INTEREST_VARIANTS)
    return _POST_DEMO_INTEREST_VARIANTS[h]


def build_demo_interest_hint(primary_reply_text: str) -> str:
    """
    #3 — Returns hint block for conversation_flow to remind LLM to follow up on demo.
    Only non-empty when demo links were shared and no feedback-ask present.
    """
    if not reply_contains_demo_links(primary_reply_text):
        return ""
    if _reply_already_asks_demo_feedback(primary_reply_text):
        return ""
    return (
        "[INTERNAL HINT — never show to customer]\n"
        "Demo links were shared. In your next reply (if customer doesn't respond in ~10 min),\n"
        "ask 'কেমন লাগলো?' to check their reaction. Keep it warm and curiosity-driven, not pushy."
    )


def maybe_queue_demo_interest_followup(
    session_id: str,
    primary_reply_text: str,
    delay_minutes: int = 10,
) -> dict:
    """
    #3 — Queue a post-demo 'কেমন লাগলো?' follow-up if demo links were shared
    and the primary reply didn't already ask for feedback.
    Uses followup_plan_manager so it fires after delay_minutes.
    """
    sid = normalize_text(session_id)
    if not sid:
        return {"queued": False, "reason": "no_session"}
    if not reply_contains_demo_links(primary_reply_text):
        return {"queued": False, "reason": "no_demo_links"}
    if _reply_already_asks_demo_feedback(primary_reply_text):
        return {"queued": False, "reason": "already_asked_in_primary"}

    try:
        from datetime import datetime, timedelta
        from bot.followup_plan_manager import auto_create_followup_plan_if_missing

        scheduled = (datetime.utcnow() + timedelta(minutes=delay_minutes)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        plan_id = auto_create_followup_plan_if_missing(
            session_id=sid,
            bot_type="sales",
            reason="demo_pending",
            note=get_post_demo_interest_followup(sid),
            scheduled_for=scheduled,
            priority="normal",
        )
        return {"queued": plan_id is not None, "plan_id": plan_id, "scheduled_for": scheduled}
    except Exception as exc:
        return {"queued": False, "reason": "error", "error": str(exc)}


def maybe_send_sales_demo_customization_followup(session_id: str, primary_reply_text: str) -> dict:
    """
    Queue + dispatch a second assistant message when the first contained demo URLs
    but did not already explain customization / non-binding demos.
    """
    sid = normalize_text(session_id)
    if not sid:
        return {"sent": False, "reason": "no_session"}

    if not reply_contains_demo_links(primary_reply_text):
        return {"sent": False, "reason": "no_demo_links"}

    if reply_already_clarifies_demo_vs_customization(primary_reply_text):
        return {"sent": False, "reason": "already_clarified_in_primary"}

    note = _pick_followup_text(sid)
    try:
        append_sales_history_message(sid, "assistant", note)
        outbound_id = queue_outbound_message(
            session_id=sid,
            bot_type="sales",
            source_type="auto",
            message_type="text",
            message_text=note,
            source_id=None,
            image_url="",
            scheduled_for=None,
        )
        dispatch_result = dispatch_one_outbound(outbound_id)
        return {
            "sent": bool(dispatch_result.get("success")),
            "outbound_id": outbound_id,
            "dispatch_result": dispatch_result,
        }
    except Exception as exc:
        return {"sent": False, "reason": "error", "error": str(exc)}
