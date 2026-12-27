"""Verified registry of external agricultural, meteorological, soil, and market data sources.

Reports exact real-world access status, auth requirements, update frequency, parameters,
and limitations without fabricating unavailable government APIs.
"""
from datetime import datetime, timezone
import time

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app import config
from app.db.models import DataIngestionLog

SOURCES_CATALOG: list[dict] = [
    {
        "id": "open-meteo-forecast",
        "name": "Open-Meteo Forecast & Soil Moisture API",
        "category": "weather_soil_moisture",
        "url": "https://api.open-meteo.com/v1/forecast",
        "access_status": "LIVE",
        "auth_required": False,
        "parameters": [
            "temperature_2m", "relative_humidity_2m", "precipitation",
            "wind_speed_10m", "wind_direction_10m", "surface_pressure",
            "cloud_cover", "soil_moisture_0_to_81cm", "soil_temperature_0cm",
            "et0_fao_evapotranspiration", "7_day_forecast",
        ],
        "geo_resolution": "~11 km model grid (point coordinates)",
        "update_frequency": "Hourly / 15-min model updates",
        "limitations": "Model-based gridded data, not a physical ground weather station or AP DES sensor probe.",
    },
    {
        "id": "open-meteo-archive",
        "name": "Open-Meteo Historical Archive API",
        "category": "historical_climate",
        "url": "https://archive-api.open-meteo.com/v1/archive",
        "access_status": "HISTORICAL",
        "auth_required": False,
        "parameters": ["daily_temp_mean", "precipitation_sum", "relative_humidity_mean"],
        "geo_resolution": "~11–25 km ERA5 reanalysis grid",
        "update_frequency": "Daily with ~5-day lag",
        "limitations": "Reanalysis historical climate archive; suitable for seasonal normals, not live alerts.",
    },
    {
        "id": "nasa-power",
        "name": "NASA POWER Agroclimatology API",
        "category": "historical_climate",
        "url": "https://power.larc.nasa.gov/api/temporal/monthly/point",
        "access_status": "HISTORICAL",
        "auth_required": False,
        "parameters": ["T2M", "T2M_MAX", "T2M_MIN", "RH2M", "PRECTOTCORR"],
        "geo_resolution": "~0.5° × 0.625° global agroclimate grid",
        "update_frequency": "Monthly historical archive (2019–2024 climatology used)",
        "limitations": "Used for 4-month seasonal planning baselines instead of unreliable 4-month weather forecasts.",
    },
    {
        "id": "isric-soilgrids",
        "name": "ISRIC SoilGrids v2.0 REST API",
        "category": "soil",
        "url": "https://rest.isric.org/soilgrids/v2.0/properties/query",
        "access_status": "ESTIMATED",
        "auth_required": False,
        "parameters": ["phh2o", "soc", "nitrogen", "clay", "sand", "silt", "cec"],
        "geo_resolution": "250 m global gridded digital soil map",
        "update_frequency": "Static global product (v2.0)",
        "limitations": "Global ML soil map — NOT a Soil Health Card lab test. Urban centers return null. Does NOT supply P or K.",
    },
    {
        "id": "lgd-directory",
        "name": "Local Government Directory (LGD)",
        "category": "geography",
        "url": "https://lgdirectory.gov.in/",
        "access_status": "LIVE",
        "auth_required": False,
        "parameters": ["states", "districts", "mandals_subdistricts"],
        "geo_resolution": "Official administrative codes (28 AP + 33 TS districts, live mandals)",
        "update_frequency": "Snapshot bundled (2026-12-23) + on-demand 24h cached mandals",
        "limitations": "Bulk village directory export on portal is behind a human verification download flow; villages support official CSV import + Open-Meteo geocoding without bypassing checks.",
    },
    {
        "id": "weatherapi",
        "name": "WeatherAPI.com",
        "category": "weather",
        "url": "https://www.weatherapi.com/",
        "access_status": "AUTH_REQUIRED",
        "auth_required": True,
        "parameters": ["temp_c", "humidity", "precip_mm", "wind_kph", "wind_dir", "pressure_mb", "alerts", "7_day_forecast"],
        "geo_resolution": "Station/model fused point query",
        "update_frequency": "Every 15 minutes",
        "limitations": "Requires a valid WEATHERAPI_KEY in backend/.env. Live probe returned HTTP 401 code 2006 (invalid key) for current .env key; automatic fallback to Open-Meteo is active.",
    },
    {
        "id": "agmarknet-data-gov-in",
        "name": "Agmarknet Variety-Wise Daily Mandi Prices (via data.gov.in)",
        "category": "market",
        "url": "https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24",
        "access_status": "AUTH_REQUIRED",
        "auth_required": True,
        "parameters": ["state", "district", "market", "commodity", "variety", "grade", "min_price", "max_price", "modal_price", "arrival_date"],
        "geo_resolution": "Registered Mandi / APMC market level (Nationwide)",
        "update_frequency": "Daily observations, polled every 3 hours (06:00–18:00 IST)",
        "limitations": "Publishes daily market arrival observations (not intraday live ticks). Requires DATA_GOV_IN_API_KEY in backend/.env. CSV import of official mandi bulletins is also supported.",
    },
    {
        "id": "imd",
        "name": "India Meteorological Department (IMD)",
        "category": "weather",
        "url": "https://api.imd.gov.in/public/index.php",
        "access_status": "AUTH_REQUIRED",
        "auth_required": True,
        "parameters": ["cityforecast", "districtrainfall", "nowcast", "warnings"],
        "geo_resolution": "Station / District",
        "update_frequency": "Live when whitelisted",
        "limitations": "Probed cityweather API returned HTTP 401 'IP needs to be whitelisted'. Requires IMD portal registration, JWT token, and static server IP whitelisting.",
    },
    {
        "id": "apsdma",
        "name": "APSDMA Weather Watch (Andhra Pradesh)",
        "category": "weather",
        "url": "https://apsdmagis.ap.gov.in/weather-watch/index.html",
        "access_status": "AUTH_REQUIRED",
        "auth_required": True,
        "parameters": ["aws_temperature", "humidity", "rainfall", "station_coordinates"],
        "geo_resolution": "Mandal / AWS station",
        "update_frequency": "Dashboard feed gated",
        "limitations": "Internal data/live_observations.geojson returned HTTP 401 (auth-gated by portal CMS). ArcGIS REST services returned HTTP 500. Access not bypassed.",
    },
    {
        "id": "ap-des-soil",
        "name": "AP DES Real-Time Soil Moisture",
        "category": "soil_moisture",
        "url": "https://www.desweather.ap.gov.in/Realtime/Soil.jsp",
        "access_status": "UNAVAILABLE",
        "auth_required": False,
        "parameters": ["soil_moisture_30cm", "soil_moisture_60cm", "soil_moisture_100cm"],
        "geo_resolution": "District / Mandal monitoring station",
        "update_frequency": "Unknown (dashboard only)",
        "limitations": "No documented public JSON API; server fails TLS verification (self-signed certificate). TLS verification is NOT disabled. Open-Meteo gridded soil moisture is used as clearly labeled ESTIMATED alternative.",
    },
    {
        "id": "tgdps",
        "name": "Telangana TGDPS / TSDPS AWS",
        "category": "weather",
        "url": "https://www.tsdps.telangana.gov.in/",
        "access_status": "UNAVAILABLE",
        "auth_required": True,
        "parameters": ["aws_rainfall", "temperature", "humidity"],
        "geo_resolution": "Mandal / AWS station",
        "update_frequency": "Institutional feed only",
        "limitations": "No public open JSON API documented; HTTPS endpoint fails TLS hostname verification. Institutional authorization required for direct live telemetry.",
    },
    {
        "id": "soil-health-card",
        "name": "Soil Health Card Portal (DA&FW)",
        "category": "soil",
        "url": "https://soilhealth.dac.gov.in/",
        "access_status": "UNAVAILABLE",
        "auth_required": False,
        "parameters": ["N", "P", "K", "pH", "OC", "EC", "micronutrients"],
        "geo_resolution": "Farmer plot / Village sample",
        "update_frequency": "Seasonal lab test cycles",
        "limitations": "Portal is an interactive web app with no public coordinate-based REST API. Farmers can enter their actual SHC lab values (kg/ha) or upload/save observations directly into SmartCrop AI.",
    },
    {
        "id": "nrsc-bhuvan",
        "name": "NRSC / ISRO Bhuvan Thematic WMS",
        "category": "geospatial",
        "url": "https://bhuvan-vec2.nrsc.gov.in/bhuvan/wms",
        "access_status": "DELAYED",
        "auth_required": False,
        "parameters": ["soil_maps", "lulc", "ndvi_vegetation_products"],
        "geo_resolution": "Satellite / WMS raster layers",
        "update_frequency": "Seasonal / annual",
        "limitations": "WMS endpoint responds intermittently (HTTP 200 on retry, timed out on earlier probe). Kept catalogued for GIS/WMS overlay integration.",
    },
    {
        "id": "met-no",
        "name": "MET Norway Locationforecast 2.0",
        "category": "weather",
        "url": "https://api.met.no/weatherapi/locationforecast/2.0/compact",
        "access_status": "LIVE",
        "auth_required": False,
        "parameters": ["air_temperature", "relative_humidity", "wind_speed", "cloud_area_fraction", "air_pressure_at_sea_level"],
        "geo_resolution": "Global meteorological forecast grid (~9 km)",
        "update_frequency": "Hourly model updates (automatic 429 fallback for Open-Meteo)",
        "limitations": "Requires descriptive User-Agent header (no API key). Compact endpoint does not include multi-depth soil moisture.",
    },
    {
        "id": "krishi-dss",
        "name": "Krishi DSS (DA&FW & ISRO)",
        "category": "geospatial",
        "url": "https://krishidss.da.gov.in/",
        "access_status": "AUTH_REQUIRED",
        "auth_required": True,
        "parameters": ["drought_monitoring", "satellite_crop_acreage", "soil_weather_layers"],
        "geo_resolution": "Parcel / District",
        "update_frequency": "Restricted institutional",
        "limitations": "No public open API gateway; HTTPS host fails TLS hostname verification. Programmatic access requires institutional approval from DA&FW / NCFC.",
    },
]


