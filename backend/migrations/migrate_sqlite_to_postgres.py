"""Safe, idempotent SQLite -> Neon PostgreSQL (+ optional PostGIS) migration.

Usage:
  # Set DATABASE_URL in environment or backend/.env (never commit secrets)
  python -m migrations.migrate_sqlite_to_postgres

- Reads backend/data/smartcrop.db in READ-ONLY mode (never modifies or deletes SQLite).
- Normalizes Neon postgres:// / postgresql:// URLs to postgresql+psycopg://.
- Enables PostGIS + GIST indexes when available on Neon; falls back to pure SQLAlchemy
  PostgreSQL schema if PostGIS is unavailable on the target database.
- Migrates all 19 tables in foreign-key dependency order, preserving exact IDs.
- Resets PostgreSQL SERIAL sequences after copy.
- Compares source and destination row counts for every table.
"""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

BACKEND_DIR = Path(__file__).resolve().parent.parent
SCHEMA_SQL_PATH = BACKEND_DIR / "migrations" / "001_postgis_schema.sql"
DEFAULT_SQLITE_PATH = BACKEND_DIR / "data" / "smartcrop.db"

# Foreign-key safe table order (all 19 tables)
TABLE_ORDER = [
    "states",
    "districts",
    "mandals",
    "villages",
    "monitoring_stations",
    "soil_observations",
    "weather_observations",
    "climate_normals",
    "crops",
    "crop_varieties",
    "crop_calendars",
    "fertilizer_recommendations",
    "yield_records",
    "market_prices",
    "cultivation_plans",
    "cultivation_tasks",
    "data_ingestion_logs",
    "sync_job_states",
    "sync_run_reports",
]

BOOL_COLS = {
    "states": {"is_priority_region"},
    "crops": {"in_ml_model", "fits_4_month_window", "ap_suitable", "ts_suitable"},
    "crop_varieties": {"fits_4_month_window"},
    "cultivation_tasks": {"completed"},
}

JSON_COLS = {
    "monitoring_stations": {"metadata_json"},
    "soil_observations": {"raw_metadata"},
    "crops": {"seasons_json", "preferred_soil_types_json", "kc_stages_json"},
    "crop_calendars": {"tasks_json"},
    "fertilizer_recommendations": {"organic_alternatives_json"},
    "sync_run_reports": {"working_sources_json", "failed_sources_json", "quality_warnings_json"},
}


def normalize_pg_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def inspect_sqlite_counts(sqlite_path: Path) -> dict[str, int]:
    """Read-only inspection of SQLite row counts across all tables."""
    uri = f"file:{sqlite_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    counts = {}
    try:
        for tbl in TABLE_ORDER:
            counts[tbl] = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
    finally:
        conn.close()
    return counts


def check_postgis_available(engine) -> tuple[bool, str | None]:
    """Explicitly verify that PostGIS AND its geometry type are actually usable."""
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
            ver = conn.execute(text("SELECT PostGIS_Version()")).scalar()
            has_geom_type = conn.execute(
                text("SELECT 1 FROM pg_type WHERE typname = 'geometry'")
            ).scalar()
            if ver and has_geom_type:
                return True, str(ver)
    except Exception:
        pass
    return False, None


def ensure_target_schema(engine, postgis_enabled: bool) -> None:
    """Apply PostGIS SQL schema when available, otherwise pure SQLAlchemy PostgreSQL schema."""
    if postgis_enabled:
        schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
        with engine.begin() as pg_conn:
            pg_conn.exec_driver_sql(schema_sql)
    else:
        sys.path.insert(0, str(BACKEND_DIR))
        from app.db import models  # noqa: F401
        from app.db.session import Base
        Base.metadata.create_all(bind=engine)


