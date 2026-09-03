import json
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from openai import OpenAI

from bot.app_settings import (
    get_whatsapp_paid_list_names,
    get_whatsapp_partial_paid_list_names,
)
from bot.db import get_connection
from bot.config import OPENAI_MODEL, OPENAI_REASONING_EFFORT
from bot.utils import normalize_text


NEW_CUSTOMER_MAX_MESSAGES = 4
SUMMARY_MAX_CHARS = 6000
LOCAL_TIMEZONE = ZoneInfo(os.getenv("BUSINESS_TIMEZONE", "Asia/Dhaka"))


def _name_set(env_key: str, default: str) -> set[str]:
    raw = os.getenv(env_key, default)
    return {
        normalize_text(value).lower()
        for value in raw.split(",")
        if normalize_text(value)
    }


def _settings_name_set(value: str) -> set[str]:
    return {
        normalize_text(item).lower()
        for item in normalize_text(value).split(",")
        if normalize_text(item)
    }


def paid_list_names() -> set[str]:
    return _settings_name_set(
        get_whatsapp_paid_list_names()
        or os.getenv("WHATSAPP_PAID_LIST_NAMES", "Paid")
    )


def partial_paid_list_names() -> set[str]:
    return _settings_name_set(
        get_whatsapp_partial_paid_list_names()
        or os.getenv("WHATSAPP_PARTIAL_PAID_LIST_NAMES", "Partial Paid,Partially Paid")
    )


def _row_dict(row):
    return dict(row) if row else {}


def _json_loads(value, fallback):
    try:
        return json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback


def _has_tracking_activity(status: dict) -> bool:
    return any(
        int(status.get(key) or 0) > 0
        for key in (
            "active_lists",
            "active_memberships",
            "tracked_customers",
            "inbound_events",
        )
    )


def _save_status_snapshot(status: dict) -> None:
    if not _has_tracking_activity(status):
        return

    paid_names_json = json.dumps(status.get("paid_list_names") or [], ensure_ascii=False)
    partial_paid_names_json = json.dumps(status.get("partial_paid_list_names") or [], ensure_ascii=False)
    recent_states_json = json.dumps(status.get("recent_states") or [], ensure_ascii=False, default=str)
    recent_events_json = json.dumps(status.get("recent_events") or [], ensure_ascii=False, default=str)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT active_lists, active_memberships, tracked_customers, inbound_events,
                   paid_list_names, partial_paid_list_names, semantic_summary_enabled,
                   recent_states_json, recent_events_json
            FROM sales_v2_tracking_status_snapshots
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        )
        latest = _row_dict(cursor.fetchone())
        if latest and (
            int(latest.get("active_lists") or 0) == int(status.get("active_lists") or 0)
            and int(latest.get("active_memberships") or 0) == int(status.get("active_memberships") or 0)
            and int(latest.get("tracked_customers") or 0) == int(status.get("tracked_customers") or 0)
            and int(latest.get("inbound_events") or 0) == int(status.get("inbound_events") or 0)
            and (latest.get("paid_list_names") or "") == paid_names_json
            and (latest.get("partial_paid_list_names") or "") == partial_paid_names_json
            and int(latest.get("semantic_summary_enabled") or 0) == (1 if status.get("semantic_summary_enabled") else 0)
            and (latest.get("recent_states_json") or "") == recent_states_json
            and (latest.get("recent_events_json") or "") == recent_events_json
        ):
            return

        cursor.execute(
            """
            INSERT INTO sales_v2_tracking_status_snapshots (
                active_lists, active_memberships, tracked_customers, inbound_events,
                paid_list_names, partial_paid_list_names, semantic_summary_enabled,
                recent_states_json, recent_events_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(status.get("active_lists") or 0),
                int(status.get("active_memberships") or 0),
                int(status.get("tracked_customers") or 0),
                int(status.get("inbound_events") or 0),
                paid_names_json,
                partial_paid_names_json,
                1 if status.get("semantic_summary_enabled") else 0,
                recent_states_json,
                recent_events_json,
            ),
        )
        conn.commit()


def _latest_status_snapshot() -> dict:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT *
            FROM sales_v2_tracking_status_snapshots
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        )
        row = _row_dict(cursor.fetchone())

    if not row:
        return {}

    return {
        "active_lists": int(row.get("active_lists") or 0),
        "active_memberships": int(row.get("active_memberships") or 0),
        "tracked_customers": int(row.get("tracked_customers") or 0),
        "inbound_events": int(row.get("inbound_events") or 0),
        "paid_list_names": _json_loads(row.get("paid_list_names"), []),
        "partial_paid_list_names": _json_loads(row.get("partial_paid_list_names"), []),
        "semantic_summary_enabled": bool(row.get("semantic_summary_enabled")),
        "recent_states": _json_loads(row.get("recent_states_json"), []),
        "recent_events": _json_loads(row.get("recent_events_json"), []),
        "snapshot_created_at": row.get("created_at"),
        "restored_from_snapshot": True,
    }


def get_customer_state(session_id: str) -> dict:
    normalized_session_id = normalize_text(session_id)
    if not normalized_session_id:
        return {}
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM sales_v2_customer_state WHERE session_id = ?",
            (normalized_session_id,),
        )
        return _row_dict(cursor.fetchone())


def _lead_chat_ids(session_id: str) -> list[str]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT session_id, whatsapp_remote_jid, whatsapp_remote_jid_alt,
                   whatsapp_sender_jid, whatsapp_reply_to_jid
            FROM leads
            WHERE session_id = ?
            """,
            (session_id,),
        )
        row = _row_dict(cursor.fetchone())

    values = [session_id]
    values.extend(
        row.get(key) or ""
        for key in (
            "whatsapp_remote_jid",
            "whatsapp_remote_jid_alt",
            "whatsapp_sender_jid",
            "whatsapp_reply_to_jid",
        )
    )
    return list(dict.fromkeys(normalize_text(value) for value in values if normalize_text(value)))


