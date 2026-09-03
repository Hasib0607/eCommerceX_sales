import time
from datetime import datetime, timedelta

from bot.config import (
    INCOMING_BUFFER_DEBOUNCE_SECONDS,
    INCOMING_BUFFER_INITIAL_WAIT_SECONDS,
    INCOMING_BUFFER_MAX_WAIT_SECONDS,
    INCOMING_BUFFER_TYPING_AWARE,
    INCOMING_BUFFER_WAIT_SECONDS,
)
from bot.customer_typing_state import is_customer_chat_blocking
from bot.db import get_connection
from bot.utils import normalize_text


def _parse_sql_datetime(value: str):
    if not value:
        return None

    text = str(value).strip()
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            return datetime.strptime(text, pattern)
        except Exception:
            continue
    return None


def queue_incoming_message(session_id: str, bot_type: str, content: str):
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type).lower()
    content = normalize_text(content)

    if not session_id or not bot_type or not content:
        raise ValueError("session_id, bot_type and content are required")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO incoming_message_buffer (
                session_id,
                bot_type,
                content,
                status
            )
            VALUES (?, ?, ?, 'pending')
        """, (session_id, bot_type, content))
        conn.commit()
        return cursor.lastrowid


def get_pending_buffer_summary(session_id: str, bot_type: str) -> dict | None:
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type).lower()
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*) AS cnt, MIN(created_at) AS earliest, MAX(created_at) AS latest
            FROM incoming_message_buffer
            WHERE session_id = ?
              AND bot_type = ?
              AND status = 'pending'
            """,
            (session_id, bot_type),
        )
        row = cursor.fetchone()
    if not row or int(row["cnt"] or 0) <= 0:
        return None
    return {
        "count": int(row["cnt"]),
        "earliest": row["earliest"],
        "latest": row["latest"],
    }


def get_due_incoming_batches(
    wait_seconds: int | None = None,
    limit: int = 20,
    *,
    typing_aware: bool | None = None,
    debounce_seconds: float | None = None,
    max_wait_seconds: float | None = None,
):
    """
    Pending batches ready to process.
    - typing_aware (default from config): wait while customer composing/recording; flush after debounce quiet or max_wait.
    - else: classic fixed window from latest fragment (wait_seconds default INCOMING_BUFFER_WAIT_SECONDS).
    """
    if typing_aware is None:
        typing_aware = INCOMING_BUFFER_TYPING_AWARE
    if wait_seconds is None:
        wait_seconds = int(INCOMING_BUFFER_WAIT_SECONDS)
    if debounce_seconds is None:
        debounce_seconds = float(INCOMING_BUFFER_DEBOUNCE_SECONDS)
    if max_wait_seconds is None:
        max_wait_seconds = float(INCOMING_BUFFER_MAX_WAIT_SECONDS)
    initial_wait = float(INCOMING_BUFFER_INITIAL_WAIT_SECONDS)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                session_id,
                bot_type,
                MIN(created_at) AS earliest_created_at,
                MAX(created_at) AS latest_created_at,
                COUNT(*) AS item_count
            FROM incoming_message_buffer
            WHERE status = 'pending'
            GROUP BY session_id, bot_type
            ORDER BY MAX(created_at) ASC
            LIMIT ?
            """,
            (limit,),
        )
        rows = cursor.fetchall()

    now = datetime.utcnow()
    due_batches = []
    for row in rows:
        session_id = row["session_id"]
        bot_type = row["bot_type"]
        if typing_aware and is_customer_chat_blocking(session_id, bot_type):
            continue

        latest_created_at = _parse_sql_datetime(row["latest_created_at"])
        earliest_created_at = _parse_sql_datetime(row["earliest_created_at"])
        if not latest_created_at or not earliest_created_at:
            continue

        if typing_aware:
            age_latest = (now - latest_created_at).total_seconds()
            age_earliest = (now - earliest_created_at).total_seconds()
            quiet_need = max(float(initial_wait), float(debounce_seconds))
            if age_earliest >= float(max_wait_seconds):
                due_batches.append(
                    {
                        "session_id": session_id,
                        "bot_type": bot_type,
                        "latest_created_at": row["latest_created_at"],
                        "item_count": int(row["item_count"] or 0),
                    }
                )
            elif age_latest >= quiet_need:
                due_batches.append(
                    {
                        "session_id": session_id,
                        "bot_type": bot_type,
                        "latest_created_at": row["latest_created_at"],
                        "item_count": int(row["item_count"] or 0),
                    }
                )
        else:
            ws = max(0, int(wait_seconds))
            if latest_created_at <= now - timedelta(seconds=ws):
                due_batches.append(
                    {
                        "session_id": session_id,
                        "bot_type": bot_type,
                        "latest_created_at": row["latest_created_at"],
                        "item_count": int(row["item_count"] or 0),
                    }
                )

    return due_batches


def wait_for_incoming_buffer_ready(
    session_id: str,
    bot_type: str,
    *,
    debounce_seconds: float | None = None,
    max_wait_seconds: float | None = None,
    initial_wait_seconds: float | None = None,
    tick_seconds: float = 0.45,
) -> None:
    """
    Block until we may reply (typing-aware).

    Rules:
    1) **Never** proceed while gateway reports customer composing/recording (checked
       first every tick, and again right before returning).
    2) After the **latest** buffered fragment, wait at least max(initial_wait_seconds,
       debounce_seconds) of quiet time — so every new message resets this window
       (6s+ typing observation from last activity, then combine all pending rows).
    3) If the first fragment is very old, max_wait_seconds still forces a flush so
       the batch cannot stall forever.
    """
    if debounce_seconds is None:
        debounce_seconds = float(INCOMING_BUFFER_DEBOUNCE_SECONDS)
    if max_wait_seconds is None:
        max_wait_seconds = float(INCOMING_BUFFER_MAX_WAIT_SECONDS)
    if initial_wait_seconds is None:
        initial_wait_seconds = float(INCOMING_BUFFER_INITIAL_WAIT_SECONDS)

    quiet_need = max(float(initial_wait_seconds), float(debounce_seconds))

    # Thread safety valve (normal paths exit via debounce / empty buffer long before this).
    absolute_deadline = time.monotonic() + max(360.0, float(max_wait_seconds) * 3)

    while time.monotonic() < absolute_deadline:
        summary = get_pending_buffer_summary(session_id, bot_type)
        if not summary:
            return

        if is_customer_chat_blocking(session_id, bot_type):
            time.sleep(tick_seconds)
            continue

        now = datetime.utcnow()
        latest = _parse_sql_datetime(summary.get("latest"))
        earliest = _parse_sql_datetime(summary.get("earliest"))
        if not latest or not earliest:
            return

        age_latest = (now - latest).total_seconds()
        age_earliest = (now - earliest).total_seconds()

        if age_latest < quiet_need:
            time.sleep(tick_seconds)
            continue

        if age_earliest >= float(max_wait_seconds):
            if not is_customer_chat_blocking(session_id, bot_type):
                return
            time.sleep(tick_seconds)
            continue

        if is_customer_chat_blocking(session_id, bot_type):
            time.sleep(tick_seconds)
            continue

        return

    # Rare: hit absolute_deadline while still in quiet window or typing — bounded tail.
    extra_until = time.monotonic() + 120.0
    while time.monotonic() < extra_until:
        summary = get_pending_buffer_summary(session_id, bot_type)
        if not summary:
            return
        if is_customer_chat_blocking(session_id, bot_type):
            time.sleep(tick_seconds)
            continue
        now = datetime.utcnow()
        latest = _parse_sql_datetime(summary.get("latest"))
        earliest = _parse_sql_datetime(summary.get("earliest"))
        if not latest or not earliest:
            return
        age_latest = (now - latest).total_seconds()
        if age_latest < quiet_need:
            time.sleep(tick_seconds)
            continue
        if is_customer_chat_blocking(session_id, bot_type):
            time.sleep(tick_seconds)
            continue
        return


def claim_incoming_batch(session_id: str, bot_type: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, content, created_at
            FROM incoming_message_buffer
            WHERE session_id = ?
              AND bot_type = ?
              AND status = 'pending'
            ORDER BY id ASC
        """, (session_id, bot_type))
        rows = cursor.fetchall()

        ids = [int(row["id"]) for row in rows]
        if ids:
            cursor.execute(f"""
                UPDATE incoming_message_buffer
                SET status = 'processing'
                WHERE id IN ({",".join("?" for _ in ids)})
            """, ids)
            conn.commit()

    return [dict(row) for row in rows]


