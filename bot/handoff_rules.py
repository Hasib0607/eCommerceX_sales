from datetime import datetime, timedelta

from bot.db import get_connection
from bot.sales.lead_intelligence import (
    build_closer_brief,
    build_recommended_closer_action,
    build_suggested_manual_reply,
    handoff_priority,
    handoff_sla_deadline,
)

HANDOFF_KEYWORDS = [
    "human",
    "agent",
    "representative",
    "call korun",
    "call me",
    "owner",
    "manager",
    "real person",
    "manual support",
    "লোক দিন",
    "মানুষ",
    "এজেন্ট",
    "কল করুন",
    "কল দেন",
    "ফোন দিন",
    "ফোন করবেন",
    "ওনার",
    "ম্যানেজার",
    "কথা বলবো",
    "কথা বলতে চাই",
    "সরাসরি কথা",
]


def should_trigger_handoff(user_message: str) -> bool:
    text = (user_message or "").strip().lower()
    return any(keyword in text for keyword in HANDOFF_KEYWORDS)


def get_handoff_state(session_id: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                is_handoff_active,
                reason,
                assigned_to,
                trigger_category,
                trigger_message,
                triggered_from_stage,
                lead_score_at_handoff,
                suggested_package,
                last_objection,
                next_best_action,
                recommended_closer_action,
                closer_brief,
                sla_deadline_at,
                activated_at,
                resolved_at,
                reminder_sent_at,
                created_at,
                updated_at
            FROM handoff_sessions
            WHERE session_id = ?
        """, (session_id,))
        row = cursor.fetchone()

    if not row:
        return None

    payload = dict(row)
    payload["status"] = "active" if int(payload.get("is_handoff_active") or 0) == 1 else "resolved"
    payload["sales_stage"] = payload.get("triggered_from_stage") or ""
    payload["priority"] = handoff_priority(
        payload.get("lead_score_at_handoff") or 0,
        payload.get("triggered_from_stage") or "",
        payload.get("last_objection") or "",
    )
    payload["suggested_manual_reply"] = build_suggested_manual_reply(payload)

    try:
        sla_deadline = payload.get("sla_deadline_at")
        now = datetime.now()
        if isinstance(sla_deadline, str) and sla_deadline:
            sla_deadline_dt = datetime.fromisoformat(sla_deadline.replace(" ", "T"))
        else:
            sla_deadline_dt = sla_deadline
        if sla_deadline_dt:
            remaining = int((sla_deadline_dt - now).total_seconds() // 60)
            payload["sla_minutes_remaining"] = remaining
            payload["is_sla_overdue"] = remaining < 0
        else:
            payload["sla_minutes_remaining"] = None
            payload["is_sla_overdue"] = False
    except Exception:
        payload["sla_minutes_remaining"] = None
        payload["is_sla_overdue"] = False

    return payload


def activate_handoff(
    session_id: str,
    bot_type: str,
    reason: str = "",
    assigned_to: str = "",
    trigger_category: str = "",
    trigger_message: str = "",
    triggered_from_stage: str = "",
    lead_score_at_handoff=None,
    suggested_package: str = "",
    last_objection: str = "",
    next_best_action: str = "",
    recommended_closer_action: str = "",
    closer_brief: str = "",
    sla_deadline_at=None,
):
    from bot.lead_manager import get_lead_by_session
    from bot.lead_memory_manager import get_any_active_lead_memory

    lead = get_lead_by_session(session_id) or {}
    memory = get_any_active_lead_memory(session_id) or {}
    merged = {**memory, **lead}
    trigger_stage = triggered_from_stage or merged.get("sales_stage") or ""
    score = (
        lead_score_at_handoff
        if lead_score_at_handoff is not None
        else merged.get("lead_score")
        or 0
    )
    package_key = suggested_package or merged.get("suggested_package") or ""
    objection = last_objection or merged.get("last_objection") or ""
    next_action = next_best_action or merged.get("next_best_action") or ""
    closer_action = recommended_closer_action or build_recommended_closer_action(
        {
            **merged,
            "sales_stage": trigger_stage or merged.get("sales_stage") or "",
            "last_objection": objection,
            "next_best_action": next_action,
            "suggested_package": package_key,
        },
        handoff_reason=reason,
    )
    brief = closer_brief or build_closer_brief(
        {
            **merged,
            "sales_stage": trigger_stage or merged.get("sales_stage") or "",
            "last_objection": objection,
            "recommended_close_style": merged.get("recommended_close_style") or "",
            "suggested_package": package_key,
        },
        handoff_reason=reason,
    )
    if not sla_deadline_at:
        sla_deadline_at = handoff_sla_deadline(
            trigger_stage or merged.get("sales_stage") or "",
            int(score or 0),
        ).strftime("%Y-%m-%d %H:%M:%S")

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO handoff_sessions (
                session_id,
                bot_type,
                is_handoff_active,
                reason,
                assigned_to,
                trigger_category,
                trigger_message,
                triggered_from_stage,
                lead_score_at_handoff,
                suggested_package,
                last_objection,
                next_best_action,
                recommended_closer_action,
                closer_brief,
                sla_deadline_at,
                activated_at,
                updated_at
            )
            VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id) DO UPDATE SET
                bot_type = excluded.bot_type,
                is_handoff_active = 1,
                reason = excluded.reason,
                assigned_to = COALESCE(NULLIF(excluded.assigned_to, ''), handoff_sessions.assigned_to),
                trigger_category = COALESCE(NULLIF(excluded.trigger_category, ''), handoff_sessions.trigger_category),
                trigger_message = COALESCE(NULLIF(excluded.trigger_message, ''), handoff_sessions.trigger_message),
                triggered_from_stage = COALESCE(NULLIF(excluded.triggered_from_stage, ''), handoff_sessions.triggered_from_stage),
                lead_score_at_handoff = COALESCE(excluded.lead_score_at_handoff, handoff_sessions.lead_score_at_handoff),
                suggested_package = COALESCE(NULLIF(excluded.suggested_package, ''), handoff_sessions.suggested_package),
                last_objection = COALESCE(NULLIF(excluded.last_objection, ''), handoff_sessions.last_objection),
                next_best_action = COALESCE(NULLIF(excluded.next_best_action, ''), handoff_sessions.next_best_action),
                recommended_closer_action = COALESCE(NULLIF(excluded.recommended_closer_action, ''), handoff_sessions.recommended_closer_action),
                closer_brief = COALESCE(NULLIF(excluded.closer_brief, ''), handoff_sessions.closer_brief),
                sla_deadline_at = COALESCE(excluded.sla_deadline_at, handoff_sessions.sla_deadline_at),
                activated_at = CURRENT_TIMESTAMP,
                resolved_at = NULL,
                reminder_sent_at = NULL,
                updated_at = CURRENT_TIMESTAMP
        """, (
            session_id,
            bot_type,
            reason,
            assigned_to,
            trigger_category,
            trigger_message,
            trigger_stage,
            int(score or 0),
            package_key,
            objection,
            next_action,
            closer_action,
            brief,
            sla_deadline_at,
        ))

        conn.commit()


