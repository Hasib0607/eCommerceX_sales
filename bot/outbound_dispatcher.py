from datetime import datetime, timedelta, timezone

from bot.app_settings import get_whatsapp_gateway_tenant_id
from bot.db import get_connection
from bot.lead_manager import get_lead_by_session
from bot.utils import normalize_text
from bot.whatsapp_tenant_guard import require_allowed_whatsapp_gateway_tenant_id

ALLOWED_SOURCE_TYPES = {"followup", "campaign", "manual", "auto"}
ALLOWED_MESSAGE_TYPES = {"text", "image"}
ALLOWED_OUTBOUND_STATUSES = {
    "queued",
    "processing",
    "sent",
    "failed",
    "cancelled",
}


def _resolve_outbound_gateway_tenant_id(session_id: str, explicit_tenant_id: str = "") -> str:
    explicit = normalize_text(explicit_tenant_id)
    if explicit:
        return explicit

    lead = get_lead_by_session(session_id) or {}
    lead_tenant = normalize_text(lead.get("whatsapp_gateway_tenant_id") or "")
    if lead_tenant:
        return lead_tenant

    return normalize_text(get_whatsapp_gateway_tenant_id() or "")


def queue_outbound_message(
    session_id: str,
    bot_type: str,
    source_type: str,
    message_type: str,
    message_text: str,
    source_id: int = None,
    image_url: str = "",
    scheduled_for: str = None,
    gateway_tenant_id: str = "",
):
    """
    Queue one outbound message.

    This is the core dispatcher entry point.
    """
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type)
    source_type = normalize_text(source_type).lower()
    message_type = normalize_text(message_type).lower()
    message_text = normalize_text(message_text)
    image_url = normalize_text(image_url)
    scheduled_for = normalize_text(scheduled_for)
    gateway_tenant_id = _resolve_outbound_gateway_tenant_id(session_id, gateway_tenant_id)

    if not session_id:
        raise ValueError("session_id is required")

    if bot_type not in {"sales", "support"}:
        raise ValueError("Invalid bot_type")

    if source_type not in ALLOWED_SOURCE_TYPES:
        raise ValueError("Invalid source_type")

    if message_type not in ALLOWED_MESSAGE_TYPES:
        raise ValueError("Invalid message_type")

    if not message_text:
        raise ValueError("message_text is required")

    try:
        gateway_tenant_id = require_allowed_whatsapp_gateway_tenant_id(gateway_tenant_id)
    except ValueError as exc:
        raise ValueError(str(exc).replace("operation", "send")) from exc

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO outbound_messages (
                session_id,
                bot_type,
                source_type,
                source_id,
                message_type,
                message_text,
                image_url,
                status,
                gateway_tenant_id,
                scheduled_for
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
        """, (
            session_id,
            bot_type,
            source_type,
            source_id,
            message_type,
            message_text,
            image_url or None,
            gateway_tenant_id,
            scheduled_for or None,
        ))

        conn.commit()
        return cursor.lastrowid


def get_outbound_messages(status: str = None, source_type: str = None, session_id: str = None):
    """
    List outbound messages with optional filters.
    """
    query = """
        SELECT
            id,
            session_id,
            bot_type,
            source_type,
            source_id,
            message_type,
            message_text,
            image_url,
            status,
            provider_message_id,
            error_message,
            attempts,
            gateway_tenant_id,
            scheduled_for,
            sent_at,
            created_at
        FROM outbound_messages
        WHERE 1=1
    """
    params = []

    if status:
        query += " AND status = ?"
        params.append(status)

    if source_type:
        query += " AND source_type = ?"
        params.append(source_type)

    if session_id:
        query += " AND session_id = ?"
        params.append(session_id)

    query += " ORDER BY id DESC"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def get_outbound_message_by_id(outbound_id: int):
    """
    Return one outbound message.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                source_type,
                source_id,
                message_type,
                message_text,
                image_url,
                status,
                provider_message_id,
                error_message,
                attempts,
                gateway_tenant_id,
                scheduled_for,
                sent_at,
                created_at
            FROM outbound_messages
            WHERE id = ?
        """, (outbound_id,))

        row = cursor.fetchone()

    return dict(row) if row else None


def get_latest_outbound_message(session_id: str, bot_type: str = None):
    """
    Return the latest outbound message for a session, optionally filtered by bot type.
    """
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type).lower() if bot_type else ""

    if not session_id:
        return None

    query = """
        SELECT
            id,
            session_id,
            bot_type,
            source_type,
            source_id,
            message_type,
            message_text,
            image_url,
            status,
            provider_message_id,
            error_message,
            attempts,
            gateway_tenant_id,
            scheduled_for,
            sent_at,
            created_at
        FROM outbound_messages
        WHERE session_id = ?
    """
    params = [session_id]

    if bot_type:
        query += " AND bot_type = ?"
        params.append(bot_type)

    query += " ORDER BY id DESC LIMIT 1"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        row = cursor.fetchone()

    return dict(row) if row else None


def get_outbound_message_by_provider_id(provider_message_id: str):
    provider_message_id = normalize_text(provider_message_id)
    if not provider_message_id:
        return None

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, session_id, bot_type, source_type, source_id,
                   message_type, message_text, image_url, status,
                   provider_message_id, gateway_tenant_id, sent_at, created_at
            FROM outbound_messages
            WHERE provider_message_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (provider_message_id,),
        )
        row = cursor.fetchone()

    return dict(row) if row else None


def get_recent_processing_bot_outbound(session_id: str, message_text: str):
    """Cover the short race where the outgoing webhook beats the send response commit."""
    session_id = normalize_text(session_id)
    message_text = normalize_text(message_text)
    if not session_id or not message_text:
        return None

    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=5)).replace(tzinfo=None)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, session_id, bot_type, source_type, source_id,
                   message_type, message_text, status, provider_message_id, gateway_tenant_id,
                   sent_at, created_at
            FROM outbound_messages
            WHERE session_id = ?
              AND source_type = 'auto'
              AND status = 'processing'
              AND message_text = ?
              AND created_at >= ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (session_id, message_text, cutoff.strftime("%Y-%m-%d %H:%M:%S")),
        )
        row = cursor.fetchone()

    return dict(row) if row else None


def update_outbound_status(
    outbound_id: int,
    status: str,
    provider_message_id: str = "",
    error_message: str = "",
):
    """
    Update outbound message status.
    """
    status = normalize_text(status).lower()
    provider_message_id = normalize_text(provider_message_id)
    error_message = normalize_text(error_message)

    if status not in ALLOWED_OUTBOUND_STATUSES:
        raise ValueError("Invalid outbound status")

    with get_connection() as conn:
        cursor = conn.cursor()

        if status == "sent":
            cursor.execute("""
                UPDATE outbound_messages
                SET status = ?,
                    provider_message_id = ?,
                    error_message = NULL,
                    sent_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (status, provider_message_id or None, outbound_id))

        elif status == "failed":
            cursor.execute("""
                UPDATE outbound_messages
                SET status = ?,
                    error_message = ?,
                    attempts = attempts + 1
                WHERE id = ?
            """, (status, error_message or "Unknown error", outbound_id))

        else:
            cursor.execute("""
                UPDATE outbound_messages
                SET status = ?,
                    provider_message_id = ?,
                    error_message = ?
                WHERE id = ?
            """, (
                status,
                provider_message_id or None,
                error_message or None,
                outbound_id,
            ))

        conn.commit()
        return cursor.rowcount > 0


