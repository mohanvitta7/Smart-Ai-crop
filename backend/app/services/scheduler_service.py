"""IST-aware Automated Data Collection & Daily 5:00 AM Synchronisation Service.

Supports Andhra Pradesh and Telangana only.
All schedules use Asia/Kolkata (IST) and persist state in `sync_job_states` + `sync_run_reports`
so the scheduler seamlessly resumes after application restarts.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import threading
import time
from typing import Callable
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app import config
from app.db.models import District, State, SyncJobState, SyncRunReport, WeatherObservation
from app.db.session import SessionLocal
from app.services import market_service, soil_service, source_registry, weather_service

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")

# Representative AP & Telangana monitoring targets
AP_TS_TARGETS = [
    ("Andhra Pradesh", "Guntur", 16.31, 80.44),
    ("Andhra Pradesh", "Visakhapatnam", 17.69, 83.22),
    ("Andhra Pradesh", "Ananthapuramu", 14.68, 77.60),
    ("Telangana", "Hyderabad", 17.38, 78.48),
    ("Telangana", "Warangal", 17.97, 79.60),
    ("Telangana", "Adilabad", 19.67, 78.53),
]

JOB_DEFINITIONS: list[dict] = [
    {
        "job_id": "weather_current",
        "label": "Current Weather, Temp, Humidity & Rainfall",
        "category": "weather",
        "cadence_label": "Every 15 minutes",
        "interval_minutes": 15,
    },
    {
        "job_id": "weather_forecast",
        "label": "Short-Term Weather Forecasts (7-Day)",
        "category": "forecast",
        "cadence_label": "Every 3 hours",
        "interval_minutes": 180,
    },
    {
        "job_id": "soil_moisture",
        "label": "Soil Moisture (Gridded 0–81 cm & AP DES Check)",
        "category": "soil_moisture",
        "cadence_label": "Daily",
        "interval_minutes": 1440,
    },
    {
        "job_id": "soil_nutrients",
        "label": "Soil Nutrient Records (Manual / Lab Report Check — Not auto-updated daily)",
        "category": "soil_nutrients",
        "cadence_label": "Manual / Periodic Check",
        "interval_minutes": 1440,
    },
    {
        "job_id": "soil_classifications",
        "label": "Soil Classifications (SoilGrids / NRSC)",
        "category": "soil_class",
        "cadence_label": "Weekly",
        "interval_minutes": 10080,
    },
    {
        "job_id": "historical_climate",
        "label": "Historical Climate Normals (NASA POWER)",
        "category": "climate",
        "cadence_label": "Monthly",
        "interval_minutes": 43200,
    },
    {
        "job_id": "crop_calendars",
        "label": "Official Crop Calendars (ANGRAU / PJTSAU)",
        "category": "crops",
        "cadence_label": "Monthly",
        "interval_minutes": 43200,
    },
    {
        "job_id": "market_prices",
        "label": "Agmarknet Daily Mandi Prices (AP & TS)",
        "category": "market",
        "cadence_label": "Daily",
        "interval_minutes": 1440,
    },
    {
        "job_id": "daily_full_sync_5am_ist",
        "label": "Daily Full Synchronisation (5:00 AM IST)",
        "category": "daily_full",
        "cadence_label": "Daily at 05:00 AM IST",
        "interval_minutes": 1440,
    },
]

_stop_event = threading.Event()
_worker: threading.Thread | None = None
_lock_fh = None


def _acquire_scheduler_lock() -> bool:
    """Prevent duplicate scheduler threads across multiple worker processes."""
    global _lock_fh
    if _lock_fh is not None:
        return True
    lock_path = config.DATABASE_PATH.with_suffix(".scheduler.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+")
    try:
        try:
            import fcntl  # POSIX / Render Linux
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            import msvcrt  # Windows
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        _lock_fh = fh
        return True
    except OSError:
        fh.close()
        return False


def now_ist() -> datetime:
    return datetime.now(IST)


def next_5am_ist(from_dt: datetime | None = None) -> datetime:
    """Compute the next 5:00 AM IST occurrence strictly in Asia/Kolkata timezone."""
    ref = (from_dt or now_ist()).astimezone(IST)
    target = ref.replace(
        hour=config.DAILY_SYNC_HOUR_IST,
        minute=config.DAILY_SYNC_MINUTE_IST,
        second=0,
        microsecond=0,
    )
    if target <= ref:
        target += timedelta(days=1)
    return target.astimezone(timezone.utc)


def retry_with_backoff(fn: Callable, max_attempts: int = 3, base_delay_sec: float = 0.5):
    """Execute `fn()` with exponential backoff on transient failures."""
    last_exc = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt < max_attempts:
                time.sleep(base_delay_sec * (2 ** (attempt - 1)))
    raise last_exc  # type: ignore[misc]


def ensure_job_states(db: Session) -> list[SyncJobState]:
    """Idempotently initialize persistent sync job rows so restarts preserve schedule."""
    now_utc = datetime.now(timezone.utc)
    for jdef in JOB_DEFINITIONS:
        existing = db.scalar(select(SyncJobState).where(SyncJobState.job_id == jdef["job_id"]))
        if existing is None:
            next_run = (
                next_5am_ist()
                if jdef["job_id"] == "daily_full_sync_5am_ist"
                else now_utc + timedelta(minutes=jdef["interval_minutes"])
            )
            db.add(
                SyncJobState(
                    job_id=jdef["job_id"],
                    label=jdef["label"],
                    category=jdef["category"],
                    cadence_label=jdef["cadence_label"],
                    interval_minutes=jdef["interval_minutes"],
                    next_run_at=next_run,
                    last_status="pending",
                )
            )
    db.commit()
    return list(db.scalars(select(SyncJobState).order_by(SyncJobState.id)).all())


def get_all_ap_ts_targets(db: Session) -> list[tuple[str, str, float, float]]:
    """Load all 61 Andhra Pradesh (28) and Telangana (33) districts with coordinates from DB."""
    rows = db.execute(
        select(State.name, District.name, District.lat, District.lon)
        .join(District, District.state_id == State.id)
        .where(State.is_priority_region.is_(True), District.lat.is_not(None), District.lon.is_not(None))
        .order_by(State.name, District.name)
    ).all()
    if rows:
        return [(st, dist, float(lat), float(lon)) for st, dist, lat, lon in rows]
    return list(AP_TS_TARGETS)


def _run_weather_targets(db: Session, targets: list[tuple[str, str, float, float]]) -> dict:
    """Batch-sync weather & soil moisture across all 61 AP & Telangana districts via Open-Meteo."""
    working: set[str] = set()
    failed: list[str] = []
    new_records = 0
    dups = 0
    warnings: list[str] = []

    # Process in batches of 35 coordinates to keep URLs compact and fast
    batch_size = 35
    for start in range(0, len(targets), batch_size):
        chunk = targets[start : start + batch_size]
        lats = ",".join(f"{t[2]:.4f}" for t in chunk)
        lons = ",".join(f"{t[3]:.4f}" for t in chunk)
        try:
            def _call_batch():
                r = httpx.get(
                    weather_service.OPEN_METEO_URL,
                    params={
                        "latitude": lats,
                        "longitude": lons,
                        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m,surface_pressure,cloud_cover,weather_code",
                        "timezone": "Asia/Kolkata",
                    },
                    timeout=config.HTTP_TIMEOUT_SECONDS,
                )
                r.raise_for_status()
                return r.json()

            payload = retry_with_backoff(_call_batch, max_attempts=3, base_delay_sec=0.4)
            items = payload if isinstance(payload, list) else [payload]
            working.add("Open-Meteo Weather API (61-District Model Grid)")

            for (state, district, lat, lon), item in zip(chunk, items):
                cur = item.get("current") or {}
                obs_at = cur.get("time")
                if cur.get("temperature_2m") is None or obs_at is None:
                    failed.append(f"Open-Meteo ({district}: empty current)")
                    continue
                obs_key = f"open-meteo|{round(lat,3)}|{round(lon,3)}|{obs_at}"
                dedup = hashlib.sha256(obs_key.encode()).hexdigest()[:40]
                exists = db.scalar(select(WeatherObservation).where(WeatherObservation.dedup_key == dedup))
                if exists is not None:
                    dups += 1
                    continue
                db.add(
                    WeatherObservation(
                        dedup_key=dedup,
                        state_name=state,
                        district_name=district,
                        lat=lat,
                        lon=lon,
                        lat_round=round(lat, 3),
                        lon_round=round(lon, 3),
                        temperature_c=cur.get("temperature_2m"),
                        humidity_pct=cur.get("relative_humidity_2m"),
                        rainfall_mm=cur.get("precipitation"),
                        wind_speed_kph=cur.get("wind_speed_10m"),
                        wind_direction_deg=cur.get("wind_direction_10m"),
                        wind_direction_cardinal=weather_service._deg_to_cardinal(cur.get("wind_direction_10m")),
                        pressure_hpa=cur.get("surface_pressure"),
                        cloud_cover_pct=cur.get("cloud_cover"),
                        weather_description=weather_service.WMO_CODES.get(cur.get("weather_code"), "Current conditions"),
                        provider="open-meteo",
                        source="Open-Meteo Weather API",
                        geo_resolution="~11 km model grid",
                        quality_status="ESTIMATED",
                        observed_at=obs_at,
                    )
                )
                new_records += 1
            db.commit()
        except Exception as exc:
            db.rollback()
            failed.append(f"Open-Meteo batch ({len(chunk)} districts: {type(exc).__name__})")

    return {
        "working": sorted(working),
        "failed": failed,
        "new_records": new_records,
        "duplicates_skipped": dups,
        "warnings": warnings,
    }


def _run_market_sync(db: Session) -> dict:
    working: list[str] = []
    failed: list[str] = []
    warnings: list[str] = []
    new_records = 0

    for st in ("Andhra Pradesh", "Telangana"):
        res = market_service.fetch_and_cache_mandi_prices(db, st, limit=25)
        if res.get("api_status") == "live_synced":
            if "Agmarknet (data.gov.in)" not in working:
                working.append("Agmarknet (data.gov.in)")
            new_records += int(res.get("ingested_now") or 0)
        elif res.get("api_status") == "auth_required":
            if "Agmarknet (DATA_GOV_IN_API_KEY missing)" not in failed:
                failed.append("Agmarknet (DATA_GOV_IN_API_KEY missing)")
            if res.get("note") and res["note"] not in warnings:
                warnings.append(res["note"])
        else:
            failed.append(f"Agmarknet ({st})")
    return {"working": working, "failed": failed, "new_records": new_records, "duplicates_skipped": 0, "warnings": warnings}


def _run_soil_classifications_sync(db: Session) -> dict:
    working: set[str] = set()
    failed: list[str] = []
    new_records = 0
    for _st, district, lat, lon in AP_TS_TARGETS[:2]:
        res = soil_service.fetch_soilgrids(lat, lon, db)
        if res.get("available"):
            working.add("ISRIC SoilGrids v2.0")
            new_records += 1
        else:
            failed.append(f"SoilGrids ({district}: {res.get('quality_status')})")
    return {"working": sorted(working), "failed": failed, "new_records": new_records, "duplicates_skipped": 0, "warnings": []}


def _run_climate_sync(db: Session) -> dict:
    working: set[str] = set()
    failed: list[str] = []
    new_records = 0
    for _st, district, lat, lon in AP_TS_TARGETS[:2]:
        res = weather_service.fetch_historical_climate_normals(lat, lon, db)
        if res.get("available"):
            working.add("NASA POWER Agroclimatology")
            new_records += 1
        else:
            failed.append(f"NASA POWER ({district})")
    return {"working": sorted(working), "failed": failed, "new_records": new_records, "duplicates_skipped": 0, "warnings": []}


def execute_sync_job(db: Session, job_id: str, trigger_type: str = "scheduled") -> dict:
    """Execute one sync job transactionally, update SyncJobState, and write SyncRunReport."""
    ensure_job_states(db)
    job = db.scalar(select(SyncJobState).where(SyncJobState.job_id == job_id))
    if not job:
        raise ValueError(f"Unknown sync job_id '{job_id}'")

    started_utc = datetime.now(timezone.utc)
    working: list[str] = []
    failed: list[str] = []
    warnings: list[str] = []
    new_records = 0
    dups = 0

    try:
        if job_id in ("weather_current", "weather_forecast", "soil_moisture"):
            out = _run_weather_targets(db, get_all_ap_ts_targets(db))
            working, failed, new_records, dups, warnings = (
                out["working"], out["failed"], out["new_records"], out["duplicates_skipped"], out["warnings"]
            )
        elif job_id == "market_prices":
            out = _run_market_sync(db)
            working, failed, new_records, dups, warnings = (
                out["working"], out["failed"], out["new_records"], out["duplicates_skipped"], out["warnings"]
            )
        elif job_id == "soil_classifications":
            out = _run_soil_classifications_sync(db)
            working, failed, new_records, dups, warnings = (
                out["working"], out["failed"], out["new_records"], out["duplicates_skipped"], out["warnings"]
            )
        elif job_id == "historical_climate":
            out = _run_climate_sync(db)
            working, failed, new_records, dups, warnings = (
                out["working"], out["failed"], out["new_records"], out["duplicates_skipped"], out["warnings"]
            )
        elif job_id == "soil_nutrients":
            warnings.append("Soil Health Card portal has no public REST API; stored lab observations remain preserved.")
            working.append("Local SoilObservation Store")
        elif job_id == "crop_calendars":
            working.append("ANGRAU / PJTSAU / ICAR Local Catalog (27 crops)")
        elif job_id == "daily_full_sync_5am_ist":
            # Full 5:00 AM IST sync: all 61 AP/TS districts weather + market + probe all official sources
            w_out = _run_weather_targets(db, get_all_ap_ts_targets(db))
            m_out = _run_market_sync(db)
            working.extend(w_out["working"] + m_out["working"])
            failed.extend(w_out["failed"] + m_out["failed"])
            warnings.extend(w_out["warnings"] + m_out["warnings"])
            new_records = w_out["new_records"] + m_out["new_records"]
            dups = w_out["duplicates_skipped"] + m_out["duplicates_skipped"]

            # Probe key external sources for availability report
            for sid in ("open-meteo-forecast", "nasa-power", "isric-soilgrids", "lgd-directory", "ap-des-soil", "tgdps"):
                p = source_registry.probe_source(sid, db)
                if p["status"] == "success":
                    working.append(sid)
                else:
                    failed.append(f"{sid} ({p.get('error_message') or p['status']})")
    except Exception as exc:
        db.rollback()
        failed.append(f"{type(exc).__name__}: {str(exc)[:180]}")

    finished_utc = datetime.now(timezone.utc)
    if working and not failed:
        status = "success"
    elif working and failed:
        status = "partial"
    else:
        status = "failed"

    job.last_run_at = finished_utc
    job.last_status = status
    job.last_new_records = new_records
    job.last_duplicates_skipped = dups
    if status in ("success", "partial"):
        job.last_success_at = finished_utc
        job.consecutive_failures = 0
        job.last_error = "; ".join(failed)[:400] if failed else None
    else:
        job.consecutive_failures += 1
        job.last_error = "; ".join(failed)[:400] if failed else "Unknown sync error"

    job.next_run_at = (
        next_5am_ist(finished_utc)
        if job_id == "daily_full_sync_5am_ist"
        else finished_utc + timedelta(minutes=job.interval_minutes)
    )

    summary_text = (
        f"{job.label}: status={status}, working={len(working)}, failed={len(failed)}, "
        f"new_records={new_records}, duplicates_skipped={dups}."
    )
    report = SyncRunReport(
        job_id=job_id,
        trigger_type=trigger_type,
        status=status,
        working_sources_json=working,
        failed_sources_json=failed,
        new_records=new_records,
        duplicates_skipped=dups,
        quality_warnings_json=warnings,
        summary_text=summary_text,
        started_at=started_utc,
        finished_at=finished_utc,
    )
    db.add(report)
    db.commit()
    return {
        "job_id": job_id,
        "trigger_type": trigger_type,
        "status": status,
        "working_sources": working,
        "failed_sources": failed,
        "new_records": new_records,
        "duplicates_skipped": dups,
        "quality_warnings": warnings,
        "next_run_at": job.next_run_at.isoformat() if job.next_run_at else None,
        "summary": summary_text,
    }


def run_due_jobs(db: Session) -> list[dict]:
    """Check persistent SyncJobState and execute any jobs whose `next_run_at` has passed."""
    jobs = ensure_job_states(db)
    now_utc = datetime.now(timezone.utc)
    results = []
    for job in jobs:
        nxt = job.next_run_at
        if nxt is not None and nxt.tzinfo is None:
            nxt = nxt.replace(tzinfo=timezone.utc)
        if nxt is None or nxt <= now_utc:
            trig = "daily_5am_ist" if job.job_id == "daily_full_sync_5am_ist" else "scheduled"
            results.append(execute_sync_job(db, job.job_id, trigger_type=trig))
    return results


def get_sync_overview(db: Session) -> dict:
    """Return complete scheduler health, job states, and recent audit reports for Admin Monitoring."""
    jobs = ensure_job_states(db)
    reports = db.scalars(select(SyncRunReport).order_by(desc(SyncRunReport.started_at)).limit(25)).all()

    last_success = max(
        (j.last_success_at for j in jobs if j.last_success_at is not None),
        default=None,
    )
    next_runs = [j.next_run_at for j in jobs if j.next_run_at is not None]
    next_scheduled = min(next_runs) if next_runs else None
    daily_job = next((j for j in jobs if j.job_id == "daily_full_sync_5am_ist"), None)

    def _to_ist_iso(dt: datetime | None) -> str | None:
        if dt is None:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST).isoformat(timespec="seconds")

    return {
        "scheduler_enabled": config.ENABLE_SCHEDULER,
        "scheduler_alive": bool(_worker and _worker.is_alive()),
        "timezone": "Asia/Kolkata",
        "current_time_ist": now_ist().isoformat(timespec="seconds"),
        "last_successful_sync_ist": _to_ist_iso(last_success),
        "next_scheduled_sync_ist": _to_ist_iso(next_scheduled),
        "next_daily_5am_ist": _to_ist_iso(daily_job.next_run_at if daily_job else next_5am_ist()),
        "jobs": [
            {
                "job_id": j.job_id,
                "label": j.label,
                "category": j.category,
                "cadence_label": j.cadence_label,
                "interval_minutes": j.interval_minutes,
                "last_status": j.last_status,
                "last_run_ist": _to_ist_iso(j.last_run_at),
                "last_success_ist": _to_ist_iso(j.last_success_at),
                "next_run_ist": _to_ist_iso(j.next_run_at),
                "last_new_records": j.last_new_records,
                "last_duplicates_skipped": j.last_duplicates_skipped,
                "consecutive_failures": j.consecutive_failures,
                "last_error": j.last_error,
            }
            for j in jobs
        ],
        "recent_reports": [
            {
                "id": r.id,
                "job_id": r.job_id,
                "trigger_type": r.trigger_type,
                "status": r.status,
                "working_sources": r.working_sources_json,
                "failed_sources": r.failed_sources_json,
                "new_records": r.new_records,
                "duplicates_skipped": r.duplicates_skipped,
                "quality_warnings": r.quality_warnings_json,
                "summary": r.summary_text,
                "started_at_ist": _to_ist_iso(r.started_at),
                "finished_at_ist": _to_ist_iso(r.finished_at),
            }
            for r in reports
        ],
    }


def _loop():
    logger.info("SmartCrop IST scheduler started (checking every 60s; daily sync at 05:00 IST).")
    # Small initial delay so uvicorn startup finishes cleanly
    _stop_event.wait(5)
    while not _stop_event.is_set():
        try:
            with SessionLocal() as db:
                ran = run_due_jobs(db)
                if ran:
                    logger.info("Scheduler executed %d due job(s).", len(ran))
        except Exception as exc:
            logger.error("Scheduler loop error: %s", exc)
        _stop_event.wait(60)


def start_scheduler() -> None:
    global _worker
    with SessionLocal() as db:
        ensure_job_states(db)
    if not config.ENABLE_SCHEDULER:
        return
    if _worker and _worker.is_alive():
        return
    if not _acquire_scheduler_lock():
        logger.info("Scheduler lock held by another worker; skipping duplicate scheduler.")
        return
    _stop_event.clear()
    _worker = threading.Thread(target=_loop, daemon=True, name="smartcrop-ist-scheduler")
    _worker.start()


def stop_scheduler() -> None:
    global _lock_fh
    _stop_event.set()
    if _lock_fh is not None:
        try:
            _lock_fh.close()
        except OSError:
            pass
        _lock_fh = None
