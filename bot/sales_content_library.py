from bot.db import get_connection
from bot.utils import normalize_text


ALLOWED_CONTENT_TYPES = {
    "live_client",
    "admin_demo",
    "feature_video",
    "success_story",
    "offer_note",
}

ALLOWED_STATUSES = {"active", "inactive"}


def _row_to_dict(row):
    return dict(row) if row else None


def create_sales_content_item(data: dict):
    content_type = normalize_text(data.get("content_type") or "feature_video").lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise ValueError("Invalid content_type")

    status = normalize_text(data.get("status") or "active").lower()
    if status not in ALLOWED_STATUSES:
        raise ValueError("Invalid status")

    title = normalize_text(data.get("title") or "")
    if not title:
        raise ValueError("Title is required")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO sales_content_items (
                content_type,
                title,
                url,
                video_url,
                feature_tag,
                objection_type,
                business_type,
                package_key,
                description,
                status,
                sort_order
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            content_type,
            title,
            normalize_text(data.get("url") or ""),
            normalize_text(data.get("video_url") or ""),
            normalize_text(data.get("feature_tag") or "").lower(),
            normalize_text(data.get("objection_type") or "").lower(),
            normalize_text(data.get("business_type") or "").lower(),
            normalize_text(data.get("package_key") or "").lower(),
            normalize_text(data.get("description") or ""),
            status,
            int(data.get("sort_order") or 0),
        ))
        conn.commit()
        return cursor.lastrowid


def update_sales_content_item(item_id: int, data: dict) -> bool:
    allowed_fields = {
        "content_type",
        "title",
        "url",
        "video_url",
        "feature_tag",
        "objection_type",
        "business_type",
        "package_key",
        "description",
        "status",
        "sort_order",
    }
    updates = []
    params = []

    for key in allowed_fields:
        if key not in data:
            continue
        value = data.get(key)
        if key == "content_type":
            value = normalize_text(value or "").lower()
            if value not in ALLOWED_CONTENT_TYPES:
                raise ValueError("Invalid content_type")
        elif key == "status":
            value = normalize_text(value or "").lower()
            if value not in ALLOWED_STATUSES:
                raise ValueError("Invalid status")
        elif key == "sort_order":
            value = int(value or 0)
        else:
            value = normalize_text(value or "")
            if key in {"feature_tag", "objection_type", "business_type", "package_key"}:
                value = value.lower()
        updates.append(f"{key} = ?")
        params.append(value)

    if not updates:
        return False

    updates.append("updated_at = CURRENT_TIMESTAMP")
    params.append(item_id)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"""
            UPDATE sales_content_items
            SET {", ".join(updates)}
            WHERE id = ?
        """, params)
        conn.commit()
        return cursor.rowcount > 0


def delete_sales_content_item(item_id: int) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM sales_content_items WHERE id = ?", (item_id,))
        conn.commit()
        return cursor.rowcount > 0


def get_sales_content_item(item_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT *
            FROM sales_content_items
            WHERE id = ?
        """, (item_id,))
        row = cursor.fetchone()
    return _row_to_dict(row)


def get_sales_content_items(
    content_type: str = "",
    feature_tag: str = "",
    objection_type: str = "",
    status: str = "active",
    limit: int = 100,
):
    where = ["1=1"]
    params = []

    if content_type:
        where.append("content_type = ?")
        params.append(normalize_text(content_type).lower())
    if feature_tag:
        where.append("feature_tag = ?")
        params.append(normalize_text(feature_tag).lower())
    if objection_type:
        where.append("objection_type = ?")
        params.append(normalize_text(objection_type).lower())
    if status:
        where.append("status = ?")
        params.append(normalize_text(status).lower())

    limit = max(min(int(limit or 100), 200), 1)
    params.append(limit)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT *
            FROM sales_content_items
            WHERE {" AND ".join(where)}
            ORDER BY sort_order ASC, id DESC
            LIMIT ?
        """, params)
        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def _split_match_values(value: str) -> set[str]:
    raw = normalize_text(value or "").lower()
    if not raw:
        return set()

    normalized = raw
    for marker in ["|", "/", ";"]:
        normalized = normalized.replace(marker, ",")

    values = {
        part.strip()
        for chunk in normalized.split(",")
        for part in chunk.split()
        if part.strip()
    }
    values.add(raw)
    return values


