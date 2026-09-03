from datetime import datetime, timedelta, timezone

from bot.config import MANUAL_TAKEOVER_HOURS
from bot.db import get_connection
from bot.utils import normalize_text


def _db_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")


def activate_manual_takeover(
    session_id: str,
    bot_type: str,
    message_id: str = "",
    message_text: str = "",
) -> dict:
    """Pause bot replies until two hours after the latest host message."""
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type).lower() or "sales"
    if not session_id:
        raise ValueError("session_id is required")

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=max(0.0, MANUAL_TAKEOVER_HOURS))
    now_text = _db_timestamp(now)
    expires_text = _db_timestamp(expires_at)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO manual_takeovers (
                session_id, bot_type, is_active,
                last_manual_message_id, last_manual_message_text,
                last_manual_message_at, last_customer_message_at,
                expires_at, released_at, updated_at
            )
            VALUES (?, ?, 1, ?, ?, ?, NULL, ?, NULL, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id) DO UPDATE SET
                bot_type = excluded.bot_type,
                is_active = 1,
                last_manual_message_id = excluded.last_manual_message_id,
                last_manual_message_text = excluded.last_manual_message_text,
                last_manual_message_at = excluded.last_manual_message_at,
                last_customer_message_at = NULL,
                expires_at = excluded.expires_at,
                released_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                session_id,
                bot_type,
                normalize_text(message_id) or None,
                normalize_text(message_text) or None,
                now_text,
                expires_text,
            ),
        )
        cursor.execute(
            """
            UPDATE leads
            SET last_bot_reply = ?,
                last_seen = CURRENT_TIMESTAMP
            WHERE session_id = ?
            """,
            (normalize_text(message_text) or "[Manual outbound reply]", session_id),
        )
        conn.commit()

    return {
        "session_id": session_id,
        "bot_type": bot_type,
        "is_active": True,
        "last_manual_message_at": now_text,
        "expires_at": expires_text,
    }


def get_manual_takeover_state(session_id: str) -> dict | None:
    session_id = normalize_text(session_id)
    if not session_id:
        return None

    now_text = _db_timestamp(datetime.now(timezone.utc))
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE manual_takeovers
            SET is_active = 0,
                released_at = COALESCE(released_at, CURRENT_TIMESTAMP),
                updated_at = CURRENT_TIMESTAMP
            WHERE session_id = ?
              AND is_active = 1
              AND expires_at <= ?
            """,
            (session_id, now_text),
        )
        cursor.execute(
            """
            SELECT session_id, bot_type, is_active,
                   last_manual_message_id, last_manual_message_text,
                   last_manual_message_at, last_customer_message_at,
                   expires_at, released_at,
                   created_at, updated_at
            FROM manual_takeovers
            WHERE session_id = ?
            """,
            (session_id,),
        )
        row = cursor.fetchone()
        conn.commit()

    if not row:
        return None
    state = dict(row)
    state["is_active"] = bool(state.get("is_active"))
    return state


def is_manual_takeover_active(session_id: str) -> bool:
    state = get_manual_takeover_state(session_id)
    return bool(state and state.get("is_active"))


def note_customer_message_during_takeover(session_id: str) -> dict | None:
    """Give the host a fresh two-hour response window after each customer message."""
    state = get_manual_takeover_state(session_id)
    if not state or not state.get("is_active"):
        return None

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=max(0.0, MANUAL_TAKEOVER_HOURS))
    now_text = _db_timestamp(now)
    expires_text = _db_timestamp(expires_at)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE manual_takeovers
            SET last_customer_message_at = ?,
                expires_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE session_id = ? AND is_active = 1
            """,
            (now_text, expires_text, normalize_text(session_id)),
        )
        conn.commit()

    state["last_customer_message_at"] = now_text
    state["expires_at"] = expires_text
    return state


def release_manual_takeover(session_id: str) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE manual_takeovers
            SET is_active = 0,
                released_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE session_id = ? AND is_active = 1
            """,
            (normalize_text(session_id),),
        )
        conn.commit()
        return cursor.rowcount > 0


def release_expired_manual_takeovers() -> int:
    now_text = _db_timestamp(datetime.now(timezone.utc))
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE manual_takeovers
            SET is_active = 0,
                released_at = COALESCE(released_at, CURRENT_TIMESTAMP),
                updated_at = CURRENT_TIMESTAMP
            WHERE is_active = 1 AND expires_at <= ?
            """,
            (now_text,),
        )
        conn.commit()
        return int(cursor.rowcount or 0)
