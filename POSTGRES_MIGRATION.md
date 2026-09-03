**PostgreSQL Migration**

This project now supports both SQLite and PostgreSQL.

**How backend is selected**

- If `DATABASE_URL` is set and `DATABASE_BACKEND=postgres`, the app uses PostgreSQL.
- Otherwise it falls back to SQLite using `DATABASE_PATH`.

**Recommended Railway env vars**

```env
DATABASE_BACKEND=postgres
DATABASE_URL=postgresql://USER:PASSWORD@HOST:PORT/DBNAME
```

**Install dependencies**

```bash
pip install -r requirements.txt
```

**Initialize schema**

The app already runs `init_db()` on startup, so PostgreSQL tables will be created automatically.

**Migrate existing SQLite data into PostgreSQL**

1. Keep your old SQLite file available locally, for example:

```bash
data/bot.db
```

2. Run:

```bash
SQLITE_PATH=data/bot.db DATABASE_URL='postgresql://USER:PASSWORD@HOST:PORT/DBNAME' python3 scripts/migrate_sqlite_to_postgres.py
```

**Important note**

- The migration script truncates target tables before inserting SQLite data.
- Run it only against the correct PostgreSQL database.

**Suggested Railway flow**

1. Add a PostgreSQL service in Railway
2. Copy Railway PostgreSQL connection string into `DATABASE_URL`
3. Set `DATABASE_BACKEND=postgres`
4. Deploy once so tables are created
5. Run the migration script against that database
6. Redeploy/restart app if needed

**Why this matters**

SQLite stored at `data/bot.db` is not reliable for Railway deploys because local deploy filesystem is ephemeral.
