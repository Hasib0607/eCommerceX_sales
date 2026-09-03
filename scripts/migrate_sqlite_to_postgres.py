import os
import sqlite3


TABLES = [
    "messages",
    "training_data",
    "learning_questions",
    "lead_memory",
    "lead_memory_summaries",
    "leads",
    "follow_ups",
    "followup_plans",
    "tags",
    "lead_tags",
    "tag_feedback",
    "campaigns",
    "campaign_recipients",
    "outbound_messages",
    "processed_webhooks",
    "handoff_sessions",
    "review_queue_state",
    "review_notes",
    "realtime_events",
]


def sqlite_rows(sqlite_path: str, table_name: str):
    conn = sqlite3.connect(sqlite_path)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.cursor()
        cursor.execute(f"SELECT * FROM {table_name} ORDER BY id ASC")
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def reset_sequence(pg_cursor, table_name: str):
    pg_cursor.execute(
        f"""
        SELECT setval(
            pg_get_serial_sequence('{table_name}', 'id'),
            COALESCE((SELECT MAX(id) FROM {table_name}), 1),
            (SELECT COUNT(*) > 0 FROM {table_name})
        )
        """
    )


def migrate():
    sqlite_path = os.getenv("SQLITE_PATH", "data/bot.db").strip()
    database_url = os.getenv("DATABASE_URL", "").strip()

    if not os.path.exists(sqlite_path):
        raise SystemExit(f"SQLite file not found: {sqlite_path}")
    if not database_url:
        raise SystemExit("DATABASE_URL is required")

    from psycopg import connect
    from psycopg.rows import dict_row

    pg_conn = connect(database_url, row_factory=dict_row)
    pg_conn.autocommit = False

    try:
        pg_cursor = pg_conn.cursor()
        for table_name in TABLES:
            rows = sqlite_rows(sqlite_path, table_name)
            if not rows:
                print(f"{table_name}: no rows")
                continue

            columns = list(rows[0].keys())
            quoted_columns = ", ".join(columns)
            value_placeholders = ", ".join(["%s"] * len(columns))

            pg_cursor.execute(f"TRUNCATE TABLE {table_name} RESTART IDENTITY CASCADE")

            insert_query = f"""
                INSERT INTO {table_name} ({quoted_columns})
                VALUES ({value_placeholders})
            """

            for row in rows:
                values = [row[column] for column in columns]
                pg_cursor.execute(insert_query, values)

            reset_sequence(pg_cursor, table_name)
            print(f"{table_name}: migrated {len(rows)} rows")

        pg_conn.commit()
        print("Migration completed successfully.")
    except Exception:
        pg_conn.rollback()
        raise
    finally:
        pg_conn.close()


if __name__ == "__main__":
    migrate()
