from bot.db import get_connection
from bot.utils import normalize_text


def upsert_lead(
    session_id: str,
    bot_type: str,
    user_message: str,
    bot_reply: str,
    interaction_type: str = "",
    promised_payment_at: str = "",
    chat_summary: str = "",
    sales_stage: str = "",
    lead_score=None,
    lead_temperature: str = "",
    last_intent: str = "",
    last_objection: str = "",
    next_best_action: str = "",
    recommended_close_style: str = "",
    suggested_package: str = "",
    package_confidence: str = "",
    team_size=None,
    payment_gateway_needed=None,
    courier_needed=None,
    growth_intent=None,
    intent_signals: str = "",
):
    """
    Create a new lead if not exists, otherwise update existing lead.
    """
    normalized_interaction_type = interaction_type or None
    normalized_promised_payment_at = promised_payment_at or None
    normalized_chat_summary = chat_summary or None
    normalized_sales_stage = sales_stage or None
    normalized_lead_score = lead_score if lead_score is not None else None
    normalized_lead_temperature = lead_temperature or None
    normalized_last_intent = last_intent or None
    normalized_last_objection = last_objection or None
    normalized_next_best_action = next_best_action or None
    normalized_recommended_close_style = recommended_close_style or None
    normalized_suggested_package = suggested_package or None
    normalized_package_confidence = package_confidence or None
    normalized_team_size = team_size if team_size not in ("", None) else None
    normalized_payment_gateway_needed = payment_gateway_needed if payment_gateway_needed is not None else None
    normalized_courier_needed = courier_needed if courier_needed is not None else None
    normalized_growth_intent = growth_intent if growth_intent is not None else None
    normalized_intent_signals = intent_signals or None

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, status
            FROM leads
            WHERE session_id = ?
        """, (session_id,))
        existing = cursor.fetchone()

        if existing:
            cursor.execute("""
                UPDATE leads
                SET bot_type = ?,
                    last_seen = CURRENT_TIMESTAMP,
                    last_user_message = ?,
                    last_bot_reply = ?,
                    last_interaction_type = COALESCE(?, last_interaction_type),
                    promised_payment_at = COALESCE(?, promised_payment_at),
                    chat_summary = COALESCE(?, chat_summary),
                    sales_stage = COALESCE(?, sales_stage, 'new'),
                    lead_score = COALESCE(?, lead_score, 0),
                    lead_temperature = COALESCE(?, lead_temperature, 'cold'),
                    last_intent = COALESCE(?, last_intent),
                    last_objection = COALESCE(?, last_objection),
                    next_best_action = COALESCE(?, next_best_action),
                    recommended_close_style = COALESCE(?, recommended_close_style),
                    suggested_package = COALESCE(?, suggested_package),
                    package_confidence = COALESCE(?, package_confidence),
                    team_size = COALESCE(?, team_size),
                    payment_gateway_needed = COALESCE(?, payment_gateway_needed, 0),
                    courier_needed = COALESCE(?, courier_needed, 0),
                    growth_intent = COALESCE(?, growth_intent, 0),
                    intent_signals = COALESCE(?, intent_signals),
                    auto_reply_enabled = COALESCE(auto_reply_enabled, 1),
                    follow_up_required = 0,
                    status = CASE
                        WHEN status = 'converted' THEN 'converted'
                        ELSE 'active'
                    END
                WHERE session_id = ?
            """, (
                bot_type,
                user_message,
                bot_reply,
                normalized_interaction_type,
                normalized_promised_payment_at,
                normalized_chat_summary,
                normalized_sales_stage,
                normalized_lead_score,
                normalized_lead_temperature,
                normalized_last_intent,
                normalized_last_objection,
                normalized_next_best_action,
                normalized_recommended_close_style,
                normalized_suggested_package,
                normalized_package_confidence,
                normalized_team_size,
                normalized_payment_gateway_needed,
                normalized_courier_needed,
                normalized_growth_intent,
                normalized_intent_signals,
                session_id,
            ))
        else:
            cursor.execute("""
                INSERT INTO leads (
                    session_id,
                    bot_type,
                    status,
                    last_user_message,
                    last_bot_reply,
                    last_interaction_type,
                    promised_payment_at,
                    chat_summary,
                    follow_up_required,
                    sales_stage,
                    lead_score,
                    lead_temperature,
                    last_intent,
                    last_objection,
                    next_best_action,
                    recommended_close_style,
                    suggested_package,
                    package_confidence,
                    team_size,
                    payment_gateway_needed,
                    courier_needed,
                    growth_intent,
                    intent_signals
                )
                VALUES (?, ?, 'new', ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                session_id,
                bot_type,
                user_message,
                bot_reply,
                normalized_interaction_type,
                normalized_promised_payment_at,
                normalized_chat_summary,
                normalized_sales_stage or "new",
                normalized_lead_score or 0,
                normalized_lead_temperature or "cold",
                normalized_last_intent,
                normalized_last_objection,
                normalized_next_best_action,
                normalized_recommended_close_style,
                normalized_suggested_package,
                normalized_package_confidence,
                normalized_team_size,
                normalized_payment_gateway_needed or 0,
                normalized_courier_needed or 0,
                normalized_growth_intent or 0,
                normalized_intent_signals,
            ))

        conn.commit()