def delete_outbound_message(outbound_id: int) -> bool:
    """
    Delete one outbound message.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM outbound_messages
            WHERE id = ?
        """, (outbound_id,))

        conn.commit()
        return cursor.rowcount > 0


def cancel_pending_outbound_messages(
    session_id: str,
    bot_type: str = None,
    source_types: tuple[str, ...] = ("followup", "auto"),
) -> int:
    """
    Cancel queued outbound messages for a chat.

    Used when the customer asks for time / says busy so old queued follow-ups
    do not fire after the bot has already agreed to pause.
    """
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type).lower() if bot_type else ""
    normalized_source_types = tuple(
        normalize_text(item).lower()
        for item in (source_types or ())
        if normalize_text(item).lower() in ALLOWED_SOURCE_TYPES
    )
    if not session_id:
        return 0

    query = """
        UPDATE outbound_messages
        SET status = 'cancelled',
            error_message = ?
        WHERE session_id = ?
          AND status = 'queued'
    """
    params: list = ["Cancelled because this chat is under manual host control", session_id]

    if bot_type:
        query += " AND bot_type = ?"
        params.append(bot_type)

    if normalized_source_types:
        placeholders = ",".join("?" for _ in normalized_source_types)
        query += f" AND source_type IN ({placeholders})"
        params.extend(normalized_source_types)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        conn.commit()
        return int(cursor.rowcount or 0)


