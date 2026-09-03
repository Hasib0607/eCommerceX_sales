from datetime import datetime, timedelta

from bot.db import get_connection

ALLOWED_REASONS = {
    "first_message_only",
    "stopped_replying",
    "interested_but_inactive",
    "support_unresolved",
    "after_1_week",
    "after_1_month",
    "after_eid",
    "will_visit_office",
    "janabo",
    "demo_pending",
    "call_back_later",
    "price_sensitive_followup",
    "combined_sales_followup",
    "payment_pending_followup",
    "scenario_followup",
    "tag_followup",
}

ALLOWED_PRIORITIES = {"low", "normal", "high"}

ALLOWED_STATUSES = {"pending", "processing", "done", "cancelled"}


def create_followup_plan(
    session_id: str,
    bot_type: str,
    reason: str,
    note: str = "",
    scheduled_for: str = None,
    priority: str = "normal",
):
    """
    Create one follow-up plan entry.

    scheduled_for format:
    - 'YYYY-MM-DD HH:MM:SS'
    - or None
    """
    if reason not in ALLOWED_REASONS:
        raise ValueError("Invalid follow-up reason")

    if priority not in ALLOWED_PRIORITIES:
        raise ValueError("Invalid priority")

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO followup_plans (
                session_id,
                bot_type,
                reason,
                note,
                scheduled_for,
                priority,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
        """, (session_id, bot_type, reason, note, scheduled_for, priority))

        conn.commit()
        return cursor.lastrowid


def get_followup_plans(status: str = None, session_id: str = None):
    """
    List follow-up plans with optional filters.
    """
    query = """
        SELECT
            id,
            session_id,
            bot_type,
            reason,
            note,
            scheduled_for,
            priority,
            status,
            last_followup_sent_at,
            created_at,
            updated_at
        FROM followup_plans
        WHERE 1=1
    """
    params = []

    if status:
        query += " AND status = ?"
        params.append(status)

    if session_id:
        query += " AND session_id = ?"
        params.append(session_id)

    query += " ORDER BY id DESC"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def get_followup_plans_page(
    page: int = 1,
    limit: int = 25,
    status: str = None,
    session_id: str = None,
):
    page = max(int(page or 1), 1)
    limit = max(min(int(limit or 25), 100), 1)
    offset = (page - 1) * limit

    where_clauses = ["1=1"]
    params = []

    if status:
        where_clauses.append("status = ?")
        params.append(status)

    if session_id:
        where_clauses.append("session_id = ?")
        params.append(session_id)

    where_sql = " AND ".join(where_clauses)

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM followup_plans
            WHERE {where_sql}
        """, params)
        total = int(cursor.fetchone()["total"])

        cursor.execute(f"""
            SELECT
                id,
                session_id,
                bot_type,
                reason,
                note,
                scheduled_for,
                priority,
                status,
                last_followup_sent_at,
                created_at,
                updated_at
            FROM followup_plans
            WHERE {where_sql}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
        """, [*params, limit, offset])

        rows = cursor.fetchall()

    total_pages = (total + limit - 1) // limit if total > 0 else 0

    return {
        "plans": [dict(row) for row in rows],
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1,
        },
        "filters": {
            "status": status or None,
            "session_id": session_id or None,
        },
    }


def get_followup_plan_by_id(plan_id: int):
    """
    Return one follow-up plan by ID.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                reason,
                note,
                scheduled_for,
                priority,
                status,
                last_followup_sent_at,
                created_at,
                updated_at
            FROM followup_plans
            WHERE id = ?
        """, (plan_id,))

        row = cursor.fetchone()

    return dict(row) if row else None


def get_next_pending_followup_plan(session_id: str, bot_type: str | None = None):
    query = """
        SELECT
            id,
            session_id,
            bot_type,
            reason,
            note,
            scheduled_for,
            priority,
            status,
            last_followup_sent_at,
            created_at,
            updated_at
        FROM followup_plans
        WHERE session_id = ?
          AND status IN ('pending', 'processing')
          AND scheduled_for IS NOT NULL
    """
    params = [session_id]

    if bot_type:
        query += " AND bot_type = ?"
        params.append(bot_type)

    query += """
        ORDER BY scheduled_for ASC, id ASC
        LIMIT 1
    """

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        row = cursor.fetchone()

    return dict(row) if row else None


def has_active_followup_plan(
    session_id: str,
    bot_type: str | None = None,
    exclude_reasons: list[str] | None = None,
):
    query = """
        SELECT 1
        FROM followup_plans
        WHERE session_id = ?
          AND status IN ('pending', 'processing')
    """
    params = [session_id]

    if bot_type:
        query += " AND bot_type = ?"
        params.append(bot_type)

    exclude_reasons = [reason for reason in (exclude_reasons or []) if reason]
    if exclude_reasons:
        placeholders = ", ".join(["?"] * len(exclude_reasons))
        query += f" AND reason NOT IN ({placeholders})"
        params.extend(exclude_reasons)

    query += " LIMIT 1"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        row = cursor.fetchone()

    return bool(row)


