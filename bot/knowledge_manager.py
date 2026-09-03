from bot.db import get_connection
from bot.utils import normalize_text

ALLOWED_BOT_TYPES = {"sales", "support"}
ALLOWED_KINDS = {"training", "faq", "static_reply", "content_pack"}
ALLOWED_STATUSES = {"active", "archived"}


def normalize_knowledge_item(row):
    return {
        "id": row["id"],
        "bot_type": row["bot_type"],
        "kind": row["kind"] or "training",
        "status": row["status"] or "active",
        "title": row["title"],
        "content": row["content"],
        "tags": [],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"] or row["created_at"],
    }


def get_knowledge_items(
    *,
    bot_type: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    search: str | None = None,
    page: int = 1,
    limit: int = 25,
):
    normalized_bot_type = normalize_text(bot_type or "")
    normalized_kind = normalize_text(kind or "")
    normalized_status = normalize_text(status or "")
    normalized_search = normalize_text(search or "")
    safe_page = max(int(page or 1), 1)
    safe_limit = max(min(int(limit or 25), 100), 1)

    if normalized_bot_type and normalized_bot_type not in ALLOWED_BOT_TYPES:
        return {
            "success": False,
            "error": "Invalid bot_type",
        }, 400

    if normalized_kind and normalized_kind not in ALLOWED_KINDS:
        return {
            "success": False,
            "error": "Invalid kind",
        }, 400

    if normalized_status and normalized_status not in ALLOWED_STATUSES:
        return {
            "success": False,
            "error": "Invalid status",
        }, 400

    where_clauses = []
    params = []

    if normalized_bot_type:
        where_clauses.append("bot_type = ?")
        params.append(normalized_bot_type)

    if normalized_kind:
        where_clauses.append("kind = ?")
        params.append(normalized_kind)

    if normalized_status:
        where_clauses.append("status = ?")
        params.append(normalized_status)

    if normalized_search:
        where_clauses.append("(content LIKE ? OR COALESCE(title, '') LIKE ?)")
        like_value = f"%{normalized_search}%"
        params.extend([like_value, like_value])

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    offset = (safe_page - 1) * safe_limit

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM training_data
            {where_sql}
            """,
            params,
        )
        total = int(cursor.fetchone()["total"] or 0)

        cursor.execute(
            f"""
            SELECT id, bot_type, kind, title, content, status, created_at, updated_at
            FROM training_data
            {where_sql}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, safe_limit, offset],
        )
        rows = cursor.fetchall()

    total_pages = (total + safe_limit - 1) // safe_limit if total else 0

    return {
        "success": True,
        "items": [normalize_knowledge_item(row) for row in rows],
        "pagination": {
            "page": safe_page,
            "limit": safe_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": safe_page < total_pages,
            "has_prev": safe_page > 1,
        },
            "filters": {
            "bot_type": normalized_bot_type or None,
            "kind": normalized_kind or None,
            "status": normalized_status or None,
            "search": normalized_search or None,
        },
    }, 200


def get_knowledge_item_by_id(item_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, bot_type, kind, title, content, status, created_at, updated_at
            FROM training_data
            WHERE id = ?
            """,
            (item_id,),
        )
        row = cursor.fetchone()

    if not row:
        return {
            "success": False,
            "error": "Knowledge item not found",
        }, 404

    return {
        "success": True,
        "item": normalize_knowledge_item(row),
    }, 200


def create_knowledge_item(*, bot_type: str, kind: str, status: str, title: str | None, content: str):
    normalized_bot_type = normalize_text(bot_type or "")
    normalized_kind = normalize_text(kind or "")
    normalized_status = normalize_text(status or "active")
    normalized_title = normalize_text(title or "")
    normalized_content = normalize_text(content or "")

    if normalized_bot_type not in ALLOWED_BOT_TYPES:
        return {"success": False, "error": "Invalid bot_type"}, 400
    if normalized_kind not in ALLOWED_KINDS:
        return {"success": False, "error": "Invalid kind"}, 400
    if normalized_status not in ALLOWED_STATUSES:
        return {"success": False, "error": "Invalid status"}, 400
    if not normalized_content:
        return {"success": False, "error": "content is required"}, 400

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO training_data (bot_type, kind, title, content, status, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (
                normalized_bot_type,
                normalized_kind,
                normalized_title or None,
                normalized_content,
                normalized_status,
            ),
        )
        conn.commit()
        item_id = cursor.lastrowid

    payload, status_code = get_knowledge_item_by_id(item_id)
    if status_code != 200:
        return payload, status_code

    return {
        "success": True,
        "message": "Knowledge item created successfully",
        "item": payload["item"],
    }, 201


def update_knowledge_item(item_id: int, *, title=None, content=None, status=None):
    updates = []
    params = []

    if title is not None:
        updates.append("title = ?")
        params.append(normalize_text(title) or None)

    if content is not None:
        normalized_content = normalize_text(content)
        if not normalized_content:
            return {"success": False, "error": "content is required"}, 400
        updates.append("content = ?")
        params.append(normalized_content)

    if status is not None:
        normalized_status = normalize_text(status)
        if normalized_status not in ALLOWED_STATUSES:
            return {"success": False, "error": "Invalid status"}, 400
        updates.append("status = ?")
        params.append(normalized_status)

    if not updates:
        return {"success": False, "error": "No updates provided"}, 400

    updates.append("updated_at = CURRENT_TIMESTAMP")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, kind
            FROM training_data
            WHERE id = ?
            """,
            (item_id,),
        )
        existing = cursor.fetchone()

        if not existing:
            return {"success": False, "error": "Knowledge item not found"}, 404

        cursor.execute(
            f"""
            UPDATE training_data
            SET {", ".join(updates)}
            WHERE id = ?
            """,
            [*params, item_id],
        )
        conn.commit()

    payload, status_code = get_knowledge_item_by_id(item_id)
    if status_code != 200:
        return payload, status_code

    return {
        "success": True,
        "message": "Knowledge item updated successfully",
        "item": payload["item"],
    }, 200


def delete_knowledge_item(item_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            DELETE FROM training_data
            WHERE id = ?
            """,
            (item_id,),
        )
        conn.commit()

        if cursor.rowcount <= 0:
            return {"success": False, "error": "Knowledge item not found"}, 404

    return {
        "success": True,
        "message": "Knowledge item deleted successfully",
        "id": item_id,
    }, 200