def migrate(sqlite_path: Path, pg_url: str) -> dict:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite database not found: {sqlite_path}")
    pg_url = normalize_pg_url(pg_url)
    if not pg_url.startswith("postgresql+psycopg://"):
        raise ValueError("Target DATABASE_URL must be a PostgreSQL URL.")

    uri = f"file:{sqlite_path.as_posix()}?mode=ro"
    sq_conn = sqlite3.connect(uri, uri=True)
    sq_conn.row_factory = sqlite3.Row

    engine = create_engine(pg_url, pool_pre_ping=True, pool_size=3, max_overflow=5, pool_recycle=300)

    # 1. Verify PostGIS availability honestly (never assume CREATE EXTENSION succeeded)
    postgis_enabled, postgis_ver = check_postgis_available(engine)
    ensure_target_schema(engine, postgis_enabled)

    migrated_counts: dict[str, dict] = {}
    mismatched_tables: list[str] = []

    with engine.begin() as pg_conn:
        # Abort if any destination table already contains records (never overwrite/merge into non-empty prod DB)
        non_empty = []
        for tbl in TABLE_ORDER:
            existing_cnt = int(pg_conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0)
            if existing_cnt > 0:
                non_empty.append((tbl, existing_cnt))
        if non_empty:
            summary = ", ".join(f"{t}={c}" for t, c in non_empty)
            raise RuntimeError(
                f"Aborting migration: destination database is not empty ({summary}). "
                "Refusing to overwrite or merge into existing records."
            )

        for tbl in TABLE_ORDER:
            rows = sq_conn.execute(f"SELECT * FROM {tbl} ORDER BY id").fetchall()
            if not rows:
                pg_count = pg_conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0
                migrated_counts[tbl] = {"sqlite": 0, "postgres": int(pg_count), "match": int(pg_count) == 0}
                if int(pg_count) != 0:
                    mismatched_tables.append(tbl)
                continue

            cols = list(rows[0].keys())
            col_list = ", ".join(cols)
            bind_list = ", ".join(f":{c}" for c in cols)
            stmt = text(
                f"INSERT INTO {tbl} ({col_list}) VALUES ({bind_list}) "
                f"ON CONFLICT (id) DO NOTHING"
            )

            bool_set = BOOL_COLS.get(tbl, set())
            json_set = JSON_COLS.get(tbl, set())
            batch = []
            for r in rows:
                rec = dict(r)
                for b in bool_set:
                    if b in rec and rec[b] is not None:
                        rec[b] = bool(rec[b])
                for j in json_set:
                    if j in rec and isinstance(rec[j], (dict, list)):
                        rec[j] = json.dumps(rec[j])
                batch.append(rec)

            pg_conn.execute(stmt, batch)
            pg_conn.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {tbl}), 1), true)"
                )
            )
            pg_count = int(pg_conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0)
            matched = pg_count == len(rows)
            migrated_counts[tbl] = {"sqlite": len(rows), "postgres": pg_count, "match": matched}
            if not matched:
                mismatched_tables.append(tbl)

        gist_indexes = (
            pg_conn.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = 'public' AND indexdef ILIKE '%USING gist%'"
                )
            ).scalars().all()
            if postgis_enabled
            else []
        )

    sq_conn.close()
    return {
        "postgis_enabled": postgis_enabled,
        "postgis_version": postgis_ver,
        "gist_indexes": list(gist_indexes),
        "all_counts_matched": len(mismatched_tables) == 0,
        "mismatched_tables": mismatched_tables,
        "tables": migrated_counts,
    }


if __name__ == "__main__":
    load_dotenv(BACKEND_DIR / ".env")
    parser = argparse.ArgumentParser(description="Migrate SmartCrop SQLite DB to Neon PostgreSQL.")
    parser.add_argument("--sqlite", type=Path, default=DEFAULT_SQLITE_PATH)
    parser.add_argument("--pg-url", type=str, default=os.getenv("DATABASE_URL", ""))
    args = parser.parse_args()
    if not args.pg_url:
        print("ERROR: DATABASE_URL is not set in environment or backend/.env.", file=sys.stderr)
        sys.exit(2)
    report = migrate(args.sqlite, args.pg_url)
    print(json.dumps(report, indent=2))