def _lead_chat_summary(session_id: str) -> str:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT chat_summary FROM leads WHERE session_id = ?",
            (session_id,),
        )
        row = cursor.fetchone()
    return normalize_text(row["chat_summary"] if row else "")


def _active_list_names(session_id: str) -> set[str]:
    chat_ids = _lead_chat_ids(session_id)
    placeholders = ", ".join("?" for _ in chat_ids)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT DISTINCT l.normalized_name
            FROM whatsapp_list_memberships m
            JOIN whatsapp_chat_lists l
              ON l.external_list_id = m.external_list_id
            WHERE m.active = 1
              AND l.deleted = 0
              AND (m.session_id = ? OR m.chat_id IN ({placeholders}))
            """,
            (session_id, *chat_ids),
        )
        return {
            normalize_text(row["normalized_name"] or "").lower()
            for row in cursor.fetchall()
            if normalize_text(row["normalized_name"] or "")
        }


def _parse_created_at(value) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        text = normalize_text(str(value or ""))
        try:
            parsed = datetime.fromisoformat(text.replace(" ", "T"))
        except ValueError:
            parsed = datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(LOCAL_TIMEZONE)


def _customer_messages(session_id: str) -> list[dict]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, content, created_at
            FROM messages
            WHERE session_id = ?
              AND bot_type = 'sales'
              AND role = 'user'
            ORDER BY id ASC
            """,
            (session_id,),
        )
        rows = [dict(row) for row in cursor.fetchall()]
    return [
        row
        for row in rows
        if normalize_text(row.get("content") or "")
        and not normalize_text(row.get("content") or "").startswith("[")
    ]


def record_customer_inbound_event(
    session_id: str,
    event_key: str,
    provider_message_id: str = "",
    content: str = "",
) -> bool:
    normalized_session_id = normalize_text(session_id)
    normalized_event_key = normalize_text(event_key)
    if not normalized_session_id or not normalized_event_key:
        raise ValueError("session_id and event_key are required")
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO sales_v2_inbound_events (
                event_key, session_id, provider_message_id, content
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(event_key) DO NOTHING
            """,
            (
                normalized_event_key,
                normalized_session_id,
                normalize_text(provider_message_id) or None,
                normalize_text(content) or None,
            ),
        )
        inserted = cursor.rowcount > 0
        conn.commit()
    return inserted


def _raw_inbound_count(session_id: str) -> int:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*) AS total
            FROM sales_v2_inbound_events
            WHERE session_id = ?
            """,
            (session_id,),
        )
        row = cursor.fetchone()
    return int(row["total"] or 0) if row else 0


def _message_excerpt(content: str, limit: int = 420) -> str:
    normalized = normalize_text(content)
    return normalized if len(normalized) <= limit else normalized[: limit - 3].rstrip() + "..."


