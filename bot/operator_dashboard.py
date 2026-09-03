from bot.db import get_connection
from bot.scheduler_rules import get_due_followup_plans, get_unscheduled_pending_followup_plans


def get_operator_dashboard(limit_recent_leads: int = 10, include_previews: bool = True):
    with get_connection() as conn:
        cursor = conn.cursor()

        # lead counts
        cursor.execute("SELECT COUNT(*) AS total FROM leads")
        total_leads = cursor.fetchone()["total"]

        cursor.execute("SELECT COUNT(*) AS total FROM leads WHERE status = 'new'")
        new_leads = cursor.fetchone()["total"]

        cursor.execute("SELECT COUNT(*) AS total FROM leads WHERE status = 'active'")
        active_leads = cursor.fetchone()["total"]

        cursor.execute("SELECT COUNT(*) AS total FROM leads WHERE status = 'cold'")
        cold_leads = cursor.fetchone()["total"]

        cursor.execute("SELECT COUNT(*) AS total FROM leads WHERE status = 'converted'")
        converted_leads = cursor.fetchone()["total"]

        # outbound counts
        cursor.execute("SELECT COUNT(*) AS total FROM outbound_messages WHERE status = 'queued'")
        queued_outbound = cursor.fetchone()["total"]

        cursor.execute("SELECT COUNT(*) AS total FROM outbound_messages WHERE status = 'failed'")
        failed_outbound = cursor.fetchone()["total"]

        cursor.execute("SELECT COUNT(*) AS total FROM outbound_messages WHERE status = 'sent'")
        sent_outbound = cursor.fetchone()["total"]

        # handoff counts
        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM handoff_sessions
            WHERE is_handoff_active = 1
        """)
        active_handoffs = cursor.fetchone()["total"]

        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM learning_questions
            WHERE status = 'open'
        """)
        open_learning_questions = cursor.fetchone()["total"]

        if include_previews:
            cursor.execute("""
                SELECT
                    id,
                    session_id,
                    bot_type,
                    status,
                    first_seen,
                    last_seen,
                    last_user_message,
                    last_bot_reply,
                    follow_up_required
                FROM leads
                ORDER BY last_seen DESC, id DESC
                LIMIT ?
            """, (limit_recent_leads,))
            recent_leads = [dict(row) for row in cursor.fetchall()]

            cursor.execute("""
                SELECT
                    id,
                    session_id,
                    bot_type,
                    user_message,
                    gap_reason,
                    created_at
                FROM learning_questions
                WHERE status = 'open'
                ORDER BY id DESC
                LIMIT 10
            """)
            learning_questions_preview = [dict(row) for row in cursor.fetchall()]
        else:
            recent_leads = []
            learning_questions_preview = []

    due_followups = get_due_followup_plans(limit=20 if include_previews else 1)
    unscheduled_followups = get_unscheduled_pending_followup_plans(limit=20 if include_previews else 1)

    payload = {
        "summary": {
            "total_leads": total_leads,
            "new_leads": new_leads,
            "active_leads": active_leads,
            "cold_leads": cold_leads,
            "converted_leads": converted_leads,
            "queued_outbound": queued_outbound,
            "failed_outbound": failed_outbound,
            "sent_outbound": sent_outbound,
            "active_handoffs": active_handoffs,
            "open_learning_questions": open_learning_questions,
            "due_followup_plans": len(due_followups),
            "unscheduled_followup_plans": len(unscheduled_followups),
        },
    }

    if include_previews:
        payload.update({
            "recent_leads": recent_leads,
            "learning_questions_preview": learning_questions_preview,
            "due_followup_plans_preview": due_followups,
            "unscheduled_followup_plans_preview": unscheduled_followups,
        })

    return payload
