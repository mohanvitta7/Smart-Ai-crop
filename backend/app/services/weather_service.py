"""Enhanced Weather, Soil Moisture, Alert & 4-Month Historical Climate Service.

Uses:
- Open-Meteo Forecast API (LIVE/ESTIMATED model-based weather + wind direction + pressure
  + multi-depth soil moisture 0–81 cm + soil temp + FAO ET0 + 7-day forecast)
- WeatherAPI.com when configured with a valid key (with transparent fallback to Open-Meteo)
- NASA POWER Agroclimatology API (HISTORICAL monthly climatology for 4-month seasonal planning;
  NEVER treats a 7/14-day forecast as a 4-month forecast!)
- Persists historical observations cleanly into SQL DB with deduplication.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import logging
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app import config
from app.data_quality import measurement, now_utc_iso
from app.db.models import ClimateNormal, WeatherObservation
from app.services.source_registry import log_ingestion

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
NASA_POWER_URL = "https://power.larc.nasa.gov/api/temporal/monthly/point"
WEATHERAPI_URL = "https://api.weatherapi.com/v1/forecast.json"

WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog", 51: "Light drizzle", 53: "Moderate drizzle",
    55: "Dense drizzle", 61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    80: "Rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail",
}
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
MONTH_DAYS = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}


def _deg_to_cardinal(deg: float | None) -> str | None:
    if deg is None or not isinstance(deg, (int, float)):
        return None
    return COMPASS[int((deg + 11.25) / 22.5) % 16]


def _derive_weather_alerts(current: dict, daily_forecast: list[dict]) -> list[dict]:
    """Derive practical agricultural weather alerts strictly from returned forecast/current data."""
    alerts = []
    temp = current.get("temperature_c")
    wind = current.get("wind_speed_kph")
    max_temps = [d["max_temp_c"] for d in daily_forecast if isinstance(d.get("max_temp_c"), (int, float))]
    total_rain = sum(d["precipitation_mm"] for d in daily_forecast if isinstance(d.get("precipitation_mm"), (int, float)))
    heavy_days = [d for d in daily_forecast if isinstance(d.get("precipitation_mm"), (int, float)) and d["precipitation_mm"] >= 35]

    if (temp is not None and temp >= 40) or (max_temps and max(max_temps) >= 40):
        alerts.append({
            "severity": "HIGH",
            "type": "HEAT_STRESS",
            "title": "High Heat Warning (>= 40°C)",
            "message": "High temperatures can cause flower drop and severe evapotranspiration. Irrigate during early morning/evening and avoid foliar spraying at midday.",
        })
    if heavy_days:
        dates = ", ".join(d["date"] for d in heavy_days[:3])
        alerts.append({
            "severity": "HIGH",
            "type": "HEAVY_RAIN",
            "title": "Heavy Rainfall Forecast",
            "message": f"Heavy rain (>=35 mm/day) expected on {dates}. Clear field drainage channels and postpone fertilizer top-dressing & pesticide sprays.",
        })
    elif total_rain >= 60:
        alerts.append({
            "severity": "MODERATE",
            "type": "SIGNIFICANT_RAIN",
            "title": "Significant 7-Day Rainfall Expected",
            "message": f"Forecast totals {round(total_rain, 1)} mm over the next 7 days. Defer scheduled irrigation where soil moisture is adequate.",
        })
    if wind is not None and wind >= 30:
        alerts.append({
            "severity": "MODERATE",
            "type": "HIGH_WIND",
            "title": "Strong Wind Advisory",
            "message": f"Current wind speed {wind} km/h. Avoid spraying pesticides (spray drift risk) and check tall maize/banana/support stakes.",
        })
    return alerts


def _latest_hourly_index(hourly_times: list[str], current_time: str | None) -> int:
    if not hourly_times:
        return 0
    if current_time:
        prefix = current_time[:13]  # YYYY-MM-DDTHH
        for i, t in enumerate(hourly_times):
            if t.startswith(prefix):
                return i
    return min(0, len(hourly_times) - 1)


def fetch_live_weather_and_moisture(
    lat: float,
    lon: float,
    preferred_provider: str = "open-meteo",
    db: Session | None = None,
    location_meta: dict | None = None,
) -> dict:
    """Fetch enriched current weather, 7-day forecast, alerts, ET0, and multi-depth soil moisture.

    Automatically falls back from WeatherAPI.com to Open-Meteo if key is missing/invalid/unreachable,
    transparently marking `fallback_used=True`.
    """
    retrieved_at = now_utc_iso()
    fallback_used = False
    fallback_reason = None
    weatherapi_alerts: list[dict] = []

    provider_used = preferred_provider
    wa_data = None
    if preferred_provider == "weatherapi":
        key = config.weatherapi_key()
        if not key:
            fallback_used = True
            fallback_reason = "WEATHERAPI_KEY is not configured; fell back to Open-Meteo."
            provider_used = "open-meteo"
        else:
            try:
                r = httpx.get(
                    WEATHERAPI_URL,
                    params={"key": key, "q": f"{lat},{lon}", "days": 7, "aqi": "no", "alerts": "yes"},
                    timeout=config.HTTP_TIMEOUT_SECONDS,
                )
                if r.status_code == 200:
                    wa_data = r.json()
                    for a in (wa_data.get("alerts") or {}).get("alert") or []:
                        weatherapi_alerts.append({
                            "severity": "HIGH",
                            "type": "PROVIDER_ALERT",
                            "title": a.get("headline") or a.get("event") or "Weather Alert",
                            "message": (a.get("desc") or "")[:280],
                        })
                    if db:
                        log_ingestion(db, "weatherapi", "success", records_ingested=1, http_status=200)
                else:
                    fallback_used = True
                    err_code = None
                    try:
                        err_code = (r.json().get("error") or {}).get("code")
                    except Exception:
                        pass
                    fallback_reason = f"WeatherAPI.com returned HTTP {r.status_code}" + (f" (code {err_code})" if err_code else "") + "; fell back to Open-Meteo."
                    provider_used = "open-meteo"
                    if db:
                        log_ingestion(db, "weatherapi", "auth_required" if r.status_code in (401, 403) else "failed", http_status=r.status_code, error_message=fallback_reason)
            except httpx.HTTPError:
                fallback_used = True
                fallback_reason = "WeatherAPI.com unreachable; fell back to Open-Meteo."
                provider_used = "open-meteo"
                if db:
                    log_ingestion(db, "weatherapi", "failed", error_message="Connection error")

    # Always call Open-Meteo for multi-depth soil moisture & ET0 (and weather if fallback/primary)
    om_data = None
    try:
        r = httpx.get(
            OPEN_METEO_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m,surface_pressure,cloud_cover,weather_code",
                "hourly": "soil_moisture_0_to_1cm,soil_moisture_1_to_3cm,soil_moisture_3_to_9cm,soil_moisture_9_to_27cm,soil_moisture_27_to_81cm,soil_temperature_0cm,et0_fao_evapotranspiration",
                "daily": "temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean,precipitation_sum,precipitation_probability_max,et0_fao_evapotranspiration",
                "past_days": 2,
                "forecast_days": 7,
                "timezone": "Asia/Kolkata",
            },
            timeout=config.HTTP_TIMEOUT_SECONDS,
        )
        if r.status_code == 200:
            om_data = r.json()
            if db:
                log_ingestion(db, "open-meteo-forecast", "success", records_ingested=1, http_status=200)
        elif db:
            log_ingestion(db, "open-meteo-forecast", "failed", http_status=r.status_code)
    except httpx.HTTPError as exc:
        if db:
            log_ingestion(db, "open-meteo-forecast", "failed", error_message=type(exc).__name__)

    if not wa_data and not om_data:
        # Secondary live no-key fallback: MET Norway Locationforecast 2.0
        try:
            from app.weather import fetch_met_no

            met = fetch_met_no(lat, lon)
            return {
                "available": True,
                "quality_status": "DELAYED",
                "provider": "met-no",
                "source_label": met["source_label"],
                "geo_resolution": "MET Norway global forecast grid",
                "fallback_used": True,
                "fallback_reason": fallback_reason or "Open-Meteo rate-limited; using MET Norway fallback.",
                "observed_at": met.get("observed_at"),
                "retrieved_at": retrieved_at,
                "new_record_inserted": False,
                "current": {
                    "temperature_c": met.get("temperature_c"),
                    "humidity_pct": met.get("humidity_pct"),
                    "rainfall_mm": None,
                    "wind_speed_kph": met.get("wind_speed_kph"),
                    "wind_direction_deg": None,
                    "pressure_hpa": None,
                    "cloud_cover_pct": met.get("cloud_cover_pct"),
                    "et0_mm_day": None,
                    "observed_at": met.get("observed_at"),
                },
                "soil_moisture": {"available": False, "quality_status": "UNAVAILABLE", "source": "MET Norway fallback does not include soil moisture"},
                "next_7d_rainfall_mm": None,
                "daily_forecast": [],
            }
        except Exception:
            pass
        if db:
            stale = _build_delayed_fallback_from_db(db, lat, lon, fallback_reason)
            if stale is not None:
                return stale
        return {
            "available": False,
            "quality_status": "UNAVAILABLE",
            "provider": provider_used,
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
            "retrieved_at": retrieved_at,
            "new_record_inserted": False,
            "message": "No weather provider could be reached. Try again later or enter values manually.",
        }

    # Build soil moisture from Open-Meteo (model-based ESTIMATED, clearly distinguished from AP DES physical sensors)
    soil_moisture = {"available": False, "quality_status": "UNAVAILABLE", "source": "Open-Meteo Land Surface Model (NOT AP DES ground probe)"}
    et0_today = None
    if om_data:
        hourly = om_data.get("hourly") or {}
        cur_time = (om_data.get("current") or {}).get("time")
        idx = _latest_hourly_index(hourly.get("time") or [], cur_time)

        def _hval(k: str) -> float | None:
            arr = hourly.get(k) or []
            return arr[idx] if idx < len(arr) and isinstance(arr[idx], (int, float)) else None

        def _pct(v: float | None) -> float | None:
            return round(v * 100.0, 1) if v is not None else None

        sm_surf = _hval("soil_moisture_3_to_9cm") or _hval("soil_moisture_0_to_1cm")
        sm_root = _hval("soil_moisture_9_to_27cm")
        sm_deep = _hval("soil_moisture_27_to_81cm")
        soil_temp = _hval("soil_temperature_0cm")

        daily = om_data.get("daily") or {}
        daily_et0 = daily.get("et0_fao_evapotranspiration") or []
        et0_today = daily_et0[2] if len(daily_et0) > 2 else (daily_et0[0] if daily_et0 else None)

        soil_moisture = {
            "available": any(x is not None for x in (sm_surf, sm_root, sm_deep)),
            "quality_status": "ESTIMATED",
            "source": "Open-Meteo Model-Based Soil Moisture (~11 km grid; NOT AP DES physical sensor)",
            "observed_at": (hourly.get("time") or [None])[idx] if hourly.get("time") else cur_time,
            "retrieved_at": retrieved_at,
            "depths": [
                {"label": "Surface (0–9 cm)", "m3_m3": sm_surf, "vwc_pct": _pct(sm_surf)},
                {"label": "Root zone (9–27 cm ≈ 30 cm)", "m3_m3": sm_root, "vwc_pct": _pct(sm_root)},
                {"label": "Subsoil (27–81 cm ≈ 60 cm)", "m3_m3": sm_deep, "vwc_pct": _pct(sm_deep)},
                {"label": "Deep (100 cm sensor)", "m3_m3": None, "vwc_pct": None, "status": "UNAVAILABLE (AP DES TLS/API unavailable)"},
            ],
            "surface_pct": _pct(sm_surf),
            "root_zone_pct": _pct(sm_root),
            "deep_pct": _pct(sm_deep),
            "soil_temperature_0cm_c": soil_temp,
            "et0_mm_day": et0_today,
        }

    # Build normalized current weather & 7-day forecast
    if wa_data:
        cur = wa_data.get("current") or {}
        fc_days = ((wa_data.get("forecast") or {}).get("forecastday") or [])
        current = {
            "temperature_c": cur.get("temp_c"),
            "humidity_pct": cur.get("humidity"),
            "rainfall_mm": cur.get("precip_mm"),
            "wind_speed_kph": cur.get("wind_kph"),
            "wind_direction_deg": cur.get("wind_degree"),
            "wind_direction_cardinal": cur.get("wind_dir"),
            "pressure_hpa": cur.get("pressure_mb"),
            "cloud_cover_pct": cur.get("cloud"),
            "weather_description": (cur.get("condition") or {}).get("text"),
            "observed_at": cur.get("last_updated"),
            "timezone": (wa_data.get("location") or {}).get("tz_id") or "Asia/Kolkata",
            "et0_mm_day": et0_today,
        }
        forecast = [
            {
                "date": d.get("date"),
                "max_temp_c": (d.get("day") or {}).get("maxtemp_c"),
                "min_temp_c": (d.get("day") or {}).get("mintemp_c"),
                "humidity_pct": (d.get("day") or {}).get("avghumidity"),
                "precipitation_mm": (d.get("day") or {}).get("totalprecip_mm"),
                "rain_probability_pct": (d.get("day") or {}).get("daily_chance_of_rain"),
                "et0_mm_day": None,
            }
            for d in fc_days[:7]
        ]
        source_label = "WeatherAPI.com"
        quality_status = "LIVE"
        geo_res = "station/model fused point"
    else:
        cur = om_data.get("current") or {}
        daily = om_data.get("daily") or {}
        current = {
            "temperature_c": cur.get("temperature_2m"),
            "humidity_pct": cur.get("relative_humidity_2m"),
            "rainfall_mm": cur.get("precipitation"),
            "wind_speed_kph": cur.get("wind_speed_10m"),
            "wind_direction_deg": cur.get("wind_direction_10m"),
            "wind_direction_cardinal": _deg_to_cardinal(cur.get("wind_direction_10m")),
            "pressure_hpa": cur.get("surface_pressure"),
            "cloud_cover_pct": cur.get("cloud_cover"),
            "weather_description": WMO_CODES.get(cur.get("weather_code"), "Current conditions"),
            "observed_at": cur.get("time"),
            "timezone": om_data.get("timezone", "Asia/Kolkata"),
            "et0_mm_day": et0_today,
        }
        times = daily.get("time") or []
        forecast = []
        for i in range(2, min(len(times), 9)):
            forecast.append({
                "date": times[i],
                "max_temp_c": (daily.get("temperature_2m_max") or [None] * 10)[i],
                "min_temp_c": (daily.get("temperature_2m_min") or [None] * 10)[i],
                "humidity_pct": (daily.get("relative_humidity_2m_mean") or [None] * 10)[i],
                "precipitation_mm": (daily.get("precipitation_sum") or [None] * 10)[i],
                "rain_probability_pct": (daily.get("precipitation_probability_max") or [None] * 10)[i],
                "et0_mm_day": (daily.get("et0_fao_evapotranspiration") or [None] * 10)[i],
            })
        source_label = "Open-Meteo Weather API"
        quality_status = "ESTIMATED"  # Model-based current conditions, honestly labeled
        geo_res = "~11 km model grid"

    alerts = weatherapi_alerts + _derive_weather_alerts(current, forecast)
    past_48h_rain = None
    if om_data:
        ps = (om_data.get("daily") or {}).get("precipitation_sum") or []
        vals = [x for x in ps[:2] if isinstance(x, (int, float))]
        past_48h_rain = round(sum(vals), 1) if vals else None
    next_7d_rain = round(sum(d["precipitation_mm"] for d in forecast if isinstance(d.get("precipitation_mm"), (int, float))), 1) if forecast else None

    new_record_inserted = False
    if db:
        obs_key = f"{provider_used}|{round(lat,3)}|{round(lon,3)}|{current.get('observed_at')}"
        dedup = hashlib.sha256(obs_key.encode()).hexdigest()[:40]
        exists = db.scalar(select(WeatherObservation).where(WeatherObservation.dedup_key == dedup))
        if exists is None:
            meta = location_meta or {}
            db.add(
                WeatherObservation(
                    dedup_key=dedup,
                    state_name=meta.get("state"),
                    district_name=meta.get("district"),
                    mandal_name=meta.get("mandal"),
                    village_name=meta.get("village"),
                    lat=lat,
                    lon=lon,
                    lat_round=round(lat, 3),
                    lon_round=round(lon, 3),
                    temperature_c=current["temperature_c"],
                    humidity_pct=current["humidity_pct"],
                    rainfall_mm=current["rainfall_mm"],
                    wind_speed_kph=current["wind_speed_kph"],
                    wind_direction_deg=current["wind_direction_deg"],
                    wind_direction_cardinal=current["wind_direction_cardinal"],
                    pressure_hpa=current["pressure_hpa"],
                    cloud_cover_pct=current["cloud_cover_pct"],
                    weather_description=current["weather_description"],
                    et0_mm_day=et0_today,
                    soil_moisture_surface_pct=soil_moisture.get("surface_pct"),
                    soil_moisture_root_pct=soil_moisture.get("root_zone_pct"),
                    soil_moisture_deep_pct=soil_moisture.get("deep_pct"),
                    soil_temp_c=soil_moisture.get("soil_temperature_0cm_c"),
                    provider=provider_used,
                    source=source_label,
                    geo_resolution=geo_res,
                    quality_status=quality_status,
                    observed_at=current.get("observed_at"),
                )
            )
            db.commit()
            new_record_inserted = True

    next_update_ist = (datetime.now(IST) + timedelta(minutes=15)).isoformat(timespec="seconds")
    return {
        "available": True,
        "provider": provider_used,
        "source_label": source_label,
        "quality_status": quality_status,
        "geo_resolution": geo_res,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "retrieved_at": retrieved_at,
        "next_scheduled_update_ist": next_update_ist,
        "is_stale": False,
        "new_record_inserted": new_record_inserted,
        "current": current,
        "measurements": {
            "temperature": measurement(current["temperature_c"], "°C", source_label, quality_status, geo_res, current["observed_at"], retrieved_at),
            "humidity": measurement(current["humidity_pct"], "%", source_label, quality_status, geo_res, current["observed_at"], retrieved_at),
            "rainfall_current": measurement(current["rainfall_mm"], "mm", source_label, quality_status, geo_res, current["observed_at"], retrieved_at),
            "wind_speed": measurement(current["wind_speed_kph"], "km/h", source_label, quality_status, geo_res, current["observed_at"], retrieved_at),
            "pressure": measurement(current["pressure_hpa"], "hPa", source_label, quality_status, geo_res, current["observed_at"], retrieved_at),
            "et0": measurement(et0_today, "mm/day", "Open-Meteo FAO-56 ET0", "ESTIMATED", "~11 km model grid", current["observed_at"], retrieved_at),
        },
        "past_48h_rainfall_mm": past_48h_rain,
        "next_7d_rainfall_mm": next_7d_rain,
        "daily_forecast": forecast,
        "soil_moisture": soil_moisture,
        "alerts": alerts,
        "forecast_horizon_note": "Short-term forecast covers up to 7 days only. For 4-month crop planning, SmartCrop AI uses NASA POWER multi-year historical monthly climatology — never a 7/14-day forecast.",
    }


def _build_delayed_fallback_from_db(
    db: Session,
    lat: float,
    lon: float,
    reason: str | None = None,
) -> dict | None:
    """Return the latest stored WeatherObservation explicitly marked DELAYED when live APIs fail."""
    lat_r, lon_r = round(lat, 3), round(lon, 3)
    row = db.scalars(
        select(WeatherObservation)
        .where(
            WeatherObservation.lat_round.between(lat_r - 0.05, lat_r + 0.05),
            WeatherObservation.lon_round.between(lon_r - 0.05, lon_r + 0.05),
        )
        .order_by(desc(WeatherObservation.retrieved_at))
        .limit(1)
    ).first()
    if row is None:
        return None
    ret_iso = row.retrieved_at.isoformat() if row.retrieved_at else now_utc_iso()
    return {
        "available": True,
        "provider": row.provider,
        "source_label": f"{row.source} (Cached — Delayed)",
        "quality_status": "DELAYED",
        "geo_resolution": row.geo_resolution,
        "fallback_used": True,
        "fallback_reason": reason or "Upstream weather service unavailable; showing last stored observation marked DELAYED.",
        "retrieved_at": ret_iso,
        "next_scheduled_update_ist": (datetime.now(IST) + timedelta(minutes=15)).isoformat(timespec="seconds"),
        "is_stale": True,
        "new_record_inserted": False,
        "current": {
            "temperature_c": row.temperature_c,
            "humidity_pct": row.humidity_pct,
            "rainfall_mm": row.rainfall_mm,
            "wind_speed_kph": row.wind_speed_kph,
            "wind_direction_deg": row.wind_direction_deg,
            "wind_direction_cardinal": row.wind_direction_cardinal,
            "pressure_hpa": row.pressure_hpa,
            "cloud_cover_pct": row.cloud_cover_pct,
            "weather_description": row.weather_description,
            "observed_at": row.observed_at,
            "timezone": "Asia/Kolkata",
            "et0_mm_day": row.et0_mm_day,
        },
        "measurements": {},
        "past_48h_rainfall_mm": None,
        "next_7d_rainfall_mm": None,
        "daily_forecast": [],
        "soil_moisture": {
            "available": row.soil_moisture_root_pct is not None,
            "quality_status": "DELAYED",
            "source": "Cached Open-Meteo model soil moisture (Delayed)",
            "surface_pct": row.soil_moisture_surface_pct,
            "root_zone_pct": row.soil_moisture_root_pct,
            "deep_pct": row.soil_moisture_deep_pct,
            "depths": [
                {"label": "Surface (0–9 cm)", "vwc_pct": row.soil_moisture_surface_pct},
                {"label": "Root zone (9–27 cm ≈ 30 cm)", "vwc_pct": row.soil_moisture_root_pct},
                {"label": "Subsoil (27–81 cm ≈ 60 cm)", "vwc_pct": row.soil_moisture_deep_pct},
            ],
        },
        "alerts": [],
        "forecast_horizon_note": "Showing delayed cached observation because live provider was unreachable.",
    }


def get_weather_with_freshness(
    lat: float,
    lon: float,
    preferred_provider: str = "open-meteo",
    db: Session | None = None,
    location_meta: dict | None = None,
    max_age_minutes: int = 15,
) -> dict:
    """Serve live weather if DB cache is stale (> max_age_minutes), or fresh cached observation."""
    if db is not None:
        lat_r, lon_r = round(lat, 3), round(lon, 3)
        latest = db.scalars(
            select(WeatherObservation)
            .where(
                WeatherObservation.lat_round.between(lat_r - 0.05, lat_r + 0.05),
                WeatherObservation.lon_round.between(lon_r - 0.05, lon_r + 0.05),
            )
            .order_by(desc(WeatherObservation.retrieved_at))
            .limit(1)
        ).first()
        if latest is not None and latest.retrieved_at is not None:
            ret_dt = latest.retrieved_at
            if ret_dt.tzinfo is None:
                ret_dt = ret_dt.replace(tzinfo=timezone.utc)
            age_min = (datetime.now(timezone.utc) - ret_dt).total_seconds() / 60.0
            if age_min <= max_age_minutes:
                # Fetch full forecast/moisture if we have internet, or return fresh DB snapshot
                res = fetch_live_weather_and_moisture(lat, lon, preferred_provider, db, location_meta)
                if res.get("available"):
                    return res
    return fetch_live_weather_and_moisture(lat, lon, preferred_provider, db, location_meta)


def fetch_historical_climate_normals(
    lat: float,
    lon: float,
    db: Session | None = None,
    start_year: int = 2019,
    end_year: int = 2024,
) -> dict:
    """Retrieve or load cached monthly climatology from NASA POWER (2019–2024)."""
    lat_r, lon_r = round(lat, 2), round(lon, 2)
    if db is not None:
        cached = db.scalars(
            select(ClimateNormal)
            .where(
                ClimateNormal.lat_round == lat_r,
                ClimateNormal.lon_round == lon_r,
                ClimateNormal.source == "NASA POWER Agroclimatology",
            )
            .order_by(ClimateNormal.month)
        ).all()
        if len(cached) == 12:
            return {
                "available": True,
                "source": "NASA POWER Agroclimatology (DB cache)",
                "period": cached[0].period_label,
                "quality_status": "HISTORICAL",
                "geo_resolution": "~0.5° × 0.625° grid",
                "months": [
                    {
                        "month": c.month,
                        "t2m_c": c.t2m_c,
                        "t2m_max_c": c.t2m_max_c,
                        "t2m_min_c": c.t2m_min_c,
                        "rh2m_pct": c.rh2m_pct,
                        "precip_mm_day": c.precip_mm_day,
                        "precip_mm_month": c.precip_mm_month,
                    }
                    for c in cached
                ],
            }

    try:
        r = httpx.get(
            NASA_POWER_URL,
            params={
                "parameters": "T2M,T2M_MAX,T2M_MIN,RH2M,PRECTOTCORR",
                "community": "AG",
                "longitude": lon,
                "latitude": lat,
                "start": start_year,
                "end": end_year,
                "format": "JSON",
            },
            timeout=15.0,
        )
        if r.status_code != 200:
            if db:
                log_ingestion(db, "nasa-power", "failed", http_status=r.status_code)
            return {"available": False, "quality_status": "UNAVAILABLE", "source": "NASA POWER", "months": []}
        params = (r.json().get("properties") or {}).get("parameter") or {}
    except httpx.HTTPError as exc:
        if db:
            log_ingestion(db, "nasa-power", "failed", error_message=type(exc).__name__)
        return {"available": False, "quality_status": "UNAVAILABLE", "source": "NASA POWER", "months": []}

    months = []
    period_label = f"{start_year}–{end_year}"
    for m in range(1, 13):
        def _avg(pname: str) -> float | None:
            series = params.get(pname) or {}
            vals = [v for k, v in series.items() if len(k) == 6 and k.endswith(f"{m:02d}") and isinstance(v, (int, float)) and v > -900]
            return round(sum(vals) / len(vals), 2) if vals else None

        p_day = _avg("PRECTOTCORR")
        p_month = round(p_day * MONTH_DAYS[m], 1) if p_day is not None else None
        row_data = {
            "month": m,
            "t2m_c": _avg("T2M"),
            "t2m_max_c": _avg("T2M_MAX"),
            "t2m_min_c": _avg("T2M_MIN"),
            "rh2m_pct": _avg("RH2M"),
            "precip_mm_day": p_day,
            "precip_mm_month": p_month,
        }
        months.append(row_data)

        if db is not None:
            exists = db.scalar(
                select(ClimateNormal).where(
                    ClimateNormal.lat_round == lat_r,
                    ClimateNormal.lon_round == lon_r,
                    ClimateNormal.month == m,
                    ClimateNormal.source == "NASA POWER Agroclimatology",
                )
            )
            if exists is None:
                db.add(
                    ClimateNormal(
                        lat_round=lat_r,
                        lon_round=lon_r,
                        **row_data,
                        period_label=period_label,
                        source="NASA POWER Agroclimatology",
                        quality_status="HISTORICAL",
                    )
                )

    if db is not None:
        db.commit()
        log_ingestion(db, "nasa-power", "success", records_ingested=12, http_status=200)

    return {
        "available": True,
        "source": "NASA POWER Agroclimatology",
        "period": period_label,
        "quality_status": "HISTORICAL",
        "geo_resolution": "~0.5° × 0.625° grid",
        "months": months,
    }


def seasonal_climate_summary(climate: dict, season: str) -> dict:
    """Compute 4-month historical climate summary for Kharif (Jun–Sep), Rabi (Nov–Feb), or Zaid (Mar–Jun)."""
    season_months = {
        "Kharif": [6, 7, 8, 9],
        "Rabi": [11, 12, 1, 2],
        "Zaid": [3, 4, 5, 6],
    }.get(season, [6, 7, 8, 9])
    if not climate.get("available") or not climate.get("months"):
        return {"season": season, "months": season_months, "available": False, "quality_status": "UNAVAILABLE"}
    selected = [m for m in climate["months"] if m["month"] in season_months]
    temps = [m["t2m_c"] for m in selected if m["t2m_c"] is not None]
    rhs = [m["rh2m_pct"] for m in selected if m["rh2m_pct"] is not None]
    rains = [m["precip_mm_month"] for m in selected if m["precip_mm_month"] is not None]
    return {
        "season": season,
        "months": season_months,
        "available": True,
        "quality_status": "HISTORICAL",
        "period": climate.get("period"),
        "source": climate.get("source"),
        "avg_temp_c": round(sum(temps) / len(temps), 1) if temps else None,
        "avg_humidity_pct": round(sum(rhs) / len(rhs), 1) if rhs else None,
        "total_rainfall_mm": round(sum(rains), 1) if rains else None,
        "monthly_breakdown": selected,
    }


def compute_weather_alerts(live_weather: dict) -> dict:
    """Derive transparent agricultural weather alerts & sowing advice from current + 7-day forecast."""
    if not live_weather.get("available"):
        return {"alerts": [], "sowing_advice": "Weather unavailable — verify local forecast before sowing."}

    cur = live_weather.get("current") or {}
    forecast = live_weather.get("daily_forecast") or []
    alerts: list[dict] = []

    max_daily_rain = max((d.get("rain_mm") or 0.0 for d in forecast), default=0.0)
    total_7d_rain = sum((d.get("rain_mm") or 0.0 for d in forecast))
    max_temp = max(
        [cur.get("temperature_c") or 0.0, *(d.get("temp_max_c") or 0.0 for d in forecast)],
        default=0.0,
    )

    if max_daily_rain >= 35.0:
        alerts.append({
            "type": "heavy_rainfall",
            "severity": "high",
            "title": "Heavy Rainfall Alert",
            "message": f"Forecast shows up to {round(max_daily_rain, 1)} mm/day. Ensure field drainage and delay fertilizer/pesticide spraying.",
        })
    if max_temp >= 40.0:
        alerts.append({
            "type": "heatwave",
            "severity": "high",
            "title": "Heatwave Warning",
            "message": f"Peak temperature reaches {round(max_temp, 1)} °C. Irrigate during early morning/evening and use mulching.",
        })
    if total_7d_rain < 5.0 and max_temp >= 34.0:
        alerts.append({
            "type": "dry_spell",
            "severity": "medium",
            "title": "Dry Spell / Moisture Stress Indicator",
            "message": f"Only {round(total_7d_rain, 1)} mm rain forecast over 7 days with {round(max_temp, 1)} °C peak. Plan supplemental irrigation.",
        })

    if max_daily_rain >= 35.0:
        sowing_advice = "Hold sowing during heavy rain window (>35 mm/day) to prevent seed washout and waterlogging."
    elif 5.0 <= total_7d_rain <= 60.0 and max_temp < 38.0:
        sowing_advice = "Favorable 7-day moisture and temperature window for land preparation and sowing."
    else:
        sowing_advice = "Dry 7-day window — ensure pre-sowing irrigation or wait for monsoon onset before dryland sowing."

    return {"alerts": alerts, "sowing_advice": sowing_advice, "rain_7d_mm": round(total_7d_rain, 1)}
