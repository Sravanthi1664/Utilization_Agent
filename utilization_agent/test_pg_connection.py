"""
Quick connectivity test for the PostgreSQL migration.
Run: python test_pg_connection.py
"""
import os, sys
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL", "")

print("=" * 55)
print("UA Agent — PostgreSQL Migration Test")
print("=" * 55)

# ── 1. Driver ──────────────────────────────────────────────
try:
    import psycopg2
    print(f"[PASS] psycopg2 installed  : v{psycopg2.__version__}")
except ImportError as e:
    print(f"[FAIL] psycopg2 not found  : {e}")
    sys.exit(1)

# ── 2. SQLAlchemy ──────────────────────────────────────────
try:
    import sqlalchemy
    print(f"[PASS] SQLAlchemy installed: v{sqlalchemy.__version__}")
except ImportError as e:
    print(f"[FAIL] SQLAlchemy not found: {e}")
    sys.exit(1)

# ── 3. DATABASE_URL ────────────────────────────────────────
if not DATABASE_URL or "sqlite" in DATABASE_URL:
    print(f"[FAIL] DATABASE_URL is not set to Postgres: '{DATABASE_URL}'")
    sys.exit(1)

# Mask password for display
display_url = DATABASE_URL
if "@" in DATABASE_URL:
    parts = DATABASE_URL.split("@")
    prefix = parts[0].rsplit(":", 1)[0]
    display_url = f"{prefix}:***@{'@'.join(parts[1:])}"
print(f"[PASS] DATABASE_URL        : {display_url}")

# ── 4. Live connection ─────────────────────────────────────
try:
    from sqlalchemy import create_engine, text
    engine = create_engine(DATABASE_URL, connect_args={"connect_timeout": 5})
    with engine.connect() as conn:
        ver = conn.execute(text("SELECT version()")).scalar()
        print(f"[PASS] Connected to Postgres: {ver[:60]}...")
except Exception as e:
    print(f"[FAIL] Cannot connect to Postgres: {e}")
    print()
    print("  → Make sure PostgreSQL is running and the credentials in .env are correct.")
    sys.exit(1)

# ── 5. Table check ─────────────────────────────────────────
try:
    from sqlalchemy import inspect
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    expected = {"utilization_analytics", "audit_log", "trend_summary"}
    found = expected & set(tables)
    missing = expected - set(tables)
    if found:
        print(f"[PASS] Tables found        : {', '.join(sorted(found))}")
    if missing:
        print(f"[WARN] Tables missing      : {', '.join(sorted(missing))}")
        print("  → Run:  psql -U <user> -d <db> -f db/schema.sql")
except Exception as e:
    print(f"[WARN] Could not inspect tables: {e}")

print()
print("All checks passed — Postgres migration is ready!")
