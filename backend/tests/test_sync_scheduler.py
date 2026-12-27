"""Tests for IST-aware automated scheduler, daily 5:00 AM IST sync, retries, fallback & freshness."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select

from app.db.models import SyncJobState, SyncRunReport, WeatherObservation
from app.db.seed import seed_all
from app.db.session import SessionLocal
from app.main import app
from app.services import scheduler_service, weather_service

client = TestClient(app)
IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture(scope="module", autouse=True)
def ensure_seeded():
    seed_all()


def test_5am_ist_timezone_scheduling():
    # Before 5:00 AM IST -> same day 05:00 IST
    t1 = datetime(2026, 12, 26, 4, 30, tzinfo=IST)
    nxt1 = scheduler_service.next_5am_ist(t1).astimezone(IST)
    assert nxt1.year == 2026 and nxt1.month == 12 and nxt1.day == 26 and nxt1.hour == 5 and nxt1.minute == 0

    # At/after 5:00 AM IST -> next day 05:00 IST
    t2 = datetime(2026, 12, 26, 5, 15, tzinfo=IST)
    nxt2 = scheduler_service.next_5am_ist(t2).astimezone(IST)
    assert nxt2.day == 27 and nxt2.hour == 5 and nxt2.minute == 0


def test_retry_with_backoff_recovers_after_transient_failures():
    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("transient error")
        return "ok"

    assert scheduler_service.retry_with_backoff(flaky, max_attempts=3, base_delay_sec=0.01) == "ok"
    assert attempts["n"] == 3


def test_duplicate_weather_prevention_and_historical_preservation(monkeypatch):
    sample_om = {
        "timezone": "Asia/Kolkata",
        "current": {
            "time": "2026-12-26T00:00",
            "temperature_2m": 22.1,
            "relative_humidity_2m": 78,
            "precipitation": 0.0,
            "wind_speed_10m": 5.0,
            "wind_direction_10m": 90,
            "surface_pressure": 1014.0,
            "cloud_cover": 10,
            "weather_code": 0,
        },
        "hourly": {
            "time": ["2026-12-26T00:00"],
            "soil_moisture_3_to_9cm": [0.25],
            "soil_moisture_9_to_27cm": [0.30],
            "soil_moisture_27_to_81cm": [0.35],
            "soil_temperature_0cm": [21.0],
        },
        "daily": {
            "time": ["2026-12-24", "2026-12-25", "2026-12-26"],
            "temperature_2m_max": [30, 30, 31],
            "temperature_2m_min": [19, 19, 20],
            "relative_humidity_2m_mean": [70, 72, 74],
            "precipitation_sum": [0.0, 0.0, 0.0],
            "precipitation_probability_max": [10, 10, 10],
            "et0_fao_evapotranspiration": [3.5, 3.6, 3.7],
        },
    }

    class FakeResp:
        status_code = 200

        def json(self):
            return sample_om

    monkeypatch.setattr(weather_service.httpx, "get", lambda *a, **k: FakeResp())

    with SessionLocal() as db:
        from sqlalchemy import delete
        db.execute(delete(WeatherObservation).where(WeatherObservation.district_name == "Kakinada", WeatherObservation.observed_at.in_(["2026-12-26T00:00", "2026-12-26T00:15"])))
        db.commit()
        before = db.scalar(select(func.count(WeatherObservation.id))) or 0
        r1 = weather_service.fetch_live_weather_and_moisture(16.99, 82.25, "open-meteo", db, {"state": "Andhra Pradesh", "district": "Kakinada"})
        r2 = weather_service.fetch_live_weather_and_moisture(16.99, 82.25, "open-meteo", db, {"state": "Andhra Pradesh", "district": "Kakinada"})
        after = db.scalar(select(func.count(WeatherObservation.id))) or 0

        assert r1["available"] is True and r1["new_record_inserted"] is True
        assert r2["available"] is True and r2["new_record_inserted"] is False
        assert after == before + 1

        # New timestamp creates a new historical record without overwriting the previous one
        sample_om["current"]["time"] = "2026-12-26T00:15"
        r3 = weather_service.fetch_live_weather_and_moisture(16.99, 82.25, "open-meteo", db, {"state": "Andhra Pradesh", "district": "Kakinada"})
        after2 = db.scalar(select(func.count(WeatherObservation.id))) or 0
        assert r3["new_record_inserted"] is True and after2 == after + 1


def test_old_cached_weather_marked_delayed_when_upstream_fails(monkeypatch):
    def fail_get(*a, **k):
        raise weather_service.httpx.ConnectError("network down")

    monkeypatch.setattr(weather_service.httpx, "get", fail_get)
    with SessionLocal() as db:
        res = weather_service.fetch_live_weather_and_moisture(16.99, 82.25, "open-meteo", db)
        assert res["available"] is True
        assert res["quality_status"] == "DELAYED"
        assert res["is_stale"] is True
        assert res["fallback_used"] is True


def test_scheduler_persists_across_restart_and_runs_due_jobs(monkeypatch):
    monkeypatch.setattr(
        scheduler_service,
        "_run_weather_targets",
        lambda db, targets: {"working": ["Open-Meteo Weather API"], "failed": [], "new_records": 2, "duplicates_skipped": 4, "warnings": []},
    )
    with SessionLocal() as db:
        jobs = scheduler_service.ensure_job_states(db)
        assert len(jobs) == len(scheduler_service.JOB_DEFINITIONS)

        # Simulate app restart where weather_current became due while offline
        w_job = db.scalar(select(SyncJobState).where(SyncJobState.job_id == "weather_current"))
        assert w_job is not None
        w_job.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=2)
        db.commit()

        ran = scheduler_service.run_due_jobs(db)
        assert any(r["job_id"] == "weather_current" for r in ran)

        db.refresh(w_job)
        assert w_job.last_status == "success"
        nxt = w_job.next_run_at
        if nxt.tzinfo is None:
            nxt = nxt.replace(tzinfo=timezone.utc)
        assert nxt > datetime.now(timezone.utc)


def test_admin_endpoints_reject_ordinary_farmers_and_accept_valid_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "super-secret-admin-key")

    # Ordinary farmer (no header) -> 401
    assert client.get("/api/v2/admin/sync/status").status_code == 401
    assert client.post("/api/v2/admin/sync/run").status_code == 401
    assert client.post("/api/v2/sources/open-meteo-forecast/probe").status_code == 401

    # Wrong key -> 403
    bad = {"X-Admin-Key": "wrong-key"}
    assert client.get("/api/v2/admin/sync/status", headers=bad).status_code == 403
    assert client.post("/api/v2/admin/sync/run", headers=bad).status_code == 403

    # Valid admin -> 200
    good = {"X-Admin-Key": "super-secret-admin-key"}
    st = client.get("/api/v2/admin/sync/status", headers=good)
    assert st.status_code == 200
    body = st.json()
    assert body["timezone"] == "Asia/Kolkata"
    assert len(body["jobs"]) == len(scheduler_service.JOB_DEFINITIONS)

    # Farmer dashboard summary remains publicly accessible
    dash = client.post("/api/v2/dashboard/summary", json={
        "state": "Andhra Pradesh",
        "district": "Guntur",
        "season": "Kharif",
        "include_live_external": False,
    })
    assert dash.status_code == 200
    du = dash.json()["data_updated"]
    assert "weather_freshness" in du
    assert "soil_freshness" in du
    assert "next_daily_5am_ist" in du


def test_61_district_coverage_and_automatic_5am_sync_across_restart(monkeypatch):
    with SessionLocal() as db:
        targets = scheduler_service.get_all_ap_ts_targets(db)
        assert len(targets) == 61  # 28 AP + 33 Telangana

        # Mock batch weather and source probe to verify automatic 5 AM IST job execution & restart recovery
        monkeypatch.setattr(
            scheduler_service,
            "_run_weather_targets",
            lambda _db, t: {"working": ["Open-Meteo Weather API (61-District Model Grid)"], "failed": [], "new_records": len(t), "duplicates_skipped": 0, "warnings": []},
        )
        monkeypatch.setattr(
            scheduler_service.source_registry,
            "probe_source",
            lambda sid, _db=None: {"source_id": sid, "status": "success", "http_status": 200},
        )
        monkeypatch.setattr(
            scheduler_service,
            "_run_market_sync",
            lambda _db: {"working": [], "failed": [], "new_records": 0, "duplicates_skipped": 0, "warnings": []},
        )
        daily_job = db.scalar(select(SyncJobState).where(SyncJobState.job_id == "daily_full_sync_5am_ist"))
        assert daily_job is not None
        daily_job.next_run_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()

        # Simulate backend restart: stop -> start scheduler, then run due jobs automatically
        scheduler_service.stop_scheduler()
        ran = scheduler_service.run_due_jobs(db)
        assert any(r["job_id"] == "daily_full_sync_5am_ist" and r["trigger_type"] == "daily_5am_ist" and r["new_records"] == 61 for r in ran)

        db.refresh(daily_job)
        nxt = daily_job.next_run_at.replace(tzinfo=timezone.utc) if daily_job.next_run_at.tzinfo is None else daily_job.next_run_at
        assert nxt.astimezone(IST).hour == 5 and nxt.astimezone(IST).minute == 0
        assert nxt > datetime.now(timezone.utc)