def _semantic_summary_enabled() -> bool:
    if os.getenv("SALES_V2_SEMANTIC_SUMMARY_ENABLED", "1").strip() != "1":
        return False
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def _compress_summary_with_openai(base_text: str, today: str, today_text: str) -> str:
    if not _semantic_summary_enabled() or not today_text:
        return ""
    try:
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        input_messages = [
            {
                "role": "system",
                "content": (
                    "You create concise factual Bangla CRM summaries for a WhatsApp sales bot. "
                    "Do not invent facts. Preserve payment/list status, customer needs, package, "
                    "pricing/demo/theme/customization questions, objections and next action. "
                    "Return one compact Bangla summary under 900 characters."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Previous summary:\n{base_text or '(none)'}\n\n"
                    f"Date: {today}\n"
                    f"Today's customer messages:\n{today_text}"
                ),
            },
        ]
        kwargs = {"model": OPENAI_MODEL, "input": input_messages}
        if OPENAI_REASONING_EFFORT in {"low", "medium", "high"}:
            kwargs["reasoning"] = {"effort": OPENAI_REASONING_EFFORT}
        response = client.responses.create(**kwargs)
        return normalize_text(response.output_text or "")
    except Exception as exc:
        print(f"[sales_v2_summary] OpenAI compression failed: {exc}")
        return ""


def _build_rolling_summary(
    previous_state: dict,
    messages: list[dict],
    today: str,
) -> tuple[str, str, int | None]:
    previous_date = normalize_text(previous_state.get("summary_date") or "")
    previous_summary = normalize_text(previous_state.get("rolling_summary") or "")
    previous_base = normalize_text(previous_state.get("summary_base_text") or "")

    if previous_date and previous_date != today:
        base_text = previous_summary
    elif previous_date == today:
        base_text = previous_base
    else:
        base_text = previous_summary

    today_messages = [
        row
        for row in messages
        if _parse_created_at(row.get("created_at")).date().isoformat() == today
    ]
    today_text = " / ".join(
        _message_excerpt(row.get("content") or "")
        for row in today_messages
    )

    semantic = _compress_summary_with_openai(base_text, today, today_text)
    if semantic:
        last_message_id = today_messages[-1]["id"] if today_messages else None
        return semantic, base_text, last_message_id

    parts = []
    if base_text:
        parts.append(base_text)
    if today_text:
        parts.append(f"{today}: {today_text}")

    summary = " | ".join(parts).strip()
    if len(summary) > SUMMARY_MAX_CHARS:
        summary = summary[-SUMMARY_MAX_CHARS:]
    last_message_id = today_messages[-1]["id"] if today_messages else None
    return summary, base_text, last_message_id


def refresh_customer_tracking(session_id: str, now: datetime | None = None) -> dict:
    normalized_session_id = normalize_text(session_id)
    if not normalized_session_id:
        raise ValueError("session_id is required")

    current_state = get_customer_state(normalized_session_id)
    legacy_chat_summary = _lead_chat_summary(normalized_session_id)
    list_names = _active_list_names(normalized_session_id)
    messages = _customer_messages(normalized_session_id)
    inbound_count = max(len(messages), _raw_inbound_count(normalized_session_id))
    local_now = (now or datetime.now(LOCAL_TIMEZONE)).astimezone(LOCAL_TIMEZONE)
    today = local_now.date().isoformat()

    if list_names & paid_list_names():
        user_type = "partial_or_paid_customer"
        payment_state = "paid"
        reason = "whatsapp_paid_list"
    elif list_names & partial_paid_list_names():
        user_type = "partial_or_paid_customer"
        payment_state = "partial_paid"
        reason = "whatsapp_partial_paid_list"
    elif normalize_text(current_state.get("rolling_summary") or "") or legacy_chat_summary:
        user_type = "returning_unpaid_customer"
        payment_state = "unpaid"
        reason = "rolling_summary_exists"
    elif current_state.get("user_type") == "returning_unpaid_customer":
        user_type = "returning_unpaid_customer"
        payment_state = "unpaid"
        reason = "returning_status_is_sticky"
    elif inbound_count > NEW_CUSTOMER_MAX_MESSAGES:
        user_type = "returning_unpaid_customer"
        payment_state = "unpaid"
        reason = "inbound_message_threshold"
    else:
        user_type = "new_customer"
        payment_state = "unpaid"
        reason = "fewer_than_five_inbound_messages"

    summary_seed_state = dict(current_state)
    if legacy_chat_summary and not normalize_text(summary_seed_state.get("rolling_summary") or ""):
        summary_seed_state["rolling_summary"] = legacy_chat_summary
    should_summarize = (
        bool(summary_seed_state.get("rolling_summary"))
        or inbound_count > NEW_CUSTOMER_MAX_MESSAGES
    )
    rolling_summary = normalize_text(current_state.get("rolling_summary") or "")
    summary_base_text = normalize_text(current_state.get("summary_base_text") or "")
    last_summarized_message_id = current_state.get("last_summarized_message_id")
    summary_date = normalize_text(current_state.get("summary_date") or "") or None
    if should_summarize:
        rolling_summary, summary_base_text, last_summarized_message_id = _build_rolling_summary(
            summary_seed_state,
            messages,
            today,
        )
        summary_date = today

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO sales_v2_customer_state (
                session_id, user_type, payment_state, classification_reason,
                inbound_message_count, rolling_summary, summary_base_text,
                summary_date, last_summarized_message_id, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id) DO UPDATE SET
                user_type = excluded.user_type,
                payment_state = excluded.payment_state,
                classification_reason = excluded.classification_reason,
                inbound_message_count = excluded.inbound_message_count,
                rolling_summary = excluded.rolling_summary,
                summary_base_text = excluded.summary_base_text,
                summary_date = excluded.summary_date,
                last_summarized_message_id = excluded.last_summarized_message_id,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                normalized_session_id,
                user_type,
                payment_state,
                reason,
                inbound_count,
                rolling_summary or None,
                summary_base_text or None,
                summary_date,
                last_summarized_message_id,
            ),
        )
        conn.commit()

    return get_customer_state(normalized_session_id)