def update_followup_plan_status(plan_id: int, status: str) -> bool:
    """
    Update follow-up plan status.
    Allowed:
    - pending
    - done
    - cancelled
    """
    if status not in ALLOWED_STATUSES:
        raise ValueError("Invalid follow-up plan status")

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE followup_plans
            SET status = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (status, plan_id))

        conn.commit()
        return cursor.rowcount > 0


def delete_followup_plan(plan_id: int) -> bool:
    """
    Delete one follow-up plan by ID.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM followup_plans
            WHERE id = ?
        """, (plan_id,))

        conn.commit()
        return cursor.rowcount > 0


def mark_followup_plan_sent(plan_id: int) -> bool:
    """
    Mark last follow-up sent time without finishing the plan.
    Useful when a follow-up was sent but the plan is still active.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE followup_plans
            SET last_followup_sent_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (plan_id,))

        conn.commit()
        return cursor.rowcount > 0


def auto_create_followup_plan_if_missing(
    session_id: str,
    bot_type: str,
    reason: str,
    note: str = "",
    scheduled_for: str = None,
    priority: str = "normal",
):
    """
    Create a new pending follow-up plan only if there is no existing
    pending plan for the same session + reason and the exact same
    follow-up has not been sent/updated very recently.
    """
    if reason not in ALLOWED_REASONS:
        raise ValueError("Invalid follow-up reason")

    if priority not in ALLOWED_PRIORITIES:
        raise ValueError("Invalid priority")

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id
            FROM followup_plans
            WHERE session_id = ?
              AND bot_type = ?
              AND reason = ?
              AND COALESCE(note, '') = COALESCE(?, '')
              AND status IN ('pending', 'processing')
            LIMIT 1
        """, (session_id, bot_type, reason, note))

        existing = cursor.fetchone()

        if existing:
            return None

        # Avoid recreating the exact same follow-up message too soon,
        # even when the older plan is already done.
        # Use a bound timestamp value instead of DB-specific datetime()
        # functions so this works consistently on both SQLite and Postgres.
        recent_cutoff = datetime.utcnow() - timedelta(hours=18)

        cursor.execute("""
            SELECT id
            FROM followup_plans
            WHERE session_id = ?
              AND bot_type = ?
              AND reason = ?
              AND COALESCE(note, '') = COALESCE(?, '')
              AND status IN ('done', 'pending', 'processing')
              AND COALESCE(last_followup_sent_at, updated_at, created_at) >= ?
            LIMIT 1
        """, (session_id, bot_type, reason, note, recent_cutoff))

        recent_existing = cursor.fetchone()
        if recent_existing:
            return None

        cursor.execute("""
            INSERT INTO followup_plans (
                session_id,
                bot_type,
                reason,
                note,
                scheduled_for,
                priority,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
        """, (session_id, bot_type, reason, note, scheduled_for, priority))

        conn.commit()
        return cursor.lastrowid


def claim_due_followup_plans(limit: int = 50):
    """
    Atomically claim due pending follow-up plans by moving them to processing.
    This makes it safe for multiple workers/threads to poll concurrently.
    """
    claimed = []

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                reason,
                note,
                scheduled_for,
                priority,
                status,
                last_followup_sent_at,
                created_at,
                updated_at
            FROM followup_plans
            WHERE status = 'pending'
              AND scheduled_for IS NOT NULL
              AND scheduled_for <= CURRENT_TIMESTAMP
            ORDER BY scheduled_for ASC, id ASC
            LIMIT ?
        """, (limit,))

        rows = [dict(row) for row in cursor.fetchall()]

        for row in rows:
            cursor.execute("""
                UPDATE followup_plans
                SET status = 'processing',
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                  AND status = 'pending'
            """, (row["id"],))

            if cursor.rowcount > 0:
                row["status"] = "processing"
                claimed.append(row)

        conn.commit()

    return claimed


def cancel_pending_followup_plans(
    session_id: str,
    bot_type: str = None,
    reason: str = None,
):
    """
    Cancel pending follow-up plans for a session.
    Optional filters:
    - bot_type
    - reason
    Returns number of cancelled rows.
    """
    query = """
        UPDATE followup_plans
        SET status = 'cancelled',
            updated_at = CURRENT_TIMESTAMP
        WHERE session_id = ?
          AND status = 'pending'
    """
    params = [session_id]

    if bot_type:
        query += " AND bot_type = ?"
        params.append(bot_type)

    if reason:
        query += " AND reason = ?"
        params.append(reason)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        conn.commit()
        return cursor.rowcount