def resolve_handoff(session_id: str) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE handoff_sessions
            SET is_handoff_active = 0,
                resolved_at = CURRENT_TIMESTAMP,
                reminder_sent_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE session_id = ?
        """, (session_id,))

        conn.commit()
        return cursor.rowcount > 0


def is_handoff_active(session_id: str) -> bool:
    row = get_handoff_state(session_id)
    return bool(row and row.get("is_handoff_active") == 1)


def handoff_reply_message(address: str = "") -> str:
    address_text = f" {address}" if address else ""
    return (
        f"আস্সালমুয়ালাইকুম{address_text} 🙂 আমি আপনার নাম্বারটি sales team-এর সাথে share করে দিচ্ছি। "
        "তারা কিছুক্ষণের মাঝেই আপনাকে call করবে।"
    )


def get_due_handoff_reminders(limit: int = 20):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                hs.session_id,
                hs.bot_type,
                hs.reason,
                hs.activated_at,
                hs.reminder_sent_at
            FROM handoff_sessions hs
            WHERE hs.is_handoff_active = 1
              AND hs.activated_at IS NOT NULL
              AND hs.reminder_sent_at IS NULL
            ORDER BY hs.activated_at ASC
            """,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    cutoff = datetime.now() - timedelta(minutes=5)
    due = []
    for row in rows:
        try:
            activated_at = row.get("activated_at")
            if isinstance(activated_at, str):
                activated_at = datetime.fromisoformat(activated_at.replace(" ", "T"))
            if activated_at and activated_at <= cutoff:
                due.append(row)
        except Exception:
            continue

        if len(due) >= limit:
            break

    return due


def count_agent_messages_after(session_id: str, bot_type: str, activated_at):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*) AS total
            FROM messages
            WHERE session_id = ?
              AND bot_type = ?
              AND role IN ('assistant', 'agent')
              AND created_at >= ?
            """,
            (session_id, bot_type, activated_at),
        )
        row = cursor.fetchone()
    return int((row or {}).get("total") or 0)


def mark_handoff_reminder_sent(session_id: str) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE handoff_sessions
            SET reminder_sent_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE session_id = ?
            """,
            (session_id,),
        )
        conn.commit()
        return cursor.rowcount > 0
