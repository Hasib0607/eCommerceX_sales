from bot.db import get_connection
from bot.support.knowledge import SUPPORT_BASE_KNOWLEDGE
from bot.utils import normalize_text


def add_support_training_data(content: str) -> None:
    """
    Save new support training entry into SQLite.
    """
    content = normalize_text(content)
    if not content:
        return

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO training_data (bot_type, kind, content, status, updated_at)
            VALUES (?, ?, ?, 'active', CURRENT_TIMESTAMP)
        """, ("support", "training", content))
        conn.commit()


def get_support_training_data():
    """
    Return all support training entries from SQLite.
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, content, created_at
            FROM training_data
            WHERE bot_type = ? AND kind = 'training'
            ORDER BY id DESC
        """, ("support",))
        rows = cursor.fetchall()

    return [
        {
            "id": row["id"],
            "content": row["content"],
            "created_at": row["created_at"]
        }
        for row in rows
    ]


def delete_support_training_data(training_id: int) -> bool:
    """
    Delete one support training entry by ID.
    Returns True if deleted, False if not found.
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM training_data
            WHERE id = ? AND bot_type = ? AND kind = 'training'
        """, (training_id, "support"))
        conn.commit()

        return cursor.rowcount > 0


def build_support_knowledge_block() -> str:
    """
    Combine base knowledge + DB training entries into one prompt block.
    """
    items = get_support_training_data()

    if not items:
        return SUPPORT_BASE_KNOWLEDGE

    extra = "\n".join([f"- {item['content']}" for item in items])

    return f"{SUPPORT_BASE_KNOWLEDGE}\n\nAdditional Support Knowledge:\n{extra}"
