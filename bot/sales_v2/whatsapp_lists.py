from bot.db import get_connection
from bot.sales_v2.customer_tracker import refresh_customer_tracking
from bot.utils import normalize_text
from bot.whatsapp_gateway_webhook import jid_to_session_id


LIST_UPDATED_EVENT = "whatsapp.list_updated"
LIST_MEMBERSHIP_UPDATED_EVENT = "whatsapp.list_membership_updated"
SUPPORTED_LIST_EVENTS = {LIST_UPDATED_EVENT, LIST_MEMBERSHIP_UPDATED_EVENT}


def is_whatsapp_list_event(payload: dict) -> bool:
    return normalize_text(payload.get("event") or "").lower() in SUPPORTED_LIST_EVENTS


def _log_tracking_event(
    *,
    event_type: str,
    action: str = "",
    external_list_id: str = "",
    list_name: str = "",
    chat_id: str = "",
    session_id: str = "",
    result_summary: str = "",
) -> None:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO sales_v2_tracking_events (
                event_type, action, external_list_id, list_name,
                chat_id, session_id, result_summary
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                normalize_text(event_type),
                normalize_text(action) or None,
                normalize_text(external_list_id) or None,
                normalize_text(list_name) or None,
                normalize_text(chat_id) or None,
                normalize_text(session_id) or None,
                normalize_text(result_summary) or None,
            ),
        )
        conn.commit()


def _resolve_session_id(chat_id: str) -> str:
    normalized_chat_id = normalize_text(chat_id)
    if not normalized_chat_id:
        return ""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT session_id
            FROM leads
            WHERE session_id = ?
               OR whatsapp_remote_jid = ?
               OR whatsapp_remote_jid_alt = ?
               OR whatsapp_sender_jid = ?
               OR whatsapp_reply_to_jid = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (normalized_chat_id,) * 5,
        )
        row = cursor.fetchone()
    if row and row["session_id"]:
        return normalize_text(row["session_id"])
    return normalize_text(jid_to_session_id(normalized_chat_id))


def _upsert_list(list_data: dict, deleted: bool = False) -> dict:
    external_list_id = normalize_text(list_data.get("id") or "")
    name = normalize_text(list_data.get("name") or "")
    if not external_list_id:
        raise ValueError("list.id is required")
    if not name:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM whatsapp_chat_lists WHERE external_list_id = ?",
                (external_list_id,),
            )
            row = cursor.fetchone()
            name = normalize_text(row["name"] if row else "")
    if not name:
        name = f"List {external_list_id}"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO whatsapp_chat_lists (
                external_list_id, name, normalized_name, color,
                predefined_id, deleted, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(external_list_id) DO UPDATE SET
                name = excluded.name,
                normalized_name = excluded.normalized_name,
                color = excluded.color,
                predefined_id = excluded.predefined_id,
                deleted = excluded.deleted,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                external_list_id,
                name,
                name.lower(),
                list_data.get("color"),
                normalize_text(str(list_data.get("predefinedId") or "")) or None,
                int(bool(deleted or list_data.get("deleted"))),
            ),
        )
        conn.commit()
    return {"id": external_list_id, "name": name, "deleted": bool(deleted)}


def _affected_sessions_for_list(external_list_id: str) -> list[str]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT session_id
            FROM whatsapp_list_memberships
            WHERE external_list_id = ? AND session_id IS NOT NULL
            """,
            (external_list_id,),
        )
        return [normalize_text(row["session_id"]) for row in cursor.fetchall() if row["session_id"]]


def _handle_list_update(payload: dict) -> dict:
    action = normalize_text(payload.get("action") or "upsert").lower()
    if action not in {"upsert", "delete"}:
        raise ValueError("Invalid list action")
    list_item = _upsert_list(payload.get("list") or {}, deleted=action == "delete")
    affected_sessions = _affected_sessions_for_list(list_item["id"])
    if action == "delete":
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE whatsapp_list_memberships
                SET active = 0, updated_at = CURRENT_TIMESTAMP
                WHERE external_list_id = ?
                """,
                (list_item["id"],),
            )
            conn.commit()
    for session_id in affected_sessions:
        refresh_customer_tracking(session_id)
    result = {
        "event": LIST_UPDATED_EVENT,
        "action": action,
        "list": list_item,
        "reclassified_sessions": affected_sessions,
    }
    _log_tracking_event(
        event_type=LIST_UPDATED_EVENT,
        action=action,
        external_list_id=list_item["id"],
        list_name=list_item["name"],
        result_summary=f"reclassified={len(affected_sessions)}",
    )
    return result