def get_sources_status(db: Session | None = None) -> dict:
    # Reflect current server env configuration & latest probe logs cleanly without exposing keys
    from sqlalchemy import func
    from app.db.models import MarketPrice

    items = []
    latest_logs: dict[str, DataIngestionLog] = {}
    latest_success: dict[str, DataIngestionLog] = {}
    latest_mandi_date: str | None = None
    if db is not None:
        rows = db.scalars(
            select(DataIngestionLog).order_by(desc(DataIngestionLog.started_at)).limit(200)
        ).all()
        for row in rows:
            latest_logs.setdefault(row.source_id, row)
            if row.status == "success":
                latest_success.setdefault(row.source_id, row)
        arr = db.scalar(select(func.max(MarketPrice.arrival_date)))
        if arr:
            latest_mandi_date = arr.isoformat()

    for src in SOURCES_CATALOG:
        entry = dict(src)
        log = latest_logs.get(src["id"])
        ok_log = latest_success.get(src["id"])

        if src["id"] == "weatherapi":
            entry["key_configured"] = config.weatherapi_key() is not None
            if not entry["key_configured"] or (log and log.status in ("auth_required", "failed")):
                entry["access_status"] = "AUTH_REQUIRED"
        elif src["id"] == "agmarknet-data-gov-in":
            entry["key_configured"] = config.data_gov_in_key() is not None
            if entry["key_configured"] and (not log or log.status == "success"):
                entry["access_status"] = "DELAYED"
            elif not entry["key_configured"] or (log and log.status == "auth_required"):
                entry["access_status"] = "AUTH_REQUIRED"
        elif src["id"] == "imd":
            entry["key_configured"] = config.imd_api_token() is not None
        else:
            entry["key_configured"] = None

        # Do not erase a previously successful source when the latest attempt had a transient failure
        if entry["access_status"] in ("LIVE", "HISTORICAL", "ESTIMATED", "DELAYED") and log and log.status == "failed":
            entry["access_status"] = "DELAYED" if ok_log else "UNAVAILABLE"

        obs_date = None
        if src["id"] == "agmarknet-data-gov-in":
            obs_date = latest_mandi_date
        elif src["id"] == "open-meteo-archive":
            obs_date = "~5-day ERA5 lag"
        elif src["id"] == "nasa-power":
            obs_date = "2019–2024 climatology"

        entry["last_ingestion"] = (
            {
                "status": log.status,
                "records_ingested": log.records_ingested,
                "http_status": log.http_status,
                "latency_ms": log.latency_ms,
                "error_message": log.error_message,
                "started_at": log.started_at.isoformat() if log.started_at else None,
                "last_successful_at": ok_log.started_at.isoformat() if ok_log and ok_log.started_at else None,
                "latest_observation_date": obs_date,
            }
            if log or obs_date
            else None
        )
        items.append(entry)

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {
            "total": len(items),
            "live_or_active": sum(1 for i in items if i["access_status"] in ("LIVE", "HISTORICAL", "ESTIMATED", "DELAYED")),
            "auth_required": sum(1 for i in items if i["access_status"] == "AUTH_REQUIRED"),
            "unavailable": sum(1 for i in items if i["access_status"] == "UNAVAILABLE"),
        },
        "sources": items,
    }


