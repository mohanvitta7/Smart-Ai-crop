"""Safe Incremental SQLite -> Neon PostgreSQL Migration.

Designed for when Neon already has seeded reference tables (states, districts, crops, etc.)
and partial sync_run_reports, while the 9 operational/cache tables are empty.

Guarantees:
- NEVER executes DROP, TRUNCATE, DELETE, or blind overwrites.
- Verifies reference table contents (IDs + natural keys) against SQLite.
- Preserves all existing Neon records.
- Migrates missing records in strict foreign-key order, preserving IDs where safe and
  remapping IDs + dependent FKs when collisions occur.
- Handles sync_run_reports separately (preserves Neon rows, assigns new IDs on collision).
- Atomic single transaction with automatic rollback on failure.
- Resets PostgreSQL SERIAL sequences after migration.
"""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
DEFAULT_SQLITE_PATH = BACKEND_DIR / "data" / "smartcrop.db"

REFERENCE_SPECS: list[tuple[str, tuple[str, ...]]] = [
    ("states", ("lgd_code", "name")),
    ("districts", ("lgd_code", "name")),
    ("monitoring_stations", ("provider", "station_code")),
    ("crops", ("slug",)),
    ("crop_varieties", ("crop_id", "variety_name")),
    ("crop_calendars", ("crop_id", "month_number")),
    ("fertilizer_recommendations", ("crop_id", "growth_stage")),
    ("yield_records", ("state_name", "district_name", "crop_slug", "season", "year")),
    ("sync_job_states", ("job_id",)),
]

OPERATIONAL_TABLES = [
    "mandals",
    "villages",
    "soil_observations",
    "weather_observations",
    "climate_normals",
    "market_prices",
    "cultivation_plans",
    "cultivation_tasks",
    "data_ingestion_logs",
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
    "market_commodities": {"aliases_json"},
}


def normalize_db_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _adapt_row(tbl: str, rec: dict, is_postgres: bool) -> dict:
    out = dict(rec)
    for b in BOOL_COLS.get(tbl, set()):
        if b in out and out[b] is not None:
            out[b] = bool(out[b])
    if is_postgres:
        for j in JSON_COLS.get(tbl, set()):
            if j in out and isinstance(out[j], (dict, list)):
                out[j] = json.dumps(out[j])
    return out


def _verify_reference_tables(sq_conn: sqlite3.Connection, dst_conn) -> dict:
    """Compare SQLite reference tables against destination by natural key and ID."""
    report = {}
    id_maps: dict[str, dict[int, int]] = {}
    mismatches: list[str] = []

    for tbl, nat_cols in REFERENCE_SPECS:
        col_sql = ", ".join(["id", *nat_cols])
        sq_rows = sq_conn.execute(f"SELECT {col_sql} FROM {tbl} ORDER BY id").fetchall()
        dst_rows = dst_conn.execute(text(f"SELECT {col_sql} FROM {tbl}")).mappings().all()

        dst_by_nat = {tuple(r[c] for c in nat_cols): int(r["id"]) for r in dst_rows}
        t_map: dict[int, int] = {}
        missing_in_dst = 0
        remapped = 0

        for r in sq_rows:
            nat = tuple(r[c] for c in nat_cols)
            sq_id = int(r["id"])
            dst_id = dst_by_nat.get(nat)
            if dst_id is None:
                missing_in_dst += 1
            else:
                t_map[sq_id] = dst_id
                if dst_id != sq_id:
                    remapped += 1

        id_maps[tbl] = t_map
        if missing_in_dst > 0 or remapped > 0:
            mismatches.append(f"{tbl}: missing={missing_in_dst}, id_remapped={remapped}")
        report[tbl] = {
            "sqlite": len(sq_rows),
            "destination": len(dst_rows),
            "missing_in_destination": missing_in_dst,
            "id_remapped": remapped,
        }

    return {"tables": report, "id_maps": id_maps, "mismatches": mismatches}


def _insert_row(dst_conn, tbl: str, rec: dict, include_id: bool, is_postgres: bool) -> int:
    data = {k: v for k, v in rec.items() if include_id or k != "id"}
    cols = ", ".join(data.keys())
    binds = ", ".join(f":{k}" for k in data.keys())
    if is_postgres:
        row_id = dst_conn.execute(
            text(f"INSERT INTO {tbl} ({cols}) VALUES ({binds}) RETURNING id"),
            data,
        ).scalar()
        return int(row_id)
    res = dst_conn.execute(text(f"INSERT INTO {tbl} ({cols}) VALUES ({binds})"), data)
    return int(data["id"]) if include_id else int(res.lastrowid)


def migrate_incremental(sqlite_path: Path, target_url: str) -> dict:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite source not found: {sqlite_path}")
    target_url = normalize_db_url(target_url)
    is_postgres = target_url.startswith("postgresql")

    uri = f"file:{sqlite_path.as_posix()}?mode=ro"
    sq_conn = sqlite3.connect(uri, uri=True)
    sq_conn.row_factory = sqlite3.Row

    engine = create_engine(target_url, pool_pre_ping=True)
    from app.db import models as _models  # noqa: F401
    from app.db.session import Base
    Base.metadata.create_all(bind=engine)
    dst_tables = set(inspect(engine).get_table_names())

    with engine.begin() as dst_conn:
        if is_postgres:
            sql_002 = BACKEND_DIR / "migrations" / "002_nationwide_mandi_prices.sql"
            if sql_002.exists():
                cleaned_sql = "\n".join(
                    ln for ln in sql_002.read_text(encoding="utf-8").splitlines()
                    if not ln.lstrip().startswith("--")
                )
                for stmt in cleaned_sql.split(";"):
                    s = stmt.strip()
                    if s:
                        dst_conn.execute(text(s))
            dst_tables.update({"market_locations", "market_commodities", "market_sync_logs"})

        def _migrate_table(tbl: str, natural_cols: tuple[str, ...] | None, fk_remap: dict[str, dict[int, int]] | None = None, capture_map: dict[int, int] | None = None):
            has_src = sq_conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone()
            if not has_src or tbl not in dst_tables:
                return
            sq_rows = sq_conn.execute(f"SELECT * FROM {tbl} ORDER BY id").fetchall()
            dst_ids = {int(x) for x in dst_conn.execute(text(f"SELECT id FROM {tbl}")).scalars().all()}

            existing_nats: dict[tuple, int] = {}
            if natural_cols:
                nat_sql = ", ".join(["id", *natural_cols])
                for dr in dst_conn.execute(text(f"SELECT {nat_sql} FROM {tbl}")).mappings().all():
                    existing_nats[tuple(dr[c] for c in natural_cols)] = int(dr["id"])

            inserted = 0
            skipped_dup = 0
            remapped_ids = 0
            batch_with_id: list[dict] = []
            batch_no_id: list[dict] = []

            def _flush_batch(rows_list: list[dict], with_id: bool) -> None:
                if not rows_list:
                    return
                sample = rows_list[0]
                cols = ", ".join(sample.keys())
                binds = ", ".join(f":{k}" for k in sample.keys())
                dst_conn.execute(text(f"INSERT INTO {tbl} ({cols}) VALUES ({binds})"), rows_list)
                rows_list.clear()

            for r in sq_rows:
                rec = _adapt_row(tbl, dict(r), is_postgres)
                orig_id = int(rec["id"])

                # Apply foreign key remapping if parent IDs changed
                if fk_remap:
                    for fk_col, mapping in fk_remap.items():
                        if rec.get(fk_col) is not None:
                            rec[fk_col] = mapping.get(int(rec[fk_col]), rec[fk_col])

                if natural_cols:
                    nat_key = tuple(rec[c] for c in natural_cols)
                    if nat_key in existing_nats:
                        if capture_map is not None:
                            capture_map[orig_id] = existing_nats[nat_key]
                        skipped_dup += 1
                        continue

                id_collision = orig_id in dst_ids
                if capture_map is None and len(sq_rows) > 200:
                    data = {k: v for k, v in rec.items() if (not id_collision) or k != "id"}
                    if not id_collision:
                        dst_ids.add(orig_id)
                        batch_with_id.append(data)
                        if len(batch_with_id) >= 500:
                            _flush_batch(batch_with_id, True)
                    else:
                        remapped_ids += 1
                        batch_no_id.append(data)
                        if len(batch_no_id) >= 500:
                            _flush_batch(batch_no_id, False)
                    if natural_cols:
                        existing_nats[tuple(rec[c] for c in natural_cols)] = orig_id
                    inserted += 1
                    continue

                new_id = _insert_row(dst_conn, tbl, rec, include_id=not id_collision, is_postgres=is_postgres)
                dst_ids.add(new_id)
                if id_collision:
                    remapped_ids += 1
                if natural_cols:
                    existing_nats[tuple(rec[c] for c in natural_cols)] = new_id
                if capture_map is not None:
                    capture_map[orig_id] = new_id
                inserted += 1

            _flush_batch(batch_with_id, True)
            if is_postgres and batch_no_id:
                dst_conn.execute(
                    text(
                        f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM {tbl}), 1), true)"
                    )
                )
            _flush_batch(batch_no_id, False)

            if is_postgres:
                dst_conn.execute(
                    text(
                        f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM {tbl}), 1), true)"
                    )
                )

            final_dst = int(dst_conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0)
            results[tbl] = {
                "sqlite": len(sq_rows),
                "inserted": inserted,
                "skipped_duplicate": skipped_dup,
                "remapped_ids": remapped_ids,
                "destination_final": final_dst,
            }

        results: dict[str, dict] = {}
        # Populate any empty reference tables first (supports fresh empty Neon projects)
        for ref_tbl, ref_nats in REFERENCE_SPECS:
            if int(dst_conn.execute(text(f"SELECT COUNT(*) FROM {ref_tbl}")).scalar() or 0) == 0:
                _migrate_table(ref_tbl, ref_nats)

        ref_check = _verify_reference_tables(sq_conn, dst_conn)
        district_map = ref_check["id_maps"].get("districts", {})
        station_map = ref_check["id_maps"].get("monitoring_stations", {})
        mandal_map: dict[int, int] = {}
        plan_map: dict[int, int] = {}

        # Strict FK order
        _migrate_table("mandals", ("district_id", "lgd_code"), fk_remap={"district_id": district_map}, capture_map=mandal_map)
        _migrate_table("villages", ("district_id", "name", "lgd_code"), fk_remap={"district_id": district_map, "mandal_id": mandal_map})
        _migrate_table("soil_observations", ("dedup_key",))
        _migrate_table("weather_observations", ("dedup_key",), fk_remap={"station_id": station_map})
        _migrate_table("climate_normals", ("lat_round", "lon_round", "month", "source"))
        _migrate_table("market_prices", ("state_name", "market_name", "commodity", "variety", "grade", "price_date", "source"))
        _migrate_table("market_locations", ("state", "district", "market"))
        _migrate_table("market_commodities", ("commodity",))
        _migrate_table("market_sync_logs", ("state_name", "resource_id", "started_at"))
        _migrate_table("cultivation_plans", None, capture_map=plan_map)
        _migrate_table("cultivation_tasks", None, fk_remap={"plan_id": plan_map})
        _migrate_table("data_ingestion_logs", ("source_id", "status", "started_at"))
        _migrate_table("sync_run_reports", ("job_id", "trigger_type", "started_at"))

    sq_conn.close()
    engine.dispose()
    return {
        "reference_verification": ref_check["tables"],
        "reference_mismatches": ref_check["mismatches"],
        "operational_migration": results,
    }


if __name__ == "__main__":
    load_dotenv(BACKEND_DIR / ".env")
    parser = argparse.ArgumentParser(description="Safe incremental SQLite -> Neon PostgreSQL migration.")
    parser.add_argument("--sqlite", type=Path, default=DEFAULT_SQLITE_PATH)
    parser.add_argument("--pg-url", type=str, default=os.getenv("DATABASE_URL", ""))
    args = parser.parse_args()
    if not args.pg_url:
        print("ERROR: DATABASE_URL is not set in environment or backend/.env.", file=sys.stderr)
        sys.exit(2)
    out = migrate_incremental(args.sqlite, args.pg_url)
    print(json.dumps(out, indent=2))
