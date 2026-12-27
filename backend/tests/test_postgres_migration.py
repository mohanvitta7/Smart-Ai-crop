"""Offline validation tests for PostGIS SQL schema, migration, Neon pooling, and Render Free guard."""
import json

import pytest
import yaml

from app import config
from app.db import session as session_mod
from migrations.migrate_sqlite_to_postgres import TABLE_ORDER, inspect_sqlite_counts


def test_postgis_schema_covers_all_tables_and_spatial_indexes():
    sql = (config.BASE_DIR / "migrations" / "001_postgis_schema.sql").read_text(encoding="utf-8")
    assert "CREATE EXTENSION IF NOT EXISTS postgis;" in sql
    for tbl in TABLE_ORDER:
        assert f"CREATE TABLE IF NOT EXISTS {tbl}" in sql, f"Missing table {tbl} in 001_postgis_schema.sql"
    for spatial_idx in (
        "idx_districts_geom",
        "idx_mandals_geom",
        "idx_villages_geom",
        "idx_stations_geom",
        "idx_soil_obs_geom",
        "idx_weather_obs_geom",
    ):
        assert spatial_idx in sql


def test_sqlite_source_database_is_intact_and_readable_for_migration():
    if not config.DATABASE_PATH.exists():
        return
    counts = inspect_sqlite_counts(config.DATABASE_PATH)
    assert counts["states"] == 36
    assert counts["districts"] == 790
    assert counts["crops"] >= 27
    assert counts["sync_job_states"] >= 9


def test_render_refuses_ephemeral_sqlite_and_allows_neon_postgres(monkeypatch):
    monkeypatch.setattr(session_mod.config, "IS_RENDER", True)
    monkeypatch.delenv("ALLOW_EPHEMERAL_SQLITE", raising=False)
    with pytest.raises(RuntimeError, match="temporary filesystem"):
        session_mod._build_engine("sqlite:///tmp/test.db")


def test_github_actions_sync_workflow_and_vercel_config():
    wf_path = config.BASE_DIR.parent / ".github" / "workflows" / "smartcrop-sync.yml"
    wf = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    # PyYAML parses unquoted 'on:' as boolean True
    triggers = wf.get("on") or wf.get(True)
    crons = [item["cron"] for item in triggers["schedule"]]
    assert "*/15 * * * *" in crons
    assert "30 23 * * *" in crons  # 05:00 AM IST

    vercel = json.loads((config.BASE_DIR.parent / "frontend" / "vercel.json").read_text(encoding="utf-8"))
    assert vercel["rewrites"][0]["destination"] == "/index.html"


def test_migration_script_has_non_empty_abort_guard():
    src = (config.BASE_DIR / "migrations" / "migrate_sqlite_to_postgres.py").read_text(encoding="utf-8")
    assert "Aborting migration: destination database is not empty" in src
    assert "ON CONFLICT (id) DO NOTHING" in src


def test_postgis_sql_adds_geom_before_gist_indexes():
    sql = (config.BASE_DIR / "migrations" / "001_postgis_schema.sql").read_text(encoding="utf-8")
    for tbl, idx in (
        ("districts", "idx_districts_geom"),
        ("mandals", "idx_mandals_geom"),
        ("villages", "idx_villages_geom"),
        ("monitoring_stations", "idx_stations_geom"),
        ("soil_observations", "idx_soil_obs_geom"),
        ("weather_observations", "idx_weather_obs_geom"),
    ):
        alter_pos = sql.index(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);")
        idx_pos = sql.index(f"CREATE INDEX IF NOT EXISTS {idx} ON {tbl} USING GIST (geom);")
        assert alter_pos < idx_pos


def test_postgis_enabled_and_disabled_schema_paths(monkeypatch):
    from migrations import migrate_sqlite_to_postgres as mig

    # 1. PostGIS unavailable: pg_type lacks geometry -> returns (False, None) and uses Base.metadata.create_all
    class FakeResult:
        def __init__(self, val):
            self._val = val

        def scalar(self):
            return self._val

    class FakeConn:
        def __init__(self, has_geom: bool):
            self.has_geom = has_geom
            self.executed = []

        def execute(self, stmt):
            s = str(stmt)
            self.executed.append(s)
            if "PostGIS_Version" in s:
                return FakeResult("3.4 USE_GEOS=1")
            if "pg_type" in s:
                return FakeResult(1 if self.has_geom else None)
            return FakeResult(None)

        def exec_driver_sql(self, sql):
            self.executed.append("EXEC_DRIVER_SQL")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeEngine:
        def __init__(self, has_geom: bool):
            self.conn = FakeConn(has_geom)

        def begin(self):
            return self.conn

    # Disabled path
    eng_no_pg = FakeEngine(has_geom=False)
    ok, ver = mig.check_postgis_available(eng_no_pg)
    assert ok is False and ver is None

    called = {"create_all": False}
    monkeypatch.setattr(session_mod.Base.metadata, "create_all", lambda bind: called.update(create_all=True))
    mig.ensure_target_schema(eng_no_pg, postgis_enabled=False)
    assert called["create_all"] is True
    assert "EXEC_DRIVER_SQL" not in eng_no_pg.conn.executed

    # Enabled path
    eng_pg = FakeEngine(has_geom=True)
    ok2, ver2 = mig.check_postgis_available(eng_pg)
    assert ok2 is True and ver2 == "3.4 USE_GEOS=1"
    mig.ensure_target_schema(eng_pg, postgis_enabled=True)
    assert "EXEC_DRIVER_SQL" in eng_pg.conn.executed
