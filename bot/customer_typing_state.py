"""
Persist WhatsApp chat presence (composing / recording) per WhatsApp session (phone).
Used so incoming message batches wait while the customer is still typing.
"""
from bot.db import get_connection, is_postgres
from bot.utils import normalize_text


def set_customer_chat_presence(
    session_id: str,
    bot_type: str,
    composing: bool,
    recording: bool = False,
) -> None:
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type).lower() or None
    blocking = 1 if (composing or recording) else 0

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE customer_chat_presence
            SET bot_type = COALESCE(?, bot_type),
                composing = ?,
                recording = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE session_id = ?
            """,
            (bot_type, 1 if composing else 0, 1 if recording else 0, session_id),
        )
        if cursor.rowcount == 0:
            if is_postgres():
                cursor.execute(
                    """
                    INSERT INTO customer_chat_presence (session_id, bot_type, composing, recording, updated_at)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    RETURNING session_id
                    """,
                    (session_id, bot_type, 1 if composing else 0, 1 if recording else 0),
                )
                cursor.fetchone()
            else:
                cursor.execute(
                    """
                    INSERT INTO customer_chat_presence (session_id, bot_type, composing, recording, updated_at)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    (session_id, bot_type, 1 if composing else 0, 1 if recording else 0),
                )
        conn.commit()


def is_customer_chat_blocking(session_id: str, _bot_type: str = "") -> bool:
    """True while gateway reports composing/recording for this WhatsApp session."""
    session_id = normalize_text(session_id)
    if not session_id:
        return False

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT composing, recording, updated_at
            FROM customer_chat_presence
            WHERE session_id = ?
            """,
            (session_id,),
        )
        row = cursor.fetchone()

    if not row:
        return False

    row_dict = dict(row) if row else {}
    composing = int(row_dict.get("composing") or 0)
    recording = int(row_dict.get("recording") or 0)
    if not composing and not recording:
        return False

    # Do not guess that an active typing state has ended. The gateway must send
    # `paused`, or the eventual incoming message will clear the presence state.
    return True
