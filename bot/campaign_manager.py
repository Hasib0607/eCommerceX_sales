from bot.db import get_connection
from bot.utils import normalize_text
from bot.tag_manager import get_leads_by_tag

ALLOWED_CAMPAIGN_TYPES = {"text", "image"}
ALLOWED_CAMPAIGN_STATUSES = {"draft", "queued", "sent", "cancelled"}


def create_campaign(
    name: str,
    bot_type: str,
    target_tag: str,
    campaign_type: str,
    message_text: str,
    image_url: str = "",
):
    """
    Create a new campaign.
    """
    name = normalize_text(name)
    bot_type = normalize_text(bot_type)
    target_tag = normalize_text(target_tag).lower()
    campaign_type = normalize_text(campaign_type).lower()
    message_text = normalize_text(message_text)
    image_url = normalize_text(image_url)

    if not name:
        raise ValueError("Campaign name is required")

    if bot_type not in {"sales", "support"}:
        raise ValueError("Invalid bot_type")

    if campaign_type not in ALLOWED_CAMPAIGN_TYPES:
        raise ValueError("Invalid campaign_type")

    if not target_tag:
        raise ValueError("Target tag is required")

    if not message_text:
        raise ValueError("Message text is required")

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO campaigns (
                name,
                bot_type,
                target_tag,
                campaign_type,
                message_text,
                image_url,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, 'draft')
        """, (name, bot_type, target_tag, campaign_type, message_text, image_url or None))

        conn.commit()
        return cursor.lastrowid


def get_all_campaigns():
    """
    Return all campaigns.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                name,
                bot_type,
                target_tag,
                campaign_type,
                message_text,
                image_url,
                status,
                created_at
            FROM campaigns
            ORDER BY id DESC
        """)

        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def get_campaign_by_id(campaign_id: int):
    """
    Return one campaign.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                name,
                bot_type,
                target_tag,
                campaign_type,
                message_text,
                image_url,
                status,
                created_at
            FROM campaigns
            WHERE id = ?
        """, (campaign_id,))

        row = cursor.fetchone()

    return dict(row) if row else None


def update_campaign_status(campaign_id: int, status: str) -> bool:
    """
    Update campaign status.
    """
    status = normalize_text(status).lower()

    if status not in ALLOWED_CAMPAIGN_STATUSES:
        raise ValueError("Invalid campaign status")

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE campaigns
            SET status = ?
            WHERE id = ?
        """, (status, campaign_id))

        conn.commit()
        return cursor.rowcount > 0


def queue_campaign_recipients(campaign_id: int):
    """
    Add recipients to campaign_recipients based on target tag.
    Only leads matching target tag are queued.
    """
    campaign = get_campaign_by_id(campaign_id)
    if not campaign:
        raise ValueError("Campaign not found")

    leads = get_leads_by_tag(campaign["target_tag"])

    with get_connection() as conn:
        cursor = conn.cursor()

        for lead in leads:
            cursor.execute("""
                INSERT INTO campaign_recipients (
                    campaign_id,
                    session_id,
                    tag_name,
                    status
                )
                VALUES (?, ?, ?, 'pending')
            """, (campaign_id, lead["session_id"], campaign["target_tag"]))

        cursor.execute("""
            UPDATE campaigns
            SET status = 'queued'
            WHERE id = ?
        """, (campaign_id,))

        conn.commit()

    return len(leads)


def get_campaign_recipients(campaign_id: int):
    """
    Return recipient queue for one campaign.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                campaign_id,
                session_id,
                tag_name,
                status,
                created_at
            FROM campaign_recipients
            WHERE campaign_id = ?
            ORDER BY id DESC
        """, (campaign_id,))

        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def mark_campaign_recipient_sent(recipient_id: int) -> bool:
    """
    Mark one queued recipient as sent.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE campaign_recipients
            SET status = 'sent'
            WHERE id = ?
        """, (recipient_id,))

        conn.commit()
        return cursor.rowcount > 0