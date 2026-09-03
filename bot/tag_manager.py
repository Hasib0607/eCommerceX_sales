from bot.db import get_connection
from bot.utils import normalize_text
from datetime import datetime, timedelta


def create_tag(name: str, description: str = ""):
    """
    Create a tag if it does not already exist.
    """
    name = normalize_text(name).lower()
    description = normalize_text(description)

    if not name:
        raise ValueError("Tag name is required")

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO tags (name, description)
            VALUES (?, ?)
            ON CONFLICT(name) DO NOTHING
        """, (name, description))

        conn.commit()

        cursor.execute("""
            SELECT id, name, description, created_at
            FROM tags
            WHERE name = ?
        """, (name,))

        row = cursor.fetchone()

    return dict(row) if row else None


def record_tag_feedback(
    session_id: str,
    tag_name: str,
    action: str,
    source: str,
    note: str = "",
):
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO tag_feedback (session_id, tag_name, action, source, note)
            VALUES (?, ?, ?, ?, ?)
        """, (session_id, tag_name, action, source, normalize_text(note)))

        conn.commit()


def get_all_tags():
    """
    Return all tags.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, name, description, created_at
            FROM tags
            ORDER BY name ASC
        """)

        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def assign_tag_to_lead(
    session_id: str,
    tag_name: str,
    source: str = "manual",
    confidence: float = 1.0,
    note: str = "",
):
    """
    Assign a tag to a lead.
    Creates the tag automatically if it doesn't exist.
    """
    tag_name = normalize_text(tag_name).lower()

    if not tag_name:
        raise ValueError("Tag name is required")

    create_tag(tag_name)

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO lead_tags (session_id, tag_name, source, confidence, note, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id, tag_name) DO UPDATE SET
                source = excluded.source,
                confidence = excluded.confidence,
                note = excluded.note,
                updated_at = CURRENT_TIMESTAMP
        """, (session_id, tag_name, source, confidence, normalize_text(note)))

        conn.commit()

    record_tag_feedback(
        session_id=session_id,
        tag_name=tag_name,
        action="assign",
        source=source,
        note=note,
    )

    return True


def remove_tag_from_lead(session_id: str, tag_name: str, source: str = "manual") -> bool:
    """
    Remove a tag from a lead.
    """
    tag_name = normalize_text(tag_name).lower()

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM lead_tags
            WHERE session_id = ? AND tag_name = ?
        """, (session_id, tag_name))

        conn.commit()
        removed = cursor.rowcount > 0

    if removed:
        record_tag_feedback(
            session_id=session_id,
            tag_name=tag_name,
            action="remove",
            source=source,
            note="Tag removed",
        )

    return removed


def get_tags_for_lead(session_id: str):
    """
    Return tags assigned to one lead.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT tag_name
            FROM lead_tags
            WHERE session_id = ?
            ORDER BY tag_name ASC
        """, (session_id,))

        rows = cursor.fetchall()

    return [row["tag_name"] for row in rows]


def get_tags_map_for_leads(session_ids):
    session_ids = [sid for sid in session_ids if sid]

    if not session_ids:
        return {}

    placeholders = ",".join(["?"] * len(session_ids))

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute(f"""
            SELECT session_id, tag_name
            FROM lead_tags
            WHERE session_id IN ({placeholders})
            ORDER BY session_id ASC, tag_name ASC
        """, session_ids)

        rows = cursor.fetchall()

    result = {session_id: [] for session_id in session_ids}
    for row in rows:
        result.setdefault(row["session_id"], []).append(row["tag_name"])

    return result


def get_tag_rows_for_lead(session_id: str):
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT tag_name, source, confidence, note, created_at, updated_at
            FROM lead_tags
            WHERE session_id = ?
            ORDER BY tag_name ASC
        """, (session_id,))

        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def get_manual_tags_for_lead(session_id: str):
    return [
        row["tag_name"]
        for row in get_tag_rows_for_lead(session_id)
        if row.get("source") == "manual"
    ]


def get_manual_tag_feedback_map(session_id: str):
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT tag_name, action, created_at
            FROM tag_feedback
            WHERE session_id = ? AND source = 'manual'
            ORDER BY id ASC
        """, (session_id,))

        rows = cursor.fetchall()

    feedback_map = {}
    for row in rows:
        feedback_map[row["tag_name"]] = {
            "action": row["action"],
            "created_at": row["created_at"],
        }

    return feedback_map


def was_tag_recently_removed_manually(
    session_id: str,
    tag_name: str,
    within_minutes: int = 120,
) -> bool:
    feedback_map = get_manual_tag_feedback_map(session_id)
    item = feedback_map.get(normalize_text(tag_name).lower())
    if not item or item.get("action") != "remove":
        return False

    created_at = item.get("created_at") or ""
    try:
        removed_at = datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return False

    return removed_at >= datetime.now() - timedelta(minutes=max(int(within_minutes or 0), 1))


def remove_auto_tags_from_lead(session_id: str):
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM lead_tags
            WHERE session_id = ? AND source = 'auto'
        """, (session_id,))

        conn.commit()
        return cursor.rowcount


def get_leads_by_tag(tag_name: str):
    """
    Return leads that have a specific tag.
    """
    tag_name = normalize_text(tag_name).lower()

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                l.id,
                l.session_id,
                l.bot_type,
                l.status,
                l.first_seen,
                l.last_seen,
                l.last_user_message,
                l.last_bot_reply,
                l.follow_up_required
            FROM leads l
            INNER JOIN lead_tags lt
                ON l.session_id = lt.session_id
            WHERE lt.tag_name = ?
            ORDER BY l.last_seen DESC
        """, (tag_name,))

        rows = cursor.fetchall()

    return [dict(row) for row in rows]