def mark_incoming_batch_processed(ids: list[int]):
    normalized_ids = [int(item) for item in ids if item]
    if not normalized_ids:
        return

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"""
            DELETE FROM incoming_message_buffer
            WHERE id IN ({",".join("?" for _ in normalized_ids)})
        """, normalized_ids)
        conn.commit()


def release_incoming_batch(ids: list[int]):
    normalized_ids = [int(item) for item in ids if item]
    if not normalized_ids:
        return

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"""
            UPDATE incoming_message_buffer
            SET status = 'pending'
            WHERE id IN ({",".join("?" for _ in normalized_ids)})
        """, normalized_ids)
        conn.commit()


def clear_incoming_buffer(session_id: str, bot_type: str, statuses: tuple[str, ...] = ("pending", "processing")) -> int:
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type).lower()
    normalized_statuses = tuple(
        normalize_text(item).lower() for item in (statuses or ()) if normalize_text(item)
    )
    if not session_id or not bot_type or not normalized_statuses:
        return 0

    with get_connection() as conn:
        cursor = conn.cursor()
        placeholders = ",".join("?" for _ in normalized_statuses)
        cursor.execute(
            f"""
            DELETE FROM incoming_message_buffer
            WHERE session_id = ?
              AND bot_type = ?
              AND status IN ({placeholders})
            """,
            (session_id, bot_type, *normalized_statuses),
        )
        deleted = cursor.rowcount or 0
        conn.commit()
    return int(deleted)


def merge_buffered_messages(rows: list[dict]) -> str:
    parts = [normalize_text(row.get("content") or "") for row in rows]
    return " ".join(part for part in parts if part).strip()


def iter_sessions_with_pending_incoming_buffer(limit: int = 50) -> list[tuple[str, str]]:
    """Distinct (session_id, bot_type) pairs that still have pending buffer rows."""
    limit = max(1, int(limit))
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT session_id, bot_type
            FROM incoming_message_buffer
            WHERE status = 'pending'
            LIMIT ?
            """,
            (limit,),
        )
        rows = cursor.fetchall()
    out: list[tuple[str, str]] = []
    for row in rows:
        sid = normalize_text((row["session_id"] if row and "session_id" in row.keys() else "") or "")
        bt = normalize_text((row["bot_type"] if row and "bot_type" in row.keys() else "") or "").lower()
        if sid and bt:
            out.append((sid, bt))
    return out
