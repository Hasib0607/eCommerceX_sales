import os
import sqlite3
from contextlib import contextmanager

from bot.config import DATABASE_BACKEND, DATABASE_PATH, DATABASE_URL


def is_postgres() -> bool:
    return DATABASE_BACKEND == "postgres" and bool(DATABASE_URL)


def assert_database_configuration():
    if DATABASE_BACKEND == "postgres" and not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_BACKEND is set to 'postgres' but no usable DATABASE_URL/PG* "
            "connection settings were found. Refusing to fall back to SQLite."
        )


def ensure_database_folder_exists():
    if is_postgres():
        return

    folder = os.path.dirname(DATABASE_PATH)
    if folder and not os.path.exists(folder):
        os.makedirs(folder, exist_ok=True)


def _adapt_query_for_postgres(query: str) -> str:
    return query.replace("?", "%s")


def _should_returning_id(query: str) -> bool:
    normalized = " ".join(query.strip().lower().split())
    if not normalized.startswith("insert into "):
        return False
    if " returning " in normalized:
        return False
    return True


class PostgresCursorWrapper:
    def __init__(self, cursor):
        self._cursor = cursor
        self.lastrowid = None

    def execute(self, query, params=None):
        adapted_query = _adapt_query_for_postgres(query)
        execute_params = tuple(params or [])

        if _should_returning_id(adapted_query):
            adapted_query = adapted_query.rstrip().rstrip(";") + " RETURNING id"
            self._cursor.execute(adapted_query, execute_params)
            row = self._cursor.fetchone()
            self.lastrowid = row["id"] if row and "id" in row else None
            return self

        self._cursor.execute(adapted_query, execute_params)
        self.lastrowid = getattr(self._cursor, "lastrowid", None)
        return self

    def fetchone(self):
        row = self._cursor.fetchone()
        if row is None:
            return None
        return dict(row) if not isinstance(row, dict) else row

    def fetchall(self):
        rows = self._cursor.fetchall()
        return [dict(row) if not isinstance(row, dict) else row for row in rows]

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class PostgresConnectionWrapper:
    def __init__(self, connection):
        self._connection = connection

    def cursor(self):
        return PostgresCursorWrapper(self._connection.cursor())

    def commit(self):
        return self._connection.commit()

    def rollback(self):
        return self._connection.rollback()

    def close(self):
        return self._connection.close()

    def __getattr__(self, name):
        return getattr(self._connection, name)


def _postgres_connection():
    from psycopg import connect
    from psycopg.rows import dict_row

    raw_conn = connect(DATABASE_URL, row_factory=dict_row)
    return PostgresConnectionWrapper(raw_conn)


@contextmanager
def get_connection():
    assert_database_configuration()
    ensure_database_folder_exists()

    if is_postgres():
        conn = _postgres_connection()
    else:
        conn = sqlite3.connect(DATABASE_PATH)
        conn.row_factory = sqlite3.Row

    try:
        yield conn
    finally:
        conn.close()