def set_lead_whatsapp_push_name(session_id: str, push_name: str) -> None:
    """Store latest WhatsApp profile / push display name for gender and CRM context."""
    push_name = normalize_text(push_name)
    if not push_name:
        return

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM leads WHERE session_id = ?", (session_id,))
        row = cursor.fetchone()
        if row:
            cursor.execute(
                """
                UPDATE leads
                SET whatsapp_push_name = ?,
                    last_seen = CURRENT_TIMESTAMP
                WHERE session_id = ?
                """,
                (push_name, session_id),
            )
        else:
            cursor.execute(
                """
                INSERT INTO leads (
                    session_id,
                    bot_type,
                    status,
                    whatsapp_push_name,
                    last_user_message,
                    last_bot_reply,
                    follow_up_required
                )
                VALUES (?, 'sales', 'new', ?, '', '', 0)
                """,
                (session_id, push_name),
            )
        conn.commit()


def set_lead_whatsapp_jids(
    session_id: str,
    remote_jid: str = "",
    remote_jid_alt: str = "",
    sender_jid: str = "",
    reply_to_jid: str = "",
    tenant_id: str = "",
) -> None:
    """Persist raw WhatsApp JID aliases so future inbound/manual events map to the same lead."""
    values = {
        "whatsapp_remote_jid": normalize_text(remote_jid),
        "whatsapp_remote_jid_alt": normalize_text(remote_jid_alt),
        "whatsapp_sender_jid": normalize_text(sender_jid),
        "whatsapp_reply_to_jid": normalize_text(reply_to_jid),
        "whatsapp_gateway_tenant_id": normalize_text(tenant_id),
    }
    updates = {key: value for key, value in values.items() if value}
    if not session_id or not updates:
        return

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM leads WHERE session_id = ?", (session_id,))
        row = cursor.fetchone()
        if row:
            set_clause = ",\n                    ".join(f"{column} = ?" for column in updates)
            params = list(updates.values()) + [session_id]
            cursor.execute(
                f"""
                UPDATE leads
                SET {set_clause},
                    last_seen = CURRENT_TIMESTAMP
                WHERE session_id = ?
                """,
                tuple(params),
            )
        else:
            cursor.execute(
                """
                INSERT INTO leads (
                    session_id,
                    bot_type,
                    status,
                    whatsapp_remote_jid,
                    whatsapp_remote_jid_alt,
                    whatsapp_sender_jid,
                    whatsapp_reply_to_jid,
                    whatsapp_gateway_tenant_id,
                    last_user_message,
                    last_bot_reply,
                    follow_up_required
                )
                VALUES (?, 'sales', 'new', ?, ?, ?, ?, ?, '', '', 0)
                """,
                (
                    session_id,
                    values["whatsapp_remote_jid"],
                    values["whatsapp_remote_jid_alt"],
                    values["whatsapp_sender_jid"],
                    values["whatsapp_reply_to_jid"],
                    values["whatsapp_gateway_tenant_id"],
                ),
            )
        conn.commit()


