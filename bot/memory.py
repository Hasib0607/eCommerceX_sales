from bot.config import MAX_HISTORY_MESSAGES
from bot.db import get_connection


def _get_history(bot_type: str, session_id: str):
    """
    Load recent conversation history from SQLite.
    Returns a list of dicts with role/content.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT role, content
            FROM messages
            WHERE bot_type = ? AND session_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (bot_type, session_id, MAX_HISTORY_MESSAGES))

        rows = cursor.fetchall()

    # Reverse because we fetched newest first
    rows = list(reversed(rows))

    return [
        {
            "role": row["role"],
            "content": row["content"]
        }
        for row in rows
    ]


def _get_history_records(bot_type: str, session_id: str, limit: int | None = None, before_id: int | None = None):
    query = """
            SELECT id, role, content, created_at, reply_source, prompt_variant
            FROM messages
            WHERE bot_type = ? AND session_id = ?
        """
    params = [bot_type, session_id]

    if before_id:
        query += " AND id < ?"
        params.append(int(before_id))

    query += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit or MAX_HISTORY_MESSAGES))

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()

    rows = list(reversed(rows))
    return [
        {
            "id": row["id"],
            "role": row["role"],
            "content": row["content"],
            "created_at": row["created_at"],
            "reply_source": row["reply_source"],
            "prompt_variant": row["prompt_variant"],
        }
        for row in rows
    ]


def _trim_history(bot_type: str, session_id: str):
    # History is preserved for manual-chat review and pagination.
    # LLM context still stays bounded via _get_history(), which only reads
    # the latest MAX_HISTORY_MESSAGES items.
    return


def _save_history(
    bot_type: str,
    session_id: str,
    user_message: str,
    bot_reply: str,
    reply_source: str = "",
    prompt_variant: str = "",
):
    """
    Save both user and assistant messages to SQLite.
    Then trim old messages to keep only the most recent N messages.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO messages (bot_type, session_id, role, content, reply_source, prompt_variant)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (bot_type, session_id, "user", user_message, "", ""))
        user_message_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO messages (bot_type, session_id, role, content, reply_source, prompt_variant)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (bot_type, session_id, "assistant", bot_reply, reply_source, prompt_variant))
        assistant_message_id = cursor.lastrowid

        conn.commit()

    _trim_history(bot_type, session_id)
    return {
        "user_message_id": user_message_id,
        "assistant_message_id": assistant_message_id,
    }


def _append_history_message(bot_type: str, session_id: str, role: str, content: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO messages (bot_type, session_id, role, content)
            VALUES (?, ?, ?, ?)
        """, (bot_type, session_id, role, content))
        conn.commit()

    _trim_history(bot_type, session_id)


def delete_history_message_by_id(message_id: int):
    if not message_id:
        return

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM messages
            WHERE id = ?
        """, (message_id,))
        conn.commit()


def _reset_history(bot_type: str, session_id: str):
    """
    Delete all history for a given bot_type/session_id.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM messages
            WHERE bot_type = ? AND session_id = ?
        """, (bot_type, session_id))

        conn.commit()


# -----------------------------
# Sales memory functions
# -----------------------------
def get_sales_history(session_id: str):
    return _get_history("sales", session_id)


def save_sales_history(
    session_id: str,
    user_message: str,
    bot_reply: str,
    reply_source: str = "",
    prompt_variant: str = "",
):
    return _save_history(
        "sales",
        session_id,
        user_message,
        bot_reply,
        reply_source=reply_source,
        prompt_variant=prompt_variant,
    )


def get_sales_history_records(session_id: str, limit: int | None = None, before_id: int | None = None):
    return _get_history_records("sales", session_id, limit=limit, before_id=before_id)


def append_sales_history_message(session_id: str, role: str, content: str):
    _append_history_message("sales", session_id, role, content)


def reset_sales_history(session_id: str):
    _reset_history("sales", session_id)


# -----------------------------
# Support memory functions
# -----------------------------
def get_support_history(session_id: str):
    return _get_history("support", session_id)


def save_support_history(
    session_id: str,
    user_message: str,
    bot_reply: str,
    reply_source: str = "",
    prompt_variant: str = "",
):
    return _save_history(
        "support",
        session_id,
        user_message,
        bot_reply,
        reply_source=reply_source,
        prompt_variant=prompt_variant,
    )


def get_support_history_records(session_id: str, limit: int | None = None, before_id: int | None = None):
    return _get_history_records("support", session_id, limit=limit, before_id=before_id)


def append_support_history_message(session_id: str, role: str, content: str):
    _append_history_message("support", session_id, role, content)


def reset_support_history(session_id: str):
    _reset_history("support", session_id)
