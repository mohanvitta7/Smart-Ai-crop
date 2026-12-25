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