def _field_matches(stored_value: str, target_value: str) -> bool:
    target = normalize_text(target_value or "").lower()
    if not target:
        return False
    return target in _split_match_values(stored_value)


def find_relevant_sales_content(
    feature_tag: str = "",
    objection_type: str = "",
    content_type: str = "",
    business_type: str = "",
    package_key: str = "",
    exclude_urls: list[str] | None = None,
    limit: int = 3,
):
    target_content_type = normalize_text(content_type or "").lower()
    target_feature = normalize_text(feature_tag or "").lower()
    target_objection = normalize_text(objection_type or "").lower()
    target_business = normalize_text(business_type or "").lower()
    target_package = normalize_text(package_key or "").lower()
    excluded = {
        normalize_text(url).rstrip("/").lower()
        for url in (exclude_urls or [])
        if normalize_text(url)
    }

    items = get_sales_content_items(status="active", limit=200)
    ranked: list[tuple[int, int, int, dict]] = []

    for item in items:
        item_content_type = normalize_text(item.get("content_type") or "").lower()
        item_feature = normalize_text(item.get("feature_tag") or "").lower()
        item_objection = normalize_text(item.get("objection_type") or "").lower()
        item_business = normalize_text(item.get("business_type") or "").lower()
        item_package = normalize_text(item.get("package_key") or "").lower()
        item_url = normalize_text(item.get("video_url") or item.get("url") or "").rstrip("/").lower()

        if excluded and item_url and item_url in excluded:
            continue

        score = 0
        if target_content_type:
            if item_content_type != target_content_type:
                continue
            score += 80

        if target_feature and _field_matches(item_feature, target_feature):
            score += 50
        elif target_feature and item_feature:
            score -= 10

        if target_objection and _field_matches(item_objection, target_objection):
            score += 45
        elif target_objection and item_objection:
            score -= 10

        if target_business and _field_matches(item_business, target_business):
            score += 30

        if target_package and _field_matches(item_package, target_package):
            score += 25

        if not target_feature and not target_objection and not target_business and not target_package:
            score += 5

        ranked.append((score, -int(item.get("sort_order") or 0), -int(item.get("id") or 0), item))

    ranked.sort(key=lambda row: (row[0], row[1], row[2]), reverse=True)
    if ranked:
        return [row[3] for row in ranked[: max(int(limit or 3), 1)]]

    return []


def build_sales_content_context_block(limit: int = 20) -> str:
    items = get_sales_content_items(status="active", limit=limit)
    if not items:
        return ""

    lines = [
        "Dynamic sales proof/content library:",
        "- Customer concern বুঝে relevant item share করবে; এক reply-তে 1টা proof/video যথেষ্ট।",
        "- link invent করবে না; নিচের active item থেকেই ব্যবহার করবে।",
    ]
    for item in items:
        title = normalize_text(item.get("title") or "")
        content_type = normalize_text(item.get("content_type") or "")
        feature = normalize_text(item.get("feature_tag") or "")
        objection = normalize_text(item.get("objection_type") or "")
        url = normalize_text(item.get("video_url") or item.get("url") or "")
        description = normalize_text(item.get("description") or "")
        if not url:
            continue
        meta = ", ".join(part for part in [
            f"type={content_type}" if content_type else "",
            f"feature={feature}" if feature else "",
            f"objection={objection}" if objection else "",
        ] if part)
        lines.append(f"- {title}: {url}" + (f" ({meta})" if meta else ""))
        if description:
            lines.append(f"  use note: {description}")

    return "\n".join(lines) if len(lines) > 3 else ""