def ensure_column_exists(conn, table_name: str, column_name: str, column_sql: str):
    cursor = conn.cursor()

    if is_postgres():
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = ?
              AND column_name = ?
            """,
            (table_name, column_name),
        )
        if cursor.fetchone():
            return

        cursor.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}"
        )
        return

    cursor.execute(f"PRAGMA table_info({table_name})")
    columns = {row["name"] for row in cursor.fetchall()}

    if column_name in columns:
        return

    cursor.execute(
        f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}"
    )


def _id_column_sql() -> str:
    return "BIGSERIAL PRIMARY KEY" if is_postgres() else "INTEGER PRIMARY KEY AUTOINCREMENT"


def _datetime_sql() -> str:
    return "TIMESTAMP" if is_postgres() else "DATETIME"


def _table_sql(table_name: str, body: str) -> str:
    return f"CREATE TABLE IF NOT EXISTS {table_name} ({body})"


def init_db():
    dt = _datetime_sql()
    id_col = _id_column_sql()

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute(_table_sql(
            "messages",
            f"""
                id {id_col},
                bot_type TEXT NOT NULL,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_bot_session
            ON messages (bot_type, session_id, id)
        """)
        ensure_column_exists(conn, "messages", "reply_source", "TEXT")
        ensure_column_exists(conn, "messages", "prompt_variant", "TEXT")

        cursor.execute(_table_sql(
            "training_data",
            f"""
                id {id_col},
                bot_type TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_training_bot_type
            ON training_data (bot_type, id)
        """)

        ensure_column_exists(conn, "training_data", "kind", "TEXT DEFAULT 'training'")
        ensure_column_exists(conn, "training_data", "title", "TEXT")
        ensure_column_exists(conn, "training_data", "status", "TEXT DEFAULT 'active'")
        ensure_column_exists(
            conn,
            "training_data",
            "updated_at",
            f"{dt} DEFAULT CURRENT_TIMESTAMP",
        )

        cursor.execute("""
            UPDATE training_data
            SET kind = COALESCE(kind, 'training'),
                status = COALESCE(status, 'active'),
                updated_at = COALESCE(updated_at, created_at)
            WHERE kind IS NULL OR status IS NULL OR updated_at IS NULL
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_training_bot_kind_status
            ON training_data (bot_type, kind, status, id)
        """)

        cursor.execute(_table_sql(
            "learning_questions",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                bot_type TEXT NOT NULL,
                user_message TEXT NOT NULL,
                bot_reply TEXT,
                reply_source TEXT,
                status TEXT DEFAULT 'open',
                gap_reason TEXT,
                manual_answer TEXT,
                training_content TEXT,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP,
                resolved_at {dt}
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_learning_questions_status
            ON learning_questions (status, bot_type, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_learning_questions_session
            ON learning_questions (session_id, bot_type, id)
        """)

        cursor.execute(_table_sql(
            "lead_memory",
            f"""
                id {id_col},
                session_id TEXT UNIQUE NOT NULL,
                bot_type TEXT NOT NULL,
                business_name TEXT,
                business_type TEXT,
                sku_count INTEGER,
                team_size INTEGER,
                platform_status TEXT,
                budget_concern TEXT,
                suggested_package TEXT,
                package_confidence TEXT,
                pricing_sent INTEGER DEFAULT 0,
                demo_sent INTEGER DEFAULT 0,
                call_requested INTEGER DEFAULT 0,
                office_visit_intent INTEGER DEFAULT 0,
                payment_intent INTEGER DEFAULT 0,
                payment_gateway_needed INTEGER DEFAULT 0,
                courier_needed INTEGER DEFAULT 0,
                growth_intent INTEGER DEFAULT 0,
                sales_stage TEXT DEFAULT 'new',
                lead_score INTEGER DEFAULT 0,
                lead_temperature TEXT DEFAULT 'cold',
                last_intent TEXT,
                last_objection TEXT,
                next_best_action TEXT,
                recommended_close_style TEXT,
                intent_signals TEXT,
                reference_shared INTEGER DEFAULT 0,
                custom_design_interest INTEGER DEFAULT 0,
                hosting_concern INTEGER DEFAULT 0,
                tech_concern INTEGER DEFAULT 0,
                customer_name TEXT,
                gender_hint TEXT,
                last_missing_info TEXT,
                summary_snapshot TEXT,
                expires_at {dt},
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_lead_memory_expiry
            ON lead_memory (expires_at, bot_type, id)
        """)

        cursor.execute(_table_sql(
            "lead_memory_summaries",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                bot_type TEXT NOT NULL,
                summary_text TEXT NOT NULL,
                source_period_start {dt},
                source_period_end {dt},
                expires_at {dt},
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_lead_memory_summary_expiry
            ON lead_memory_summaries (session_id, bot_type, expires_at, id)
        """)

        cursor.execute(_table_sql(
            "lead_comments",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                comment TEXT NOT NULL,
                created_by_uid TEXT,
                created_by_name TEXT,
                created_by_role TEXT,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_lead_comments_session
            ON lead_comments (session_id, created_at, id)
        """)

        cursor.execute(_table_sql(
            "leads",
            f"""
                id {id_col},
                session_id TEXT UNIQUE NOT NULL,
                bot_type TEXT NOT NULL,
                status TEXT DEFAULT 'new',
                first_seen {dt} DEFAULT CURRENT_TIMESTAMP,
                last_seen {dt} DEFAULT CURRENT_TIMESTAMP,
                last_user_message TEXT,
                last_bot_reply TEXT,
                follow_up_required INTEGER DEFAULT 0,
                whatsapp_push_name TEXT,
                whatsapp_remote_jid TEXT,
                whatsapp_remote_jid_alt TEXT,
                whatsapp_sender_jid TEXT,
                whatsapp_reply_to_jid TEXT,
                whatsapp_gateway_tenant_id TEXT,
                sales_stage TEXT DEFAULT 'new',
                lead_score INTEGER DEFAULT 0,
                lead_temperature TEXT DEFAULT 'cold',
                last_intent TEXT,
                last_objection TEXT,
                next_best_action TEXT,
                recommended_close_style TEXT,
                suggested_package TEXT,
                package_confidence TEXT,
                team_size INTEGER,
                payment_gateway_needed INTEGER DEFAULT 0,
                courier_needed INTEGER DEFAULT 0,
                growth_intent INTEGER DEFAULT 0,
                intent_signals TEXT
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_bot_type
            ON leads (bot_type, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_last_seen
            ON leads (last_seen)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_status_last_seen
            ON leads (status, last_seen, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_status_bot_last_seen
            ON leads (status, bot_type, last_seen, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_followup_last_seen
            ON leads (follow_up_required, last_seen, id)
        """)
        ensure_column_exists(conn, "leads", "last_interaction_type", "TEXT")
        ensure_column_exists(conn, "leads", "promised_payment_at", dt)
        ensure_column_exists(conn, "leads", "chat_summary", "TEXT")
        ensure_column_exists(conn, "leads", "tag_profile_updated_at", dt)
        ensure_column_exists(conn, "leads", "auto_reply_enabled", "INTEGER DEFAULT 1")
        ensure_column_exists(conn, "leads", "irrelevant_message_streak", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "leads", "last_relevance_status", "TEXT")
        ensure_column_exists(conn, "leads", "unclear_message_streak", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "leads", "whatsapp_push_name", "TEXT")
        ensure_column_exists(conn, "leads", "whatsapp_remote_jid", "TEXT")
        ensure_column_exists(conn, "leads", "whatsapp_remote_jid_alt", "TEXT")
        ensure_column_exists(conn, "leads", "whatsapp_sender_jid", "TEXT")
        ensure_column_exists(conn, "leads", "whatsapp_reply_to_jid", "TEXT")
        ensure_column_exists(conn, "leads", "whatsapp_gateway_tenant_id", "TEXT")
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_whatsapp_remote_jid
            ON leads (whatsapp_remote_jid)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_whatsapp_remote_jid_alt
            ON leads (whatsapp_remote_jid_alt)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_whatsapp_sender_jid
            ON leads (whatsapp_sender_jid)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_leads_whatsapp_reply_to_jid
            ON leads (whatsapp_reply_to_jid)
        """)
        ensure_column_exists(conn, "leads", "sales_stage", "TEXT DEFAULT 'new'")
        ensure_column_exists(conn, "leads", "lead_score", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "leads", "lead_temperature", "TEXT DEFAULT 'cold'")
        ensure_column_exists(conn, "leads", "last_intent", "TEXT")
        ensure_column_exists(conn, "leads", "last_objection", "TEXT")
        ensure_column_exists(conn, "leads", "next_best_action", "TEXT")
        ensure_column_exists(conn, "leads", "recommended_close_style", "TEXT")
        ensure_column_exists(conn, "leads", "suggested_package", "TEXT")
        ensure_column_exists(conn, "leads", "package_confidence", "TEXT")
        ensure_column_exists(conn, "leads", "team_size", "INTEGER")
        ensure_column_exists(conn, "leads", "payment_gateway_needed", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "leads", "courier_needed", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "leads", "growth_intent", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "leads", "intent_signals", "TEXT")

        ensure_column_exists(conn, "lead_memory", "sales_stage", "TEXT DEFAULT 'new'")
        ensure_column_exists(conn, "lead_memory", "lead_score", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "lead_memory", "lead_temperature", "TEXT DEFAULT 'cold'")
        ensure_column_exists(conn, "lead_memory", "last_intent", "TEXT")
        ensure_column_exists(conn, "lead_memory", "last_objection", "TEXT")
        ensure_column_exists(conn, "lead_memory", "next_best_action", "TEXT")
        ensure_column_exists(conn, "lead_memory", "recommended_close_style", "TEXT")
        ensure_column_exists(conn, "lead_memory", "team_size", "INTEGER")
        ensure_column_exists(conn, "lead_memory", "payment_gateway_needed", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "lead_memory", "courier_needed", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "lead_memory", "growth_intent", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "lead_memory", "package_confidence", "TEXT")
        ensure_column_exists(conn, "lead_memory", "intent_signals", "TEXT")
        ensure_column_exists(conn, "lead_memory", "customer_selected_package", "TEXT")
        ensure_column_exists(conn, "lead_memory", "recommended_package_snapshot", "TEXT")
        ensure_column_exists(conn, "lead_memory", "package_override_acknowledged", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "lead_memory", "package_override_warning_sent", "INTEGER DEFAULT 0")

        cursor.execute(_table_sql(
            "sales_session_agent",
            f"""
                session_id TEXT PRIMARY KEY NOT NULL,
                agent_key TEXT NOT NULL,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute(_table_sql(
            "whatsapp_chat_lists",
            f"""
                id {id_col},
                external_list_id TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                color INTEGER,
                predefined_id TEXT,
                deleted INTEGER DEFAULT 0,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_whatsapp_chat_lists_name
            ON whatsapp_chat_lists (normalized_name, deleted, id)
        """)

        cursor.execute(_table_sql(
            "whatsapp_list_memberships",
            f"""
                id {id_col},
                external_list_id TEXT NOT NULL,
                chat_id TEXT NOT NULL,
                session_id TEXT,
                association_type TEXT DEFAULT 'label_jid',
                active INTEGER DEFAULT 1,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(external_list_id, chat_id)
            """,
        ))
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_whatsapp_list_memberships_chat
            ON whatsapp_list_memberships (chat_id, active, external_list_id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_whatsapp_list_memberships_session
            ON whatsapp_list_memberships (session_id, active, external_list_id)
        """)

        cursor.execute(_table_sql(
            "sales_v2_customer_state",
            f"""
                id {id_col},
                session_id TEXT UNIQUE NOT NULL,
                user_type TEXT NOT NULL DEFAULT 'new_customer',
                payment_state TEXT NOT NULL DEFAULT 'unpaid',
                classification_reason TEXT,
                inbound_message_count INTEGER DEFAULT 0,
                rolling_summary TEXT,
                summary_base_text TEXT,
                summary_date TEXT,
                last_summarized_message_id INTEGER,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sales_v2_customer_state_type
            ON sales_v2_customer_state (user_type, payment_state, updated_at)
        """)

        cursor.execute(_table_sql(
            "sales_v2_inbound_events",
            f"""
                id {id_col},
                event_key TEXT UNIQUE NOT NULL,
                session_id TEXT NOT NULL,
                provider_message_id TEXT,
                content TEXT,
                occurred_at {dt} DEFAULT CURRENT_TIMESTAMP,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sales_v2_inbound_events_session
            ON sales_v2_inbound_events (session_id, occurred_at, id)
        """)

        cursor.execute(_table_sql(
            "sales_v2_tracking_events",
            f"""
                id {id_col},
                event_type TEXT NOT NULL,
                action TEXT,
                external_list_id TEXT,
                list_name TEXT,
                chat_id TEXT,
                session_id TEXT,
                result_summary TEXT,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sales_v2_tracking_events_created
            ON sales_v2_tracking_events (created_at, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sales_v2_tracking_events_session
            ON sales_v2_tracking_events (session_id, created_at, id)
        """)

        cursor.execute(_table_sql(
            "sales_v2_tracking_status_snapshots",
            f"""
                id {id_col},
                active_lists INTEGER DEFAULT 0,
                active_memberships INTEGER DEFAULT 0,
                tracked_customers INTEGER DEFAULT 0,
                inbound_events INTEGER DEFAULT 0,
                paid_list_names TEXT,
                partial_paid_list_names TEXT,
                semantic_summary_enabled INTEGER DEFAULT 0,
                recent_states_json TEXT,
                recent_events_json TEXT,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sales_v2_tracking_status_snapshots_created
            ON sales_v2_tracking_status_snapshots (created_at, id)
        """)

        cursor.execute(_table_sql(
            "follow_ups",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                bot_type TEXT NOT NULL,
                follow_up_message TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_followups_status
            ON follow_ups (status, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_followups_session
            ON follow_ups (session_id, bot_type, id)
        """)

        cursor.execute(_table_sql(
            "followup_plans",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                bot_type TEXT NOT NULL,
                reason TEXT NOT NULL,
                note TEXT,
                scheduled_for {dt},
                priority TEXT DEFAULT 'normal',
                status TEXT DEFAULT 'pending',
                last_followup_sent_at {dt},
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_followup_plans_session
            ON followup_plans (session_id, bot_type, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_followup_plans_status
            ON followup_plans (status, scheduled_for, id)
        """)

        cursor.execute(_table_sql(
            "lead_offers",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                bot_type TEXT DEFAULT 'sales',
                package_key TEXT,
                offer_percent INTEGER NOT NULL,
                offer_context TEXT,
                offer_step TEXT,
                lead_score INTEGER DEFAULT 0,
                message_text TEXT,
                status TEXT DEFAULT 'offered',
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_lead_offers_session
            ON lead_offers (session_id, bot_type, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_lead_offers_context
            ON lead_offers (offer_context, status, id)
        """)

        cursor.execute(_table_sql(
            "sales_content_items",
            f"""
                id {id_col},
                content_type TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT,
                video_url TEXT,
                feature_tag TEXT,
                objection_type TEXT,
                business_type TEXT,
                package_key TEXT,
                description TEXT,
                status TEXT DEFAULT 'active',
                sort_order INTEGER DEFAULT 0,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sales_content_status_type
            ON sales_content_items (status, content_type, sort_order, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sales_content_feature
            ON sales_content_items (status, feature_tag, objection_type, sort_order, id)
        """)

        cursor.execute(_table_sql(
            "tags",
            f"""
                id {id_col},
                name TEXT UNIQUE NOT NULL,
                description TEXT,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_tags_name
            ON tags (name)
        """)

        cursor.execute(_table_sql(
            "lead_tags",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                tag_name TEXT NOT NULL,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(session_id, tag_name)
            """,
        ))

        ensure_column_exists(conn, "lead_tags", "source", "TEXT DEFAULT 'manual'")
        ensure_column_exists(conn, "lead_tags", "confidence", "REAL DEFAULT 1.0")
        ensure_column_exists(conn, "lead_tags", "note", "TEXT")
        ensure_column_exists(conn, "lead_tags", "updated_at", f"{dt} DEFAULT CURRENT_TIMESTAMP")

        cursor.execute(_table_sql(
            "tag_feedback",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                tag_name TEXT NOT NULL,
                action TEXT NOT NULL,
                source TEXT NOT NULL,
                note TEXT,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_tag_feedback_session
            ON tag_feedback (session_id, created_at, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_lead_tags_session
            ON lead_tags (session_id, tag_name)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_lead_tags_tag
            ON lead_tags (tag_name, session_id)
        """)

        cursor.execute(_table_sql(
            "campaigns",
            f"""
                id {id_col},
                name TEXT NOT NULL,
                bot_type TEXT NOT NULL,
                target_tag TEXT NOT NULL,
                campaign_type TEXT NOT NULL,
                message_text TEXT NOT NULL,
                image_url TEXT,
                status TEXT DEFAULT 'draft',
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_campaigns_status
            ON campaigns (status, id)
        """)

        cursor.execute(_table_sql(
            "campaign_recipients",
            f"""
                id {id_col},
                campaign_id INTEGER NOT NULL,
                session_id TEXT NOT NULL,
                tag_name TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_campaign_recipients_campaign
            ON campaign_recipients (campaign_id, status, id)
        """)

        cursor.execute(_table_sql(
            "outbound_messages",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                bot_type TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_id INTEGER,
                message_type TEXT NOT NULL,
                message_text TEXT NOT NULL,
                image_url TEXT,
                status TEXT DEFAULT 'queued',
                provider_message_id TEXT,
                error_message TEXT,
                attempts INTEGER DEFAULT 0,
                gateway_tenant_id TEXT,
                scheduled_for {dt},
                sent_at {dt},
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))
        ensure_column_exists(conn, "outbound_messages", "gateway_tenant_id", "TEXT")

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_outbound_status
            ON outbound_messages (status, scheduled_for, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_outbound_session
            ON outbound_messages (session_id, bot_type, id)
        """)

        cursor.execute(_table_sql(
            "processed_webhooks",
            f"""
                id {id_col},
                provider TEXT NOT NULL,
                webhook_key TEXT UNIQUE NOT NULL,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_processed_webhooks_key
            ON processed_webhooks (webhook_key)
        """)

        cursor.execute(_table_sql(
            "app_settings",
            f"""
                id {id_col},
                setting_key TEXT UNIQUE NOT NULL,
                setting_value TEXT NOT NULL,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_app_settings_key
            ON app_settings (setting_key)
        """)

        cursor.execute(_table_sql(
            "reply_feedback",
            f"""
                id {id_col},
                message_id INTEGER UNIQUE NOT NULL,
                session_id TEXT NOT NULL,
                bot_type TEXT NOT NULL,
                prompt_variant TEXT,
                verdict TEXT NOT NULL,
                note TEXT,
                reply_excerpt TEXT,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_session
            ON reply_feedback (session_id, bot_type, id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_bot_verdict
            ON reply_feedback (bot_type, verdict, id)
        """)
        ensure_column_exists(conn, "reply_feedback", "prompt_variant", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "preferred_reply", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "user_excerpt", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "intent_key", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "objection_type", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "sales_stage", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "lead_score", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "reply_feedback", "next_best_action", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "original_topic_key", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "wrong_intent_key", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "wrong_topic_key", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "corrected_intent_key", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "corrected_topic_key", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "misunderstanding_note", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "feedback_use_mode", "TEXT DEFAULT 'guidance'")
        ensure_column_exists(conn, "reply_feedback", "approval_status", "TEXT DEFAULT 'pending'")
        ensure_column_exists(conn, "reply_feedback", "approval_note", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "approved_by", "TEXT")
        ensure_column_exists(conn, "reply_feedback", "approved_at", dt)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_intent
            ON reply_feedback (bot_type, intent_key, id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_stage
            ON reply_feedback (bot_type, sales_stage, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_corrected_intent
            ON reply_feedback (bot_type, corrected_intent_key, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_corrected_topic
            ON reply_feedback (bot_type, corrected_topic_key, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_wrong_intent
            ON reply_feedback (bot_type, wrong_intent_key, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_wrong_topic
            ON reply_feedback (bot_type, wrong_topic_key, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reply_feedback_approval_status
            ON reply_feedback (bot_type, approval_status, id)
        """)

        cursor.execute(_table_sql(
            "handoff_sessions",
            f"""
                id {id_col},
                session_id TEXT UNIQUE NOT NULL,
                bot_type TEXT NOT NULL,
                is_handoff_active INTEGER DEFAULT 0,
                reason TEXT,
                assigned_to TEXT,
                trigger_category TEXT,
                trigger_message TEXT,
                triggered_from_stage TEXT,
                lead_score_at_handoff INTEGER DEFAULT 0,
                suggested_package TEXT,
                last_objection TEXT,
                next_best_action TEXT,
                recommended_closer_action TEXT,
                closer_brief TEXT,
                sla_deadline_at {dt},
                activated_at {dt},
                resolved_at {dt},
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_handoff_session
            ON handoff_sessions (session_id, is_handoff_active)
        """)

        ensure_column_exists(conn, "handoff_sessions", "reason", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "assigned_to", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "trigger_category", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "trigger_message", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "triggered_from_stage", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "lead_score_at_handoff", "INTEGER DEFAULT 0")
        ensure_column_exists(conn, "handoff_sessions", "suggested_package", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "last_objection", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "next_best_action", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "recommended_closer_action", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "closer_brief", "TEXT")
        ensure_column_exists(conn, "handoff_sessions", "sla_deadline_at", dt)
        ensure_column_exists(conn, "handoff_sessions", "activated_at", dt)
        ensure_column_exists(conn, "handoff_sessions", "resolved_at", dt)
        ensure_column_exists(conn, "handoff_sessions", "reminder_sent_at", dt)
        ensure_column_exists(
            conn,
            "handoff_sessions",
            "updated_at",
            f"{dt} DEFAULT CURRENT_TIMESTAMP",
        )

        cursor.execute(_table_sql(
            "manual_takeovers",
            f"""
                id {id_col},
                session_id TEXT UNIQUE NOT NULL,
                bot_type TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                last_manual_message_id TEXT,
                last_manual_message_text TEXT,
                last_manual_message_at {dt} NOT NULL,
                last_customer_message_at {dt},
                expires_at {dt} NOT NULL,
                released_at {dt},
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_manual_takeovers_active_expiry
            ON manual_takeovers (is_active, expires_at)
        """)
        ensure_column_exists(conn, "manual_takeovers", "last_customer_message_at", dt)

        cursor.execute(_table_sql(
            "review_queue_state",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                queue_type TEXT NOT NULL,
                status TEXT DEFAULT 'open',
                assigned_to TEXT,
                resolved_at {dt},
                created_at {dt} DEFAULT CURRENT_TIMESTAMP,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(session_id, queue_type)
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_review_queue_state_queue
            ON review_queue_state (queue_type, status, updated_at, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_review_queue_state_session
            ON review_queue_state (session_id, queue_type)
        """)

        ensure_column_exists(conn, "review_queue_state", "status", "TEXT DEFAULT 'open'")
        ensure_column_exists(conn, "review_queue_state", "assigned_to", "TEXT")
        ensure_column_exists(conn, "review_queue_state", "resolved_at", dt)
        ensure_column_exists(
            conn,
            "review_queue_state",
            "updated_at",
            f"{dt} DEFAULT CURRENT_TIMESTAMP",
        )

        cursor.execute(_table_sql(
            "review_notes",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                queue_type TEXT,
                note TEXT NOT NULL,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_review_notes_session
            ON review_notes (session_id, created_at, id)
        """)

        cursor.execute(_table_sql(
            "realtime_events",
            f"""
                id {id_col},
                event_name TEXT NOT NULL,
                session_id TEXT,
                payload TEXT,
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_realtime_events_id
            ON realtime_events (id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_realtime_events_session
            ON realtime_events (session_id, id)
        """)

        cursor.execute(_table_sql(
            "incoming_message_buffer",
            f"""
                id {id_col},
                session_id TEXT NOT NULL,
                bot_type TEXT NOT NULL,
                content TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_incoming_message_buffer_status
            ON incoming_message_buffer (status, created_at, id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_incoming_message_buffer_session
            ON incoming_message_buffer (session_id, bot_type, status, id)
        """)

        ensure_column_exists(conn, "incoming_message_buffer", "status", "TEXT DEFAULT 'pending'")

        cursor.execute(_table_sql(
            "customer_chat_presence",
            f"""
                session_id TEXT PRIMARY KEY NOT NULL,
                bot_type TEXT,
                composing INTEGER NOT NULL DEFAULT 0,
                recording INTEGER NOT NULL DEFAULT 0,
                updated_at {dt} DEFAULT CURRENT_TIMESTAMP
            """,
        ))

        conn.commit()