def log_ingestion(
    db: Session,
    source_id: str,
    status: str,
    records_ingested: int = 0,
    http_status: int | None = None,
    latency_ms: int | None = None,
    error_message: str | None = None,
) -> DataIngestionLog:
    now = datetime.now(timezone.utc)
    log = DataIngestionLog(
        source_id=source_id,
        status=status,
        records_ingested=records_ingested,
        http_status=http_status,
        latency_ms=latency_ms,
        error_message=error_message[:500] if error_message else None,
        started_at=now,
        finished_at=now,
    )
    db.add(log)
    db.commit()
    return log


def probe_source(source_id: str, db: Session | None = None) -> dict:
    """Safely probe a single registered source (respecting TLS & auth rules)."""
    src = next((s for s in SOURCES_CATALOG if s["id"] == source_id), None)
    if not src:
        raise ValueError(f"Unknown source_id '{source_id}'")

    t0 = time.perf_counter()
    http_status = None
    error_msg = None
    status = "failed"
    test_url = src["url"]
    req_headers = {"User-Agent": "SmartCropAI/2.0"}
    req_timeout = 15.0
    if source_id == "open-meteo-forecast":
        test_url = "https://api.open-meteo.com/v1/forecast?latitude=16.31&longitude=80.44&current=temperature_2m,relative_humidity_2m"
    elif source_id == "met-no":
        test_url = "https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=16.31&lon=80.44"
        req_headers = {"User-Agent": "SmartCropAI/2.0 github.com/mohanvitta7/Smart-Ai-crop"}
    elif source_id == "nrsc-bhuvan":
        test_url = "https://bhuvan-vec1.nrsc.gov.in/bhuvan/wms?service=WMS&request=GetCapabilities"
        req_timeout = 20.0
    elif source_id == "open-meteo-archive":
        test_url = "https://archive-api.open-meteo.com/v1/archive?latitude=16.31&longitude=80.44&start_date=2026-12-15&end_date=2026-12-20&daily=temperature_2m_mean"
    elif source_id == "nasa-power":
        test_url = "https://power.larc.nasa.gov/api/temporal/monthly/point?parameters=T2M&community=AG&longitude=80.44&latitude=16.31&start=2023&end=2023&format=JSON"
    elif source_id == "isric-soilgrids":
        test_url = "https://rest.isric.org/soilgrids/v2.0/properties/query?lon=80.52&lat=16.19&property=phh2o&depth=0-5cm&value=mean"
    elif source_id == "weatherapi":
        key = config.weatherapi_key()
        if not key:
            status, error_msg = "auth_required", "WEATHERAPI_KEY not configured."
            if db:
                log_ingestion(db, source_id, status, error_message=error_msg)
            return {"source_id": source_id, "status": status, "error_message": error_msg}
        test_url = f"https://api.weatherapi.com/v1/current.json?key={key}&q=16.31,80.44"
    elif source_id == "agmarknet-data-gov-in":
        key = config.data_gov_in_key()
        if not key:
            status, error_msg = "auth_required", "DATA_GOV_IN_API_KEY not configured."
            if db:
                log_ingestion(db, source_id, status, error_message=error_msg)
            return {"source_id": source_id, "status": status, "error_message": error_msg}
        test_url = f"{src['url']}?api-key={key}&format=json&limit=1"
        req_timeout = 25.0

    try:
        if source_id == "nrsc-bhuvan":
            with httpx.stream("GET", test_url, headers=req_headers, timeout=req_timeout, follow_redirects=True) as r:
                http_status = r.status_code
                next(r.iter_bytes(), b"")
                status = "success" if r.status_code == 200 else "failed"
                if r.status_code != 200:
                    error_msg = f"HTTP {r.status_code}"
        else:
            r = httpx.get(test_url, headers=req_headers, timeout=req_timeout, follow_redirects=True)
            if r.status_code in (502, 503, 504) and source_id not in ("weatherapi", "agmarknet-data-gov-in"):
                time.sleep(0.5)
                r = httpx.get(test_url, headers=req_headers, timeout=req_timeout, follow_redirects=True)
            http_status = r.status_code
            if r.status_code == 200:
                status = "success"
            elif r.status_code in (401, 403):
                status = "auth_required"
                error_msg = f"HTTP {r.status_code} — authentication/authorization required."
            else:
                status = "failed"
                error_msg = f"HTTP {r.status_code}"
    except Exception as exc:
        error_msg = f"{type(exc).__name__}"
        # Never leak URLs containing API keys in error messages!
        if source_id not in ("weatherapi", "agmarknet-data-gov-in"):
            error_msg = f"{type(exc).__name__}: {str(exc)[:180]}"

    latency = int((time.perf_counter() - t0) * 1000)
    if db:
        log_ingestion(db, source_id, status, http_status=http_status, latency_ms=latency, error_message=error_msg)
    return {
        "source_id": source_id,
        "status": status,
        "http_status": http_status,
        "latency_ms": latency,
        "error_message": error_msg,
    }