def _handle_membership_update(payload: dict) -> dict:
    action = normalize_text(payload.get("action") or "").lower()
    if action not in {"add", "remove"}:
        raise ValueError("Invalid membership action")

    list_data = payload.get("list") or {}
    external_list_id = normalize_text(list_data.get("id") or "")
    if not external_list_id:
        raise ValueError("list.id is required")
    if action == "add":
        list_item = _upsert_list(list_data, deleted=False)
    else:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT external_list_id, name, deleted
                FROM whatsapp_chat_lists
                WHERE external_list_id = ?
                """,
                (external_list_id,),
            )
            existing_list = cursor.fetchone()
        list_item = (
            {
                "id": existing_list["external_list_id"],
                "name": existing_list["name"],
                "deleted": bool(existing_list["deleted"]),
            }
            if existing_list
            else _upsert_list(list_data, deleted=False)
        )
    association = payload.get("association") or {}
    chat_id = normalize_text(association.get("chatId") or "")
    association_type = normalize_text(association.get("type") or "label_jid")
    if not chat_id:
        raise ValueError("association.chatId is required")
    session_id = _resolve_session_id(chat_id)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO whatsapp_list_memberships (
                external_list_id, chat_id, session_id, association_type,
                active, updated_at
            )
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(external_list_id, chat_id) DO UPDATE SET
                session_id = COALESCE(excluded.session_id, whatsapp_list_memberships.session_id),
                association_type = excluded.association_type,
                active = excluded.active,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                list_item["id"],
                chat_id,
                session_id or None,
                association_type,
                1 if action == "add" else 0,
            ),
        )
        conn.commit()

    state = refresh_customer_tracking(session_id) if session_id else {}
    result = {
        "event": LIST_MEMBERSHIP_UPDATED_EVENT,
        "action": action,
        "list": list_item,
        "chat_id": chat_id,
        "session_id": session_id or None,
        "customer_state": state or None,
    }
    _log_tracking_event(
        event_type=LIST_MEMBERSHIP_UPDATED_EVENT,
        action=action,
        external_list_id=list_item["id"],
        list_name=list_item["name"],
        chat_id=chat_id,
        session_id=session_id,
        result_summary=(
            f"user_type={state.get('user_type')};payment_state={state.get('payment_state')}"
            if state
            else "unresolved_session"
        ),
    )
    return result


def handle_whatsapp_list_event(payload: dict) -> dict:
    event = normalize_text(payload.get("event") or "").lower()
    if event == LIST_UPDATED_EVENT:
        return _handle_list_update(payload)
    if event == LIST_MEMBERSHIP_UPDATED_EVENT:
        return _handle_membership_update(payload)
    raise ValueError("Unsupported WhatsApp list event")


def sync_whatsapp_list_snapshot(data: dict) -> dict:
    """Replace current active WhatsApp list memberships from a gateway snapshot."""
    lists = data.get("lists") if isinstance(data.get("lists"), list) else []
    memberships = (
        data.get("memberships")
        if isinstance(data.get("memberships"), list)
        else data.get("associations")
        if isinstance(data.get("associations"), list)
        else []
    )

    upserted_lists = 0
    for item in lists:
        if not isinstance(item, dict):
            continue
        _upsert_list(item, deleted=bool(item.get("deleted")))
        upserted_lists += 1

    affected_sessions: set[str] = set()
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE whatsapp_list_memberships SET active = 0, updated_at = CURRENT_TIMESTAMP")
        conn.commit()

    upserted_memberships = 0
    unresolved_memberships = 0
    for item in memberships:
        if not isinstance(item, dict):
            continue
        list_data = item.get("list") if isinstance(item.get("list"), dict) else {}
        list_id = normalize_text(
            item.get("listId")
            or item.get("list_id")
            or list_data.get("id")
            or ""
        )
        chat_id = normalize_text(
            item.get("chatId")
            or item.get("chat_id")
            or (item.get("association") or {}).get("chatId")
            or ""
        )
        if not list_id or not chat_id:
            unresolved_memberships += 1
            continue
        if not list_data:
            list_data = {"id": list_id, "name": item.get("listName") or item.get("list_name") or ""}
        if list_data:
            _upsert_list(list_data, deleted=False)
        session_id = _resolve_session_id(chat_id)
        if session_id:
            affected_sessions.add(session_id)
        else:
            unresolved_memberships += 1
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO whatsapp_list_memberships (
                    external_list_id, chat_id, session_id, association_type, active, updated_at
                )
                VALUES (?, ?, ?, 'label_jid', 1, CURRENT_TIMESTAMP)
                ON CONFLICT(external_list_id, chat_id) DO UPDATE SET
                    session_id = COALESCE(excluded.session_id, whatsapp_list_memberships.session_id),
                    active = 1,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (list_id, chat_id, session_id or None),
            )
            conn.commit()
            upserted_memberships += 1

    reclassified = []
    for session_id in sorted(affected_sessions):
        state = refresh_customer_tracking(session_id)
        reclassified.append({
            "session_id": session_id,
            "user_type": state.get("user_type"),
            "payment_state": state.get("payment_state"),
        })

    result = {
        "lists_upserted": upserted_lists,
        "memberships_upserted": upserted_memberships,
        "memberships_unresolved": unresolved_memberships,
        "reclassified_count": len(reclassified),
        "reclassified": reclassified,
    }
    _log_tracking_event(
        event_type="whatsapp.list_snapshot_synced",
        action="sync",
        result_summary=(
            f"lists={upserted_lists};memberships={upserted_memberships};"
            f"unresolved={unresolved_memberships};reclassified={len(reclassified)}"
        ),
    )
    return result
