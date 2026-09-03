from __future__ import annotations

from bot.db import get_connection, is_postgres
from bot.handoff_rules import activate_handoff, get_handoff_state, resolve_handoff
from bot.lead_manager import get_lead_by_session, set_auto_reply_enabled
from bot.utils import normalize_text

QUEUE_TAG_MAP = {
    "abusive": "abused_chat",
    "manual": "needs_manual_review",
    "unclear": "unclear_voice_or_text",
    "dropped": "irrelevant_chat",
}

QUEUE_REASON_MAP = {
    "abusive": "abusive_language",
    "manual": "manual_review",
    "unclear": "unclear_message",
    "dropped": "irrelevant_chat",
}

QUEUE_SEVERITY_MAP = {
    "handoff": "high",
    "abusive": "high",
    "manual": "medium",
    "unclear": "medium",
    "dropped": "low",
}

ALLOWED_QUEUE_TYPES = {"handoff", *QUEUE_TAG_MAP.keys()}


def _resolved_at_floor_sql() -> str:
    if is_postgres():
        return "TIMESTAMP '1970-01-01 00:00:00'"
    return "'1970-01-01 00:00:00'"


def normalize_queue_type(value: str | None) -> str | None:
    text = normalize_text(value or "").lower()
    aliases = {
        "handoffs": "handoff",
        "handoff": "handoff",
        "abusive": "abusive",
        "manual": "manual",
        "unclear": "unclear",
        "dropped": "dropped",
    }
    return aliases.get(text)


def _parse_int(value, default):
    try:
        return int(value)
    except Exception:
        return default


def _upsert_review_state(session_id: str, queue_type: str, **updates):
    queue_type = normalize_queue_type(queue_type)
    if queue_type not in ALLOWED_QUEUE_TYPES:
        raise ValueError("Invalid review queue type")

    status = normalize_text(updates.get("status") or "open").lower() or "open"
    assigned_to = normalize_text(updates.get("assigned_to") or "")
    resolved = bool(updates.get("resolved", False))

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO review_queue_state (
                session_id,
                queue_type,
                status,
                assigned_to,
                resolved_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id, queue_type) DO UPDATE SET
                status = excluded.status,
                assigned_to = CASE
                    WHEN excluded.assigned_to <> '' THEN excluded.assigned_to
                    ELSE review_queue_state.assigned_to
                END,
                resolved_at = excluded.resolved_at,
                updated_at = CURRENT_TIMESTAMP
        """,
            (
                session_id,
                queue_type,
                status,
                assigned_to,
                None,
            ),
        )

        if resolved:
            cursor.execute(
                """
                UPDATE review_queue_state
                SET status = 'resolved',
                    resolved_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE session_id = ? AND queue_type = ?
                """,
                (session_id, queue_type),
            )
        elif assigned_to:
            cursor.execute(
                """
                UPDATE review_queue_state
                SET assigned_to = ?,
                    status = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE session_id = ? AND queue_type = ?
                """,
                (assigned_to, status, session_id, queue_type),
            )

        conn.commit()


def add_review_note(session_id: str, note: str, queue_type: str | None = None):
    note = normalize_text(note)
    if not note:
        raise ValueError("note is required")

    queue_type = normalize_queue_type(queue_type)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO review_notes (session_id, queue_type, note)
            VALUES (?, ?, ?)
            """,
            (session_id, queue_type, note),
        )
        conn.commit()

    return {
        "session_id": session_id,
        "queue_type": queue_type,
        "note": note,
    }


def _fetch_tag_queue(queue_type: str, page: int = 1, limit: int = 25):
    tag_name = QUEUE_TAG_MAP[queue_type]
    page = max(_parse_int(page, 1), 1)
    limit = max(min(_parse_int(limit, 25), 100), 1)
    offset = (page - 1) * limit

    resolved_floor = _resolved_at_floor_sql()
    visibility_sql = """
        (
            qs.status IS NULL
            OR qs.status != 'resolved'
            OR COALESCE(lt.updated_at, lt.created_at) > COALESCE(qs.resolved_at, {resolved_floor})
        )
    """.format(resolved_floor=resolved_floor)

    base_sql = f"""
        FROM lead_tags lt
        INNER JOIN leads l
            ON l.session_id = lt.session_id
        LEFT JOIN review_queue_state qs
            ON qs.session_id = lt.session_id
           AND qs.queue_type = ?
        WHERE lt.tag_name = ?
          AND {visibility_sql}
    """
    params = [queue_type, tag_name]

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) AS total {base_sql}", params)
        total = int(cursor.fetchone()["total"])

        cursor.execute(
            f"""
            SELECT
                l.session_id,
                l.bot_type,
                COALESCE(qs.status, 'open') AS status,
                COALESCE(NULLIF(lt.note, ''), ?) AS reason,
                ? AS severity,
                l.last_user_message,
                l.last_bot_reply,
                qs.assigned_to,
                lt.created_at,
                COALESCE(qs.updated_at, lt.updated_at, lt.created_at) AS updated_at
            {base_sql}
            ORDER BY COALESCE(lt.updated_at, lt.created_at) DESC, l.id DESC
            LIMIT ? OFFSET ?
            """,
            [
                QUEUE_REASON_MAP[queue_type],
                QUEUE_SEVERITY_MAP[queue_type],
                *params,
                limit,
                offset,
            ],
        )
        items = [dict(row) for row in cursor.fetchall()]

    total_pages = (total + limit - 1) // limit if total > 0 else 0
    return {
        "items": items,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1,
        },
    }


