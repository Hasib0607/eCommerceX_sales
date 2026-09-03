from bot.db import get_connection


def has_processed_webhook(webhook_key: str) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id
            FROM processed_webhooks
            WHERE webhook_key = ?
            """,
            (webhook_key,),
        )
        row = cursor.fetchone()
    return row is not None


def mark_webhook_processed(webhook_key: str, provider: str = "whatsapp_gateway"):
    provider_name = (provider or "whatsapp_gateway").strip() or "whatsapp_gateway"
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO processed_webhooks (provider, webhook_key)
            VALUES (?, ?)
            ON CONFLICT(webhook_key) DO NOTHING
            """,
            (provider_name, webhook_key),
        )
        conn.commit()
