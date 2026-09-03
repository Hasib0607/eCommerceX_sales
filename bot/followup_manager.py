from bot.db import get_connection


def create_followup(session_id: str, bot_type: str, follow_up_message: str):
    """
    Create one follow-up entry in queue.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO follow_ups (session_id, bot_type, follow_up_message, status)
            VALUES (?, ?, ?, 'pending')
        """, (session_id, bot_type, follow_up_message))

        conn.commit()


def get_pending_followups():
    """
    Return all pending follow-up entries.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, session_id, bot_type, follow_up_message, status, created_at
            FROM follow_ups
            WHERE status = 'pending'
            ORDER BY id DESC
        """)

        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def mark_followup_sent(followup_id: int) -> bool:
    """
    Mark one follow-up as sent.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE follow_ups
            SET status = 'sent'
            WHERE id = ?
        """, (followup_id,))

        conn.commit()
        return cursor.rowcount > 0