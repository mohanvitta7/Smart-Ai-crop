"""Automated tests for safe incremental SQLite-to-Neon migration."""
from datetime import date, datetime, timezone
import sqlite3

import pytest
from sqlalchemy import create_engine, text

from app.db import models  # noqa: F401
from app.db.session import Base
from migrations.migrate_incremental_to_neon import migrate_incremental


def _setup_source_and_dest(tmp_path):
    src_path = tmp_path / "source.db"
    dst_path = tmp_path / "dest_neon_sim.db"

    src_engine = create_engine(f"sqlite:///{src_path.as_posix()}")
    dst_engine = create_engine(f"sqlite:///{dst_path.as_posix()}")
    Base.metadata.create_all(bind=src_engine)
    Base.metadata.create_all(bind=dst_engine)

    now_iso = datetime.now(timezone.utc).isoformat()

    # Seed identical reference data on both source and destination using ORM models
    from sqlalchemy.orm import Session
    from app.db.models import (
        Crop, CultivationPlan, CultivationTask, District, Mandal,
        MonitoringStation, State, SyncJobState, SyncRunReport, Village, WeatherObservation,
    )

    for eng in (src_engine, dst_engine):
        with Session(eng) as s:
            s.add(State(id=1, lgd_code=28, name="Andhra Pradesh", state_type="state", country="India", is_priority_region=True))
            s.add(District(id=10, lgd_code=506, state_id=1, name="Guntur", lat=16.31, lon=80.44))
            s.add(MonitoringStation(id=100, station_code="OM-506", name="Guntur Node", provider="open-meteo", lat=16.31, lon=80.44))
            s.add(Crop(id=1, slug="rice", display_name="Rice", category="cereal", in_ml_model=True, duration_min_days=115, duration_max_days=120, fits_4_month_window=True, ph_min=5.5, ph_max=7.5, temp_min_c=20, temp_max_c=37, rainfall_min_mm_season=700, rainfall_max_mm_season=1600, water_need_level="high", source_reference="ANGRAU"))
            s.add(SyncJobState(id=1, job_id="weather_current", label="Weather", category="weather", cadence_label="15m", interval_minutes=15, last_status="success"))
            s.commit()

    # Destination already has 2 sync_run_reports (IDs 1 and 2) AND 1 pre-existing cultivation_plan (ID 1) to test ID collision!
    with Session(dst_engine) as s:
        s.add(SyncRunReport(id=1, job_id="weather_current", trigger_type="scheduled", status="success", new_records=61, duplicates_skipped=0, started_at=datetime(2026, 12, 26, 0, 0, tzinfo=timezone.utc)))
        s.add(SyncRunReport(id=2, job_id="daily_full_sync_5am_ist", trigger_type="daily_5am_ist", status="partial", new_records=61, duplicates_skipped=0, started_at=datetime(2026, 12, 26, 0, 5, tzinfo=timezone.utc)))
        s.add(CultivationPlan(id=1, crop_slug="rice", crop_name="Rice", state_name="Andhra Pradesh", season="Kharif", sowing_date=date(2026, 7, 1), expected_harvest_start=date(2026, 10, 20), expected_harvest_end=date(2026, 10, 29)))
        s.commit()

    # Source has operational records across all tables, including colliding IDs (sync_run_reports id=1,2,3 and cultivation_plans id=1 -> tasks plan_id=1)
    with Session(src_engine) as s:
        s.add(Mandal(id=5, lgd_code=5079, district_id=10, name="Chebrolu"))
        s.add(Village(id=1, lgd_code=9001, mandal_id=5, district_id=10, state_name="Andhra Pradesh", district_name="Guntur", mandal_name="Chebrolu", name="Chebrolu Village", source="LGD", quality_status="HISTORICAL"))
        s.add(WeatherObservation(id=1, dedup_key="om|16.31|80.44|t1", station_id=100, state_name="Andhra Pradesh", district_name="Guntur", lat=16.31, lon=80.44, lat_round=16.31, lon_round=80.44, temperature_c=24.5, provider="open-meteo", source="Open-Meteo", quality_status="ESTIMATED"))
        s.add(CultivationPlan(id=1, crop_slug="mungbean", crop_name="Green Gram", state_name="Telangana", season="Rabi", sowing_date=date(2026, 11, 1), expected_harvest_start=date(2027, 1, 5), expected_harvest_end=date(2027, 1, 15)))
        s.add(CultivationTask(id=10, plan_id=1, month_number=1, stage_name="Sowing", title="Inoculate seed", due_date=date(2026, 11, 1), completed=False))
        s.add(SyncRunReport(id=1, job_id="weather_current", trigger_type="scheduled", status="success", new_records=2, duplicates_skipped=4, started_at=datetime(2026, 12, 25, 18, 0, tzinfo=timezone.utc)))
        s.add(SyncRunReport(id=2, job_id="weather_current", trigger_type="scheduled", status="success", new_records=1, duplicates_skipped=5, started_at=datetime(2026, 12, 25, 18, 15, tzinfo=timezone.utc)))
        s.add(SyncRunReport(id=3, job_id="daily_full_sync_5am_ist", trigger_type="manual", status="partial", new_records=6, duplicates_skipped=0, started_at=datetime(2026, 12, 25, 18, 30, tzinfo=timezone.utc)))
        s.commit()

    return src_path, dst_path, dst_engine


def test_incremental_migration_handles_collisions_fks_and_idempotency(tmp_path):
    src_path, dst_path, dst_engine = _setup_source_and_dest(tmp_path)
    dst_url = f"sqlite:///{dst_path.as_posix()}"

    # 1. Run incremental migration
    report = migrate_incremental(src_path, dst_url)
    assert report["reference_mismatches"] == []
    assert report["operational_migration"]["mandals"]["inserted"] == 1
    assert report["operational_migration"]["villages"]["inserted"] == 1
    assert report["operational_migration"]["weather_observations"]["inserted"] == 1

    # cultivation_plans id=1 collided -> remapped to id=2, and cultivation_tasks.plan_id updated to 2!
    assert report["operational_migration"]["cultivation_plans"]["remapped_ids"] == 1
    assert report["operational_migration"]["cultivation_plans"]["destination_final"] == 2
    assert report["operational_migration"]["cultivation_tasks"]["inserted"] == 1

    # sync_run_reports had 2 existing Neon rows + 3 historical SQLite rows = 5 total (id=1,2->3,4, then id=3->5)
    assert report["operational_migration"]["sync_run_reports"]["inserted"] == 3
    assert report["operational_migration"]["sync_run_reports"]["remapped_ids"] == 3
    assert report["operational_migration"]["sync_run_reports"]["destination_final"] == 5

    with dst_engine.connect() as c:
        task_plan_id = c.execute(text("SELECT plan_id FROM cultivation_tasks WHERE id = 10")).scalar()
        assert task_plan_id == 2
        existing_neon_plan_crop = c.execute(text("SELECT crop_slug FROM cultivation_plans WHERE id = 1")).scalar()
        assert existing_neon_plan_crop == "rice"

    # 2. Re-running incremental migration must be idempotent for natural-keyed tables (0 new weather/mandals/villages/reports)
    report2 = migrate_incremental(src_path, dst_url)
    assert report2["operational_migration"]["mandals"]["inserted"] == 0
    assert report2["operational_migration"]["villages"]["inserted"] == 0
    assert report2["operational_migration"]["weather_observations"]["inserted"] == 0
    assert report2["operational_migration"]["sync_run_reports"]["inserted"] == 0
    assert report2["operational_migration"]["sync_run_reports"]["skipped_duplicate"] == 3


def test_incremental_migration_rolls_back_on_error(tmp_path, monkeypatch):
    src_path, dst_path, dst_engine = _setup_source_and_dest(tmp_path)
    dst_url = f"sqlite:///{dst_path.as_posix()}"

    from migrations import migrate_incremental_to_neon as mig
    orig_insert = mig._insert_row

    def boom_on_weather(dst_conn, tbl, rec, include_id, is_postgres):
        if tbl == "weather_observations":
            raise RuntimeError("Simulated DB failure mid-migration")
        return orig_insert(dst_conn, tbl, rec, include_id, is_postgres)

    monkeypatch.setattr(mig, "_insert_row", boom_on_weather)

    with pytest.raises(RuntimeError, match="Simulated DB failure"):
        migrate_incremental(src_path, dst_url)

    # Atomic rollback: mandals and villages inserted before weather_observations must be rolled back!
    with dst_engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM mandals")).scalar() == 0
        assert c.execute(text("SELECT COUNT(*) FROM villages")).scalar() == 0
        assert c.execute(text("SELECT COUNT(*) FROM sync_run_reports")).scalar() == 2