def backfill_customer_tracking(limit: int = 500) -> dict:
    safe_limit = max(1, min(int(limit or 500), 5000))
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT session_id
            FROM leads
            WHERE bot_type = 'sales'
            ORDER BY last_seen DESC, id DESC
            LIMIT ?
            """,
            (safe_limit,),
        )
        session_ids = [row["session_id"] for row in cursor.fetchall()]
    updated = []
    errors = []
    for session_id in session_ids:
        try:
            state = refresh_customer_tracking(session_id)
            updated.append({
                "session_id": session_id,
                "user_type": state.get("user_type"),
                "payment_state": state.get("payment_state"),
            })
        except Exception as exc:
            errors.append({"session_id": session_id, "error": str(exc)})
    return {
        "requested_limit": safe_limit,
        "updated_count": len(updated),
        "error_count": len(errors),
        "updated": updated,
        "errors": errors,
    }


def customer_tracking_status() -> dict:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) AS total FROM whatsapp_chat_lists WHERE deleted = 0")
        active_lists = int(cursor.fetchone()["total"] or 0)
        cursor.execute("SELECT COUNT(*) AS total FROM whatsapp_list_memberships WHERE active = 1")
        active_memberships = int(cursor.fetchone()["total"] or 0)
        cursor.execute("SELECT COUNT(*) AS total FROM sales_v2_customer_state")
        tracked_customers = int(cursor.fetchone()["total"] or 0)
        cursor.execute("SELECT COUNT(*) AS total FROM sales_v2_inbound_events")
        inbound_events = int(cursor.fetchone()["total"] or 0)
        cursor.execute(
            """
            SELECT session_id, user_type, payment_state, classification_reason, updated_at
            FROM sales_v2_customer_state
            ORDER BY updated_at DESC, id DESC
            LIMIT 10
            """
        )
        recent = [dict(row) for row in cursor.fetchall()]
        cursor.execute(
            """
            SELECT event_type, action, external_list_id, list_name, chat_id,
                   session_id, result_summary, created_at
            FROM sales_v2_tracking_events
            ORDER BY id DESC
            LIMIT 20
            """
        )
        recent_events = [dict(row) for row in cursor.fetchall()]
    status = {
        "active_lists": active_lists,
        "active_memberships": active_memberships,
        "tracked_customers": tracked_customers,
        "inbound_events": inbound_events,
        "paid_list_names": sorted(paid_list_names()),
        "partial_paid_list_names": sorted(partial_paid_list_names()),
        "semantic_summary_enabled": _semantic_summary_enabled(),
        "recent_states": recent,
        "recent_events": recent_events,
    }

    if _has_tracking_activity(status):
        _save_status_snapshot(status)
        return status

    snapshot = _latest_status_snapshot()
    return snapshot or status
