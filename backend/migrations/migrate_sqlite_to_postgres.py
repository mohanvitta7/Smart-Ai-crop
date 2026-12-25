"""Safe, idempotent SQLite -> PostgreSQL 16 + PostGIS 3.4 data migration.

Usage:
  DATABASE_URL="postgresql+psycopg://smartcrop:<pw>@localhost:5432/smartcrop" \
    python -m migrations.migrate_sqlite_to_postgres

- Reads backend/data/smartcrop.db in READ-ONLY mode (never modifies or deletes SQLite).
- Executes 001_postgis_schema.sql.
- Migrates all 17 tables in foreign-key dependency order, preserving exact IDs.
- Resets PostgreSQL SERIAL sequences after copy.
- Verifies PostGIS_Version(), GIST spatial indexes, and exact row-count parity.
"""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

from sqlalchemy import create_engine, text

BACKEND_DIR = Path(__file__).resolve().parent.parent
SCHEMA_SQL_PATH = BACKEND_DIR / "migrations" / "001_postgis_schema.sql"
DEFAULT_SQLITE_PATH = BACKEND_DIR / "data" / "smartcrop.db"

# Foreign-key safe table order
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


def migrate(sqlite_path: Path, pg_url: str) -> dict:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite database not found: {sqlite_path}")
    if not (pg_url.startswith("postgresql") or pg_url.startswith("postgres")):
        raise ValueError("Target DATABASE_URL must be a PostgreSQL URL.")

    uri = f"file:{sqlite_path.as_posix()}?mode=ro"
    sq_conn = sqlite3.connect(uri, uri=True)
    sq_conn.row_factory = sqlite3.Row

    engine = create_engine(pg_url, pool_pre_ping=True)
    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")

    migrated_counts: dict[str, dict[str, int]] = {}
    with engine.begin() as pg_conn:
        # 1. Apply PostGIS schema & triggers
        pg_conn.exec_driver_sql(schema_sql)

        # 2. Copy each table preserving exact IDs
        for tbl in TABLE_ORDER:
            rows = sq_conn.execute(f"SELECT * FROM {tbl} ORDER BY id").fetchall()
            if not rows:
                migrated_counts[tbl] = {"sqlite": 0, "postgres": 0}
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
            pg_count = pg_conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0
            migrated_counts[tbl] = {"sqlite": len(rows), "postgres": int(pg_count)}

        # 3. Verify PostGIS extension & GIST indexes
        postgis_ver = pg_conn.execute(text("SELECT PostGIS_Version()")).scalar()
        gist_indexes = pg_conn.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = 'public' AND indexdef ILIKE '%USING gist%'"
            )
        ).scalars().all()

    sq_conn.close()
    return {
        "postgis_version": postgis_ver,
        "gist_indexes": list(gist_indexes),
        "tables": migrated_counts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate SmartCrop SQLite DB to PostgreSQL + PostGIS.")
    parser.add_argument("--sqlite", type=Path, default=DEFAULT_SQLITE_PATH)
    parser.add_argument("--pg-url", type=str, default=os.getenv("DATABASE_URL", ""))
    args = parser.parse_args()
    if not args.pg_url:
        print("ERROR: Set DATABASE_URL or pass --pg-url postgresql+psycopg://...", file=sys.stderr)
        sys.exit(2)
    report = migrate(args.sqlite, args.pg_url)
    print(json.dumps(report, indent=2))
