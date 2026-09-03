from bot.db import get_connection
from bot.utils import normalize_text


def list_lead_comments(session_id: str, limit: int = 100):
    session_id = normalize_text(session_id)
    if not session_id:
        return []

    safe_limit = max(1, min(int(limit or 100), 300))
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                id,
                session_id,
                comment,
                created_by_uid,
                created_by_name,
                created_by_role,
                created_at
            FROM lead_comments
            WHERE session_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (session_id, safe_limit),
        )
        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def add_lead_comment(
    session_id: str,
    comment: str,
    created_by_uid: str = "",
    created_by_name: str = "",
    created_by_role: str = "",
):
    normalized_session_id = normalize_text(session_id)
    normalized_comment = normalize_text(comment)
    if not normalized_session_id:
        raise ValueError("session_id is required")
    if not normalized_comment:
        raise ValueError("comment is required")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO lead_comments (
                session_id,
                comment,
                created_by_uid,
                created_by_name,
                created_by_role
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                normalized_session_id,
                normalized_comment,
                normalize_text(created_by_uid),
                normalize_text(created_by_name),
                normalize_text(created_by_role),
            ),
        )
        comment_id = cursor.lastrowid
        conn.commit()

        cursor.execute(
            """
            SELECT
                id,
                session_id,
                comment,
                created_by_uid,
                created_by_name,
                created_by_role,
                created_at
            FROM lead_comments
            WHERE id = ?
            """,
            (comment_id,),
        )
        row = cursor.fetchone()

    return dict(row) if row else None