def _fetch_handoff_queue(page: int = 1, limit: int = 25):
    page = max(_parse_int(page, 1), 1)
    limit = max(min(_parse_int(limit, 25), 100), 1)
    offset = (page - 1) * limit

    visibility_sql = """
        (
            qs.status IS NULL
            OR qs.status != 'resolved'
            OR qs.resolved_at IS NULL
            OR (hs.updated_at IS NOT NULL AND hs.updated_at > qs.resolved_at)
            OR (hs.activated_at IS NOT NULL AND hs.activated_at > qs.resolved_at)
            OR (hs.created_at IS NOT NULL AND hs.created_at > qs.resolved_at)
        )
    """

    base_sql = f"""
        FROM handoff_sessions hs
        LEFT JOIN leads l
            ON l.session_id = hs.session_id
        LEFT JOIN review_queue_state qs
            ON qs.session_id = hs.session_id
           AND qs.queue_type = 'handoff'
        WHERE hs.is_handoff_active = 1
          AND {visibility_sql}
    """

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) AS total {base_sql}")
        total = int(cursor.fetchone()["total"])

        cursor.execute(
            f"""
            SELECT
                hs.session_id,
                COALESCE(l.bot_type, hs.bot_type) AS bot_type,
                'active' AS status,
                COALESCE(NULLIF(hs.reason, ''), 'Manual review needed') AS reason,
                ? AS severity,
                l.last_user_message,
                l.last_bot_reply,
                qs.assigned_to,
                hs.activated_at AS created_at,
                COALESCE(qs.updated_at, hs.updated_at, hs.activated_at) AS updated_at
            {base_sql}
            ORDER BY COALESCE(hs.updated_at, hs.activated_at, hs.created_at) DESC, hs.id DESC
            LIMIT ? OFFSET ?
            """,
            [QUEUE_SEVERITY_MAP["handoff"], limit, offset],
        )
        items = [dict(row) for row in cursor.fetchall()]

    total_pages = (total + limit - 1) // limit if total > 0 else 0
    return {
        "items": items,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1,
        },
    }


def get_review_queue(queue_type: str, page: int = 1, limit: int = 25):
    queue_type = normalize_queue_type(queue_type)
    if queue_type not in ALLOWED_QUEUE_TYPES:
        raise ValueError("Invalid review queue type")

    if queue_type == "handoff":
        payload = _fetch_handoff_queue(page=page, limit=limit)
    else:
        payload = _fetch_tag_queue(queue_type, page=page, limit=limit)

    payload["queue_type"] = queue_type
    return payload


def get_active_review_queue_types(session_id: str):
    active = []
    handoff_state = get_handoff_state(session_id)
    if handoff_state and handoff_state.get("is_handoff_active") == 1:
        active.append("handoff")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT tag_name
            FROM lead_tags
            WHERE session_id = ?
            """,
            (session_id,),
        )
        tag_names = {row["tag_name"] for row in cursor.fetchall()}

    for queue_type, tag_name in QUEUE_TAG_MAP.items():
        if tag_name in tag_names:
            active.append(queue_type)

    return sorted(set(active))


def assign_review_to_human(session_id: str, assigned_to: str, queue_type: str | None = None):
    lead = get_lead_by_session(session_id)
    if not lead:
        raise LookupError("Lead not found")

    assigned_to = normalize_text(assigned_to)
    if not assigned_to:
        raise ValueError("assigned_to is required")

    normalized_queue = normalize_queue_type(queue_type)
    target_queue_types = [normalized_queue] if normalized_queue else get_active_review_queue_types(session_id)
    if not target_queue_types:
        target_queue_types = ["handoff"]

    activate_handoff(
        session_id,
        lead.get("bot_type") or "sales",
        "Assigned to human review",
        assigned_to=assigned_to,
        trigger_category="manual_review",
        trigger_message=lead.get("last_user_message") or "",
        triggered_from_stage=lead.get("sales_stage") or "",
        lead_score_at_handoff=lead.get("lead_score") or 0,
        suggested_package=lead.get("suggested_package") or "",
        last_objection=lead.get("last_objection") or "",
        next_best_action=lead.get("next_best_action") or "",
    )
    set_auto_reply_enabled(session_id, 0)

    target_queue_types = sorted(set([*target_queue_types, "handoff"]))
    for item in target_queue_types:
        _upsert_review_state(
            session_id,
            item,
            status="open",
            assigned_to=assigned_to,
            resolved=False,
        )

    return {
        "session_id": session_id,
        "assigned_to": assigned_to,
        "queue_types": target_queue_types,
        "auto_reply_enabled": 0,
        "handoff": get_handoff_state(session_id),
        "lead": get_lead_by_session(session_id),
    }


def resolve_review_item(session_id: str, note: str = "", queue_type: str | None = None):
    lead = get_lead_by_session(session_id)
    if not lead:
        raise LookupError("Lead not found")

    normalized_queue = normalize_queue_type(queue_type)
    target_queue_types = [normalized_queue] if normalized_queue else get_active_review_queue_types(session_id)
    if not target_queue_types:
        raise LookupError("No active review item found for this session")

    if note:
        add_review_note(session_id, note, normalized_queue)

    if "handoff" in target_queue_types:
        resolve_handoff(session_id)

    for item in target_queue_types:
        _upsert_review_state(
            session_id,
            item,
            status="resolved",
            resolved=True,
        )

    return {
        "session_id": session_id,
        "queue_types": target_queue_types,
        "handoff": get_handoff_state(session_id),
    }
