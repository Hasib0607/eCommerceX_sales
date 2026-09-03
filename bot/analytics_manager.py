from __future__ import annotations

from bot.db import get_connection, is_postgres
from bot.utils import normalize_text

SALES_STAGE_ORDER = [
    "new",
    "exploring",
    "qualified",
    "package_recommended",
    "price_discussed",
    "objection",
    "hot_lead",
    "handoff_needed",
    "converted",
    "lost",
    "followup",
]


def _normalize_date_start(value: str | None) -> str | None:
    text = normalize_text(value or "")
    if not text:
        return None
    if len(text) == 10:
        return f"{text} 00:00:00"
    return text


def _normalize_date_end(value: str | None) -> str | None:
    text = normalize_text(value or "")
    if not text:
        return None
    if len(text) == 10:
        return f"{text} 23:59:59"
    return text


def _date_filter(column: str, date_from: str | None, date_to: str | None):
    clauses = []
    params = []

    if date_from:
        clauses.append(f"{column} >= ?")
        params.append(_normalize_date_start(date_from))

    if date_to:
        clauses.append(f"{column} <= ?")
        params.append(_normalize_date_end(date_to))

    if not clauses:
        return "1=1", []

    return " AND ".join(clauses), params


def get_lead_source_behavior(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("first_seen", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                bot_type,
                COUNT(*) AS total_leads,
                SUM(CASE WHEN status = 'new' THEN 1 ELSE 0 END) AS new_leads,
                SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_leads,
                SUM(CASE WHEN status = 'cold' THEN 1 ELSE 0 END) AS cold_leads,
                SUM(CASE WHEN status = 'converted' THEN 1 ELSE 0 END) AS converted_leads
            FROM leads
            WHERE {where_sql}
            GROUP BY bot_type
            ORDER BY total_leads DESC, bot_type ASC
            """,
            params,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
    }


def get_tag_distribution(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("lt.created_at", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                lt.tag_name,
                COUNT(*) AS assignment_count,
                COUNT(DISTINCT lt.session_id) AS lead_count
            FROM lead_tags lt
            WHERE {where_sql}
            GROUP BY lt.tag_name
            ORDER BY lead_count DESC, lt.tag_name ASC
            """,
            params,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
    }


def get_conversion_by_tag(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("l.last_seen", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                lt.tag_name,
                COUNT(DISTINCT lt.session_id) AS tagged_leads,
                COUNT(DISTINCT CASE WHEN l.status = 'converted' THEN l.session_id END) AS converted_leads
            FROM lead_tags lt
            INNER JOIN leads l
                ON l.session_id = lt.session_id
            WHERE {where_sql}
            GROUP BY lt.tag_name
            ORDER BY converted_leads DESC, tagged_leads DESC, lt.tag_name ASC
            """,
            params,
        )
        rows = []
        for row in cursor.fetchall():
            item = dict(row)
            tagged = int(item["tagged_leads"] or 0)
            converted = int(item["converted_leads"] or 0)
            item["conversion_rate"] = round((converted / tagged), 4) if tagged > 0 else 0
            rows.append(item)

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
    }


def get_followup_performance(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("created_at", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS total_plans,
                SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending,
                SUM(CASE WHEN status = 'processing' THEN 1 ELSE 0 END) AS processing,
                SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done,
                SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled,
                SUM(CASE WHEN last_followup_sent_at IS NOT NULL THEN 1 ELSE 0 END) AS sent_count,
                SUM(
                    CASE
                        WHEN status = 'pending'
                         AND scheduled_for IS NOT NULL
                         AND scheduled_for <= CURRENT_TIMESTAMP
                        THEN 1 ELSE 0
                    END
                ) AS due_count
            FROM followup_plans
            WHERE {where_sql}
            """,
            params,
        )
        summary = dict(cursor.fetchone())

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "summary": summary,
        "status_values": ["pending", "processing", "done", "cancelled"],
    }


def get_reply_source_breakdown(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("created_at", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                reply_source,
                COUNT(*) AS total
            FROM learning_questions
            WHERE {where_sql}
            GROUP BY reply_source
            ORDER BY total DESC, reply_source ASC
            """,
            params,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
        "reply_source_values": ["static", "llm", "fallback"],
    }


def get_campaign_performance(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("c.created_at", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                c.id,
                c.name,
                c.bot_type,
                c.target_tag,
                c.campaign_type,
                c.status,
                c.created_at,
                COUNT(DISTINCT cr.id) AS recipient_count,
                COUNT(DISTINCT CASE WHEN cr.status = 'sent' THEN cr.id END) AS recipient_sent_count,
                COUNT(DISTINCT om.id) AS outbound_count,
                COUNT(DISTINCT CASE WHEN om.status = 'sent' THEN om.id END) AS outbound_sent_count,
                COUNT(DISTINCT CASE WHEN om.status = 'failed' THEN om.id END) AS outbound_failed_count
            FROM campaigns c
            LEFT JOIN campaign_recipients cr
                ON cr.campaign_id = c.id
            LEFT JOIN outbound_messages om
                ON om.source_type = 'campaign'
               AND om.source_id = c.id
            WHERE {where_sql}
            GROUP BY c.id, c.name, c.bot_type, c.target_tag, c.campaign_type, c.status, c.created_at
            ORDER BY c.id DESC
            """,
            params,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
        "campaign_status_values": ["draft", "queued", "sent", "cancelled"],
    }


def get_unresolved_learning_trends(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("created_at", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                DATE(created_at) AS day,
                COUNT(*) AS open_count
            FROM learning_questions
            WHERE status = 'open'
              AND {where_sql}
            GROUP BY DATE(created_at)
            ORDER BY day ASC
            """,
            params,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
        "status_values": ["open", "resolved"],
    }


def get_sales_stage_funnel(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("last_seen", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                COALESCE(NULLIF(TRIM(sales_stage), ''), 'new') AS sales_stage,
                COUNT(*) AS lead_count,
                SUM(CASE WHEN COALESCE(lead_temperature, 'cold') = 'hot' THEN 1 ELSE 0 END) AS hot_count,
                SUM(CASE WHEN COALESCE(lead_temperature, 'cold') = 'warm' THEN 1 ELSE 0 END) AS warm_count,
                SUM(CASE WHEN status = 'converted' THEN 1 ELSE 0 END) AS converted_count
            FROM leads
            WHERE {where_sql}
            GROUP BY COALESCE(NULLIF(TRIM(sales_stage), ''), 'new')
            """,
            params,
        )
        raw_rows = [dict(row) for row in cursor.fetchall()]

        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS total_leads,
                SUM(CASE WHEN status = 'converted' THEN 1 ELSE 0 END) AS converted_leads,
                SUM(CASE WHEN COALESCE(lead_temperature, 'cold') = 'hot' THEN 1 ELSE 0 END) AS hot_leads,
                SUM(CASE WHEN COALESCE(lead_temperature, 'cold') = 'warm' THEN 1 ELSE 0 END) AS warm_leads
            FROM leads
            WHERE {where_sql}
            """,
            params,
        )
        summary = dict(cursor.fetchone())

    row_map = {
        normalize_text(row.get("sales_stage") or "").lower() or "new": row for row in raw_rows
    }
    items = []
    for stage in SALES_STAGE_ORDER:
        row = row_map.get(stage, {})
        items.append(
            {
                "sales_stage": stage,
                "lead_count": int(row.get("lead_count") or 0),
                "hot_count": int(row.get("hot_count") or 0),
                "warm_count": int(row.get("warm_count") or 0),
                "converted_count": int(row.get("converted_count") or 0),
            }
        )

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "summary": {
            "total_leads": int(summary.get("total_leads") or 0),
            "converted_leads": int(summary.get("converted_leads") or 0),
            "hot_leads": int(summary.get("hot_leads") or 0),
            "warm_leads": int(summary.get("warm_leads") or 0),
        },
        "items": items,
        "stage_order": SALES_STAGE_ORDER,
    }


def get_sales_objection_breakdown(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("last_seen", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                LOWER(TRIM(last_objection)) AS objection_type,
                COUNT(*) AS lead_count,
                SUM(CASE WHEN COALESCE(lead_temperature, 'cold') = 'hot' THEN 1 ELSE 0 END) AS hot_count,
                SUM(CASE WHEN status = 'converted' THEN 1 ELSE 0 END) AS converted_count
            FROM leads
            WHERE {where_sql}
              AND COALESCE(TRIM(last_objection), '') <> ''
            GROUP BY LOWER(TRIM(last_objection))
            ORDER BY lead_count DESC, objection_type ASC
            """,
            params,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
    }


def get_sales_cta_performance(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("last_seen", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                LOWER(TRIM(next_best_action)) AS next_best_action,
                COUNT(*) AS lead_count,
                ROUND(AVG(COALESCE(lead_score, 0)), 2) AS avg_lead_score,
                SUM(CASE WHEN COALESCE(lead_temperature, 'cold') = 'hot' THEN 1 ELSE 0 END) AS hot_count,
                SUM(CASE WHEN status = 'converted' THEN 1 ELSE 0 END) AS converted_count
            FROM leads
            WHERE {where_sql}
              AND COALESCE(TRIM(next_best_action), '') <> ''
            GROUP BY LOWER(TRIM(next_best_action))
            ORDER BY lead_count DESC, next_best_action ASC
            """,
            params,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
    }


def get_sales_offer_analytics(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("created_at", date_from, date_to)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS total_offers,
                COUNT(DISTINCT session_id) AS unique_leads,
                ROUND(AVG(COALESCE(offer_percent, 0)), 2) AS avg_offer_percent
            FROM lead_offers
            WHERE {where_sql}
            """,
            params,
        )
        summary = dict(cursor.fetchone())

        cursor.execute(
            f"""
            SELECT
                COALESCE(NULLIF(TRIM(package_key), ''), 'unknown') AS package_key,
                COUNT(*) AS offer_count,
                COUNT(DISTINCT session_id) AS unique_leads,
                ROUND(AVG(COALESCE(offer_percent, 0)), 2) AS avg_offer_percent
            FROM lead_offers
            WHERE {where_sql}
            GROUP BY COALESCE(NULLIF(TRIM(package_key), ''), 'unknown')
            ORDER BY offer_count DESC, package_key ASC
            """,
            params,
        )
        package_rows = [dict(row) for row in cursor.fetchall()]

        cursor.execute(
            f"""
            SELECT
                COALESCE(NULLIF(TRIM(offer_context), ''), 'unspecified') AS offer_context,
                COUNT(*) AS offer_count,
                ROUND(AVG(COALESCE(offer_percent, 0)), 2) AS avg_offer_percent
            FROM lead_offers
            WHERE {where_sql}
            GROUP BY COALESCE(NULLIF(TRIM(offer_context), ''), 'unspecified')
            ORDER BY offer_count DESC, offer_context ASC
            """,
            params,
        )
        context_rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "summary": {
            "total_offers": int(summary.get("total_offers") or 0),
            "unique_leads": int(summary.get("unique_leads") or 0),
            "avg_offer_percent": float(summary.get("avg_offer_percent") or 0),
        },
        "packages": package_rows,
        "contexts": context_rows,
    }


def get_followup_timing_insights(date_from: str | None = None, date_to: str | None = None):
    where_sql, params = _date_filter("created_at", date_from, date_to)
    hour_bucket_expr = (
        "LPAD(EXTRACT(HOUR FROM COALESCE(last_followup_sent_at, scheduled_for))::text, 2, '0') || ':00'"
        if is_postgres()
        else "strftime('%H:00', COALESCE(last_followup_sent_at, scheduled_for))"
    )

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT
                {hour_bucket_expr} AS hour_bucket,
                COUNT(*) AS total_count,
                SUM(CASE WHEN last_followup_sent_at IS NOT NULL THEN 1 ELSE 0 END) AS sent_count,
                SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done_count
            FROM followup_plans
            WHERE {where_sql}
              AND COALESCE(last_followup_sent_at, scheduled_for) IS NOT NULL
            GROUP BY {hour_bucket_expr}
            ORDER BY hour_bucket ASC
            """,
            params,
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {
        "date_range": {
            "date_from": date_from or None,
            "date_to": date_to or None,
        },
        "items": rows,
    }