def find_session_id_by_whatsapp_jid(jid: str) -> str:
    """Resolve a lead by any remembered raw WhatsApp JID alias."""
    normalized_jid = normalize_text(jid)
    if not normalized_jid:
        return ""

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT session_id
            FROM leads
            WHERE whatsapp_remote_jid = ?
               OR whatsapp_remote_jid_alt = ?
               OR whatsapp_sender_jid = ?
               OR whatsapp_reply_to_jid = ?
            ORDER BY last_seen DESC, id DESC
            LIMIT 1
            """,
            (
                normalized_jid,
                normalized_jid,
                normalized_jid,
                normalized_jid,
            ),
        )
        row = cursor.fetchone()

    return str(row["session_id"]) if row and row["session_id"] else ""


def get_all_leads():
    """
    Return all leads ordered by latest activity.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                status,
                first_seen,
                last_seen,
                last_user_message,
                last_bot_reply,
                last_interaction_type,
                    promised_payment_at,
                    chat_summary,
                    auto_reply_enabled,
                    irrelevant_message_streak,
                    unclear_message_streak,
                    last_relevance_status,
                    tag_profile_updated_at,
                    follow_up_required,
                    whatsapp_push_name,
                    whatsapp_remote_jid,
                    whatsapp_remote_jid_alt,
                    whatsapp_sender_jid,
                    whatsapp_reply_to_jid,
                    whatsapp_gateway_tenant_id,
                    sales_stage,
                    lead_score,
                    lead_temperature,
                    last_intent,
                    last_objection,
                    next_best_action,
                    recommended_close_style,
                    suggested_package,
                    package_confidence,
                    team_size,
                    payment_gateway_needed,
                    courier_needed,
                    growth_intent,
                    intent_signals,
                    (
                        SELECT fp.scheduled_for
                        FROM followup_plans fp
                        WHERE fp.session_id = leads.session_id
                          AND fp.bot_type = leads.bot_type
                          AND fp.status IN ('pending', 'processing')
                          AND fp.scheduled_for IS NOT NULL
                        ORDER BY fp.scheduled_for ASC, fp.id ASC
                        LIMIT 1
                    ) AS next_followup_at,
                    (
                        SELECT fp.reason
                        FROM followup_plans fp
                        WHERE fp.session_id = leads.session_id
                          AND fp.bot_type = leads.bot_type
                          AND fp.status IN ('pending', 'processing')
                          AND fp.scheduled_for IS NOT NULL
                        ORDER BY fp.scheduled_for ASC, fp.id ASC
                        LIMIT 1
                    ) AS next_followup_reason
            FROM leads
            ORDER BY last_seen DESC, id DESC
        """)

        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def get_leads_page(
    page: int = 1,
    limit: int = 25,
    status: str = "",
    bot_type: str = "",
    tag: str = "",
    search: str = "",
    follow_up_required=None,
    sales_stage: str = "",
    lead_temperature: str = "",
    last_objection: str = "",
    sort_by: str = "",
):
    page = max(int(page or 1), 1)
    limit = max(min(int(limit or 25), 100), 1)
    offset = (page - 1) * limit

    status = normalize_text(status or "")
    bot_type = normalize_text(bot_type or "")
    tag = normalize_text(tag or "").lower()
    search = normalize_text(search or "")
    sales_stage = normalize_text(sales_stage or "").lower()
    lead_temperature = normalize_text(lead_temperature or "").lower()
    last_objection = normalize_text(last_objection or "").lower()
    sort_by = normalize_text(sort_by or "").lower()

    where_clauses = ["1=1"]
    params = []

    if status:
        where_clauses.append("l.status = ?")
        params.append(status)

    if bot_type:
        where_clauses.append("l.bot_type = ?")
        params.append(bot_type)

    if tag:
        where_clauses.append("""
            EXISTS (
                SELECT 1
                FROM lead_tags lt
                WHERE lt.session_id = l.session_id
                  AND lt.tag_name = ?
            )
        """)
        params.append(tag)

    if sales_stage:
        where_clauses.append("LOWER(COALESCE(l.sales_stage, '')) = ?")
        params.append(sales_stage)

    if lead_temperature:
        where_clauses.append("LOWER(COALESCE(l.lead_temperature, '')) = ?")
        params.append(lead_temperature)

    if last_objection:
        where_clauses.append("LOWER(COALESCE(l.last_objection, '')) = ?")
        params.append(last_objection)

    if search:
        like_value = f"%{search}%"
        where_clauses.append("""
            (
                l.session_id LIKE ?
                OR COALESCE(l.last_user_message, '') LIKE ?
                OR COALESCE(l.chat_summary, '') LIKE ?
                OR COALESCE(l.sales_stage, '') LIKE ?
                OR COALESCE(l.last_objection, '') LIKE ?
                OR COALESCE(l.next_best_action, '') LIKE ?
            )
        """)
        params.extend([like_value, like_value, like_value, like_value, like_value, like_value])

    if follow_up_required is not None:
        where_clauses.append("l.follow_up_required = ?")
        params.append(1 if int(follow_up_required) else 0)

    where_sql = " AND ".join(where_clauses)
    order_by_sql = {
        "lead_score_desc": "COALESCE(l.lead_score, 0) DESC, l.last_seen DESC, l.id DESC",
        "lead_score_asc": "COALESCE(l.lead_score, 0) ASC, l.last_seen DESC, l.id DESC",
        "next_followup_asc": """
            CASE WHEN (
                SELECT fp.scheduled_for
                FROM followup_plans fp
                WHERE fp.session_id = l.session_id
                  AND fp.bot_type = l.bot_type
                  AND fp.status IN ('pending', 'processing')
                  AND fp.scheduled_for IS NOT NULL
                ORDER BY fp.scheduled_for ASC, fp.id ASC
                LIMIT 1
            ) IS NULL THEN 1 ELSE 0 END,
            (
                SELECT fp.scheduled_for
                FROM followup_plans fp
                WHERE fp.session_id = l.session_id
                  AND fp.bot_type = l.bot_type
                  AND fp.status IN ('pending', 'processing')
                  AND fp.scheduled_for IS NOT NULL
                ORDER BY fp.scheduled_for ASC, fp.id ASC
                LIMIT 1
            ) ASC,
            l.last_seen DESC, l.id DESC
        """,
        "promised_payment_asc": """
            CASE WHEN COALESCE(l.promised_payment_at, '') = '' THEN 1 ELSE 0 END,
            l.promised_payment_at ASC,
            l.last_seen DESC, l.id DESC
        """,
        "last_seen_asc": "l.last_seen ASC, l.id ASC",
        "last_seen_desc": "l.last_seen DESC, l.id DESC",
    }.get(sort_by, "l.last_seen DESC, l.id DESC")

    base_select = f"""
        FROM leads l
        LEFT JOIN handoff_sessions hs
            ON hs.session_id = l.session_id
           AND hs.is_handoff_active = 1
        WHERE {where_sql}
    """

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute(f"SELECT COUNT(*) AS total {base_select}", params)
        total = int(cursor.fetchone()["total"])

        cursor.execute(f"""
            SELECT
                l.id,
                l.session_id,
                l.bot_type,
                l.status,
                l.first_seen,
                l.last_seen,
                l.last_user_message,
                l.last_bot_reply,
                l.last_interaction_type,
                l.promised_payment_at,
                l.chat_summary,
                l.auto_reply_enabled,
                l.irrelevant_message_streak,
                l.unclear_message_streak,
                l.last_relevance_status,
                l.tag_profile_updated_at,
                l.follow_up_required,
                l.whatsapp_push_name,
                l.whatsapp_remote_jid,
                l.whatsapp_remote_jid_alt,
                l.whatsapp_sender_jid,
                l.whatsapp_reply_to_jid,
                l.whatsapp_gateway_tenant_id,
                l.sales_stage,
                l.lead_score,
                l.lead_temperature,
                l.last_intent,
                l.last_objection,
                l.next_best_action,
                l.recommended_close_style,
                l.suggested_package,
                l.package_confidence,
                l.team_size,
                l.payment_gateway_needed,
                l.courier_needed,
                l.growth_intent,
                l.intent_signals,
                (
                    SELECT fp.scheduled_for
                    FROM followup_plans fp
                    WHERE fp.session_id = l.session_id
                      AND fp.bot_type = l.bot_type
                      AND fp.status IN ('pending', 'processing')
                      AND fp.scheduled_for IS NOT NULL
                    ORDER BY fp.scheduled_for ASC, fp.id ASC
                    LIMIT 1
                ) AS next_followup_at,
                (
                    SELECT fp.reason
                    FROM followup_plans fp
                    WHERE fp.session_id = l.session_id
                      AND fp.bot_type = l.bot_type
                      AND fp.status IN ('pending', 'processing')
                      AND fp.scheduled_for IS NOT NULL
                    ORDER BY fp.scheduled_for ASC, fp.id ASC
                    LIMIT 1
                ) AS next_followup_reason,
                CASE
                    WHEN hs.session_id IS NOT NULL THEN 'active'
                    ELSE NULL
                END AS handoff_status
            {base_select}
            ORDER BY {order_by_sql}
            LIMIT ? OFFSET ?
        """, [*params, limit, offset])

        rows = cursor.fetchall()

    items = [dict(row) for row in rows]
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
        "filters": {
            "status": status or None,
            "bot_type": bot_type or None,
            "tag": tag or None,
            "search": search or None,
            "follow_up_required": follow_up_required,
            "sales_stage": sales_stage or None,
            "lead_temperature": lead_temperature or None,
            "last_objection": last_objection or None,
            "sort_by": sort_by or None,
        },
    }


def get_lead_by_session(session_id: str):
    """
    Return one lead by session_id.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                status,
                first_seen,
                last_seen,
                last_user_message,
                last_bot_reply,
                last_interaction_type,
                    promised_payment_at,
                    chat_summary,
                    auto_reply_enabled,
                    irrelevant_message_streak,
                    unclear_message_streak,
                    last_relevance_status,
                    tag_profile_updated_at,
                    follow_up_required,
                    whatsapp_push_name,
                    whatsapp_remote_jid,
                    whatsapp_remote_jid_alt,
                    whatsapp_sender_jid,
                    whatsapp_reply_to_jid,
                    whatsapp_gateway_tenant_id,
                    sales_stage,
                    lead_score,
                    lead_temperature,
                    last_intent,
                    last_objection,
                    next_best_action,
                    recommended_close_style,
                    suggested_package,
                    package_confidence,
                    team_size,
                    payment_gateway_needed,
                    courier_needed,
                    growth_intent,
                    intent_signals,
                    (
                        SELECT fp.scheduled_for
                        FROM followup_plans fp
                        WHERE fp.session_id = leads.session_id
                          AND fp.bot_type = leads.bot_type
                          AND fp.status IN ('pending', 'processing')
                          AND fp.scheduled_for IS NOT NULL
                        ORDER BY fp.scheduled_for ASC, fp.id ASC
                        LIMIT 1
                    ) AS next_followup_at,
                    (
                        SELECT fp.reason
                        FROM followup_plans fp
                        WHERE fp.session_id = leads.session_id
                          AND fp.bot_type = leads.bot_type
                          AND fp.status IN ('pending', 'processing')
                          AND fp.scheduled_for IS NOT NULL
                        ORDER BY fp.scheduled_for ASC, fp.id ASC
                        LIMIT 1
                    ) AS next_followup_reason
            FROM leads
            WHERE session_id = ?
        """, (session_id,))

        row = cursor.fetchone()

    return dict(row) if row else None


def mark_followup_required(session_id: str, required: int = 1) -> bool:
    """
    Mark whether follow-up is required for a lead.
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE leads
            SET follow_up_required = ?
            WHERE session_id = ?
        """, (required, session_id))

        conn.commit()
        return cursor.rowcount > 0


def update_lead_status(session_id: str, status: str) -> bool:
    """
    Update lead status.
    Expected statuses:
    - new
    - active
    - cold
    - converted
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE leads
            SET status = ?
            WHERE session_id = ?
        """, (status, session_id))

        conn.commit()
        return cursor.rowcount > 0


def update_lead_chat_summary(session_id: str, chat_summary: str) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE leads
            SET chat_summary = ?,
                tag_profile_updated_at = CURRENT_TIMESTAMP
            WHERE session_id = ?
        """, (chat_summary, session_id))

        conn.commit()
        return cursor.rowcount > 0


def set_auto_reply_enabled(session_id: str, enabled: int) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE leads
            SET auto_reply_enabled = ?
            WHERE session_id = ?
        """, (1 if enabled else 0, session_id))

        conn.commit()
        return cursor.rowcount > 0


def update_promised_payment_at(session_id: str, promised_payment_at: str | None) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE leads
            SET promised_payment_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE session_id = ?
        """, (promised_payment_at or None, session_id))

        conn.commit()
        return cursor.rowcount > 0


def update_irrelevant_message_state(
    session_id: str,
    irrelevant_message_streak: int,
    last_relevance_status: str,
) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE leads
            SET irrelevant_message_streak = ?,
                last_relevance_status = ?
            WHERE session_id = ?
        """, (irrelevant_message_streak, last_relevance_status, session_id))

        conn.commit()
        return cursor.rowcount > 0


def update_unclear_message_streak(session_id: str, unclear_message_streak: int) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE leads
            SET unclear_message_streak = ?
            WHERE session_id = ?
        """, (unclear_message_streak, session_id))

        conn.commit()
        return cursor.rowcount > 0
