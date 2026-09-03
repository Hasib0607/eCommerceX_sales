import json

from bot.db import get_connection


def emit_realtime_event(event: str, session_id: str | None = None, data: dict | None = None) -> int:
    payload = json.dumps(data or {}, ensure_ascii=False, default=str)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO realtime_events (
                event_name,
                session_id,
                payload
            )
            VALUES (?, ?, ?)
        """, (event, session_id, payload))

        conn.commit()
        return int(cursor.lastrowid)


def get_realtime_events(after_id: int = 0, limit: int = 50):
    after_id = max(int(after_id or 0), 0)
    limit = max(min(int(limit or 50), 200), 1)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                id,
                event_name,
                session_id,
                payload,
                created_at
            FROM realtime_events
            WHERE id > ?
            ORDER BY id ASC
            LIMIT ?
        """, (after_id, limit))

        rows = cursor.fetchall()

    events = []
    next_cursor = after_id

    for row in rows:
        payload = row["payload"] or "{}"

        try:
            data = json.loads(payload)
        except Exception:
            data = {}

        event = {
            "id": int(row["id"]),
            "event": row["event_name"],
            "timestamp": row["created_at"],
            "session_id": row["session_id"],
            "data": data,
        }
        events.append(event)
        next_cursor = event["id"]

    return {
        "events": events,
        "next_cursor": next_cursor,
    }