def queue_followup_to_outbound(followup_id: int):
    """
    Move one follow-up queue item into outbound_messages.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, session_id, bot_type, follow_up_message, status
            FROM follow_ups
            WHERE id = ?
        """, (followup_id,))
        row = cursor.fetchone()

        if not row:
            raise ValueError("Follow-up not found")

        if row["status"] != "pending":
            raise ValueError("Follow-up is not pending")

    return queue_outbound_message(
        session_id=row["session_id"],
        bot_type=row["bot_type"],
        source_type="followup",
        source_id=row["id"],
        message_type="text",
        message_text=row["follow_up_message"],
    )


def queue_campaign_recipient_to_outbound(recipient_id: int):
    """
    Move one campaign recipient into outbound_messages.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                cr.id AS recipient_id,
                cr.session_id,
                cr.status AS recipient_status,
                c.id AS campaign_id,
                c.bot_type,
                c.campaign_type,
                c.message_text,
                c.image_url
            FROM campaign_recipients cr
            INNER JOIN campaigns c
                ON cr.campaign_id = c.id
            WHERE cr.id = ?
        """, (recipient_id,))
        row = cursor.fetchone()

        if not row:
            raise ValueError("Campaign recipient not found")

        if row["recipient_status"] != "pending":
            raise ValueError("Campaign recipient is not pending")

    return queue_outbound_message(
        session_id=row["session_id"],
        bot_type=row["bot_type"],
        source_type="campaign",
        source_id=row["campaign_id"],
        message_type=row["campaign_type"],
        message_text=row["message_text"],
        image_url=row["image_url"],
    )


def bulk_queue_pending_followups_to_outbound():
    """
    Queue all pending follow-ups into outbound_messages.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id
            FROM follow_ups
            WHERE status = 'pending'
            ORDER BY id ASC
        """)
        rows = cursor.fetchall()

    created = []
    for row in rows:
        try:
            outbound_id = queue_followup_to_outbound(row["id"])
            created.append({
                "followup_id": row["id"],
                "outbound_id": outbound_id
            })
        except ValueError:
            continue

    return created


def bulk_queue_campaign_recipients_to_outbound(campaign_id: int):
    """
    Queue all pending recipients for a campaign into outbound_messages.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id
            FROM campaign_recipients
            WHERE campaign_id = ? AND status = 'pending'
            ORDER BY id ASC
        """, (campaign_id,))
        rows = cursor.fetchall()

    created = []
    for row in rows:
        try:
            outbound_id = queue_campaign_recipient_to_outbound(row["id"])
            created.append({
                "recipient_id": row["id"],
                "outbound_id": outbound_id
            })
        except ValueError:
            continue

    return created
