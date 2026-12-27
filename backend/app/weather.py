"""Weather providers: Open-Meteo, OpenWeather and WeatherAPI.com.

IMPORTANT – rainfall: the Kaggle dataset's `rainfall` column has no documented aggregation period.
No API value can be verified to match it, so rainfall is NEVER auto-filled for the model. API
precipitation is returned only as a clearly labelled reference.
"""
import re
import unicodedata
from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock
from time import monotonic

import httpx

from app import config
from app.districts import find_district
from app.location_search import LocationSearchError, geocode_results

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
OPENWEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
WEATHERAPI_URL = "https://api.weatherapi.com/v1/forecast.json"
CACHE_TTL_SECONDS = 300
_weather_cache: dict[tuple[str, float, float], tuple[float, dict]] = {}
_weather_cache_lock = Lock()
_DISTRICT_GEOCODER_QUERIES = {"kamrup metro": ("Guwahati",)}

RAINFALL_NOTE = ("Rainfall is not filled in automatically. The Kaggle training data does not document "
                 "the period its rainfall values cover, so a live API value cannot be matched to it. "
                 "Please enter the rainfall figure you want the model to use. The API precipitation "
                 "shown here is for reference only.")


class WeatherError(Exception):
    """User-safe error message (never contains URLs or API keys)."""


class ProviderNotConfigured(WeatherError):
    pass


def _get_json(url: str, params: dict, service: str) -> dict:
    try:
        r = httpx.get(url, params=params, timeout=10.0)
    except httpx.HTTPError:
        # Deliberately not including the exception text: it can contain the request URL (and API key).
        raise WeatherError(f"{service} could not be reached. Check your internet connection, or switch to manual weather entry.")
    if r.status_code == 401:
        raise WeatherError(f"{service} rejected the request (HTTP 401). Check that the server-side API key is valid and active.")
    if r.status_code == 403:
        raise WeatherError(f"{service} denied the request (HTTP 403). Check the API key permissions and forecast access for your plan.")
    if r.status_code == 429:
        raise WeatherError(f"{service} rate limit reached. Wait briefly before retrying, or use manual weather entry.")
    if r.status_code != 200:
        raise WeatherError(f"{service} returned an error (HTTP {r.status_code}). Try again later or use manual weather entry.")
    try:
        data = r.json()
    except ValueError:
        raise WeatherError(f"{service} returned an unreadable response. Use manual weather entry.")
    if not isinstance(data, dict):
        raise WeatherError(f"{service} returned an unreadable response. Use manual weather entry.")
    api_error = data.get("error")
    if service == "WeatherAPI.com" and isinstance(api_error, dict):
        code = api_error.get("code")
        if code in (1009, 2009):
            raise WeatherError("WeatherAPI.com request quota reached. Wait before retrying, or use manual weather entry.")
        if code == 1006:
            raise WeatherError("WeatherAPI.com could not find weather for these coordinates. Try another location or use manual weather entry.")
        raise WeatherError("WeatherAPI.com rejected the request. Check the API key, location, and forecast access for your plan.")
    return data


def _normalize_location(value: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", ascii_name.casefold()).strip()


def _same_location_name(left: str, right: str) -> bool:
    left_name = _normalize_location(left)
    right_name = _normalize_location(right)
    for suffix in (" district", " subdistrict", " taluk", " taluka"):
        left_name = left_name.removesuffix(suffix)
        right_name = right_name.removesuffix(suffix)
    aliases = {
        "delhi": {"national capital territory of delhi", "nct of delhi"},
        "jammu and kashmir": {"jammu kashmir"},
        "odisha": {"orissa"},
        "puducherry": {"pondicherry"},
        "uttarakhand": {"uttaranchal"},
        "kamrup metro": {"kamrup metropolitan"},
    }
    return (
        left_name == right_name
        or left_name in aliases.get(right_name, set())
        or right_name in aliases.get(left_name, set())
    )


def _geocode_district(state: str, district: str) -> dict:
    queries = [district]
    normalized_district = _normalize_location(district)
    for suffix in (" urban", " rural", " suburban", " metropolitan", " metro"):
        if normalized_district.endswith(suffix):
            base_name = district[: -len(suffix)].strip()
            if base_name:
                queries.append(base_name)
            break
    queries.extend(_DISTRICT_GEOCODER_QUERIES.get(normalized_district, ()))
    for query in queries:
        try:
            results = geocode_results(query, count=100)
        except LocationSearchError as error:
            raise WeatherError(str(error))
        state_results = [
            item
            for item in results
            if item.get("admin1") and _same_location_name(str(item["admin1"]), state)
        ]
        district_results = [
            item
            for item in state_results
            if (
                item.get("admin2")
                and _same_location_name(str(item["admin2"]), district)
            )
            or (
                item.get("name")
                and _same_location_name(str(item["name"]), district)
            )
        ]
        match = next(iter(district_results), None)
        if match:
            return match
    raise WeatherError(
        f"No geocoded coordinates are available for {district}, {state}. "
        "Use browser location or manual weather entry."
    )


def resolve_location(
    state: str,
    district: str,
    village: str | None = None,
    subdistrict: str | None = None,
) -> dict:
    d = find_district(state, district)
    if d is None:
        raise KeyError(f"Unknown district '{district}' for {state}")
    if d["lat"] is None or d["lon"] is None:
        match = _geocode_district(state, d["name"])
        base = {
            "label": f"{d['name']}, {state}",
            "lat": match["latitude"],
            "lon": match["longitude"],
            "method": "geocoded_district",
            "note": "Approximate representative coordinates from Open-Meteo Geocoding.",
        }
    else:
        base = {
            "label": f"{d['name']}, {state}",
            "lat": d["lat"],
            "lon": d["lon"],
            "method": "district_centre",
            "note": "Approximate district-headquarters coordinates from the existing project directory.",
        }
    if not village or not village.strip():
        return base
    try:
        results = geocode_results(village.strip(), count=100)
    except LocationSearchError:
        base["note"] = "Village lookup failed, so district-level coordinates were used."
        return base
    state_results = [
        hit
        for hit in results
        if hit.get("admin1") and _same_location_name(str(hit["admin1"]), state)
    ]
    matching_subdistrict = [
        hit
        for hit in state_results
        if subdistrict
        and any(
            value
            and _same_location_name(str(value), subdistrict)
            for value in (hit.get("admin2"), hit.get("admin3"), hit.get("admin4"))
        )
    ]
    matching_district = [
        hit
        for hit in state_results
        if hit.get("admin2")
        and _same_location_name(str(hit["admin2"]), d["name"])
    ]
    candidates = matching_subdistrict or matching_district
    if candidates:
        hit = candidates[0]
        return {
            "label": f"{hit.get('name')}, {district}, {state}",
            "lat": hit["latitude"],
            "lon": hit["longitude"],
            "method": "geocoded_village",
            "note": "Village or town coordinates from the Open-Meteo Geocoding API.",
        }
    base["note"] = (
        f"'{village.strip()}' was not found in the selected administrative area; "
        "district-level coordinates were used."
    )
    return base


def resolve_coordinates(
    state: str | None,
    district: str | None,
    village: str | None,
    latitude: float | None = None,
    longitude: float | None = None,
    subdistrict: str | None = None,
    location_method: str = "browser_geolocation",
) -> dict:
    if (latitude is None) != (longitude is None):
        raise ValueError("Both latitude and longitude are required.")
    if latitude is not None and longitude is not None:
        place = f" near {district}, {state}" if state and district else ""
        if location_method == "geocoded_place":
            return {
                "label": f"{village or 'Selected location'}{place}",
                "lat": latitude,
                "lon": longitude,
                "method": "geocoded_place",
                "note": "Coordinates from the selected Open-Meteo geocoding result.",
            }
        return {
            "label": f"Browser location{place}",
            "lat": latitude,
            "lon": longitude,
            "method": "browser_geolocation",
            "note": "Browser-provided coordinates were used for this weather lookup.",
        }
    if not state or not district:
        raise ValueError("Choose a state and district, or use browser location.")
    return resolve_location(state, district, village, subdistrict)


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sum(values) -> float | None:
    vals = [v for v in values if isinstance(v, (int, float))]
    return round(sum(vals), 1) if vals else None


def _daily_forecasts(daily: dict, start: int = 0, end: int | None = None) -> list[dict]:
    fields = (
        "time", "temperature_2m_max", "temperature_2m_min", "relative_humidity_2m_mean",
        "precipitation_sum", "precipitation_probability_max",
    )
    arrays = [daily.get(field) or [] for field in fields]
    stop = min((len(values) for values in arrays), default=0)
    if end is not None:
        stop = min(stop, end)
    forecasts = []
    for index in range(start, stop):
        date, maximum, minimum, humidity, precipitation, chance = (values[index] for values in arrays)
        forecasts.append({
            "date": date,
            "max_temp_c": maximum,
            "min_temp_c": minimum,
            "humidity_pct": humidity,
            "precipitation_mm": precipitation,
            "rain_probability_pct": chance,
        })
    return forecasts


def _weatherapi_forecasts(forecast_days: list) -> list[dict]:
    result = []
    for day in forecast_days[:7]:
        day_data = day.get("day") or {}
        result.append({
            "date": day.get("date"),
            "max_temp_c": day_data.get("maxtemp_c"),
            "min_temp_c": day_data.get("mintemp_c"),
            "humidity_pct": day_data.get("avghumidity"),
            "precipitation_mm": day_data.get("totalprecip_mm"),
            "rain_probability_pct": day_data.get("daily_chance_of_rain"),
        })
    return result


def fetch_open_meteo(lat: float, lon: float) -> dict:
    data = _get_json(OPEN_METEO_URL, {
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,cloud_cover,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean,precipitation_sum,precipitation_probability_max",
        "past_days": 7, "forecast_days": 7,
        "timezone": "Asia/Kolkata",
    }, "Open-Meteo")
    cur = data.get("current") or {}
    temp, hum = cur.get("temperature_2m"), cur.get("relative_humidity_2m")
    if temp is None or hum is None:
        raise WeatherError("Open-Meteo did not return temperature and humidity for this location. Use manual weather entry.")
    daily = (data.get("daily") or {}).get("precipitation_sum") or []
    daily_data = data.get("daily") or {}
    forecasts = _daily_forecasts(daily_data, start=7, end=14)
    weather_code = cur.get("weather_code")
    condition = {
        0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
        45: "Fog", 48: "Depositing rime fog", 51: "Light drizzle", 53: "Moderate drizzle",
        55: "Dense drizzle", 61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
        71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow", 80: "Rain showers",
        81: "Moderate rain showers", 82: "Violent rain showers", 95: "Thunderstorm",
        96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail",
    }.get(weather_code, "Current conditions")
    return {
        "provider": "open-meteo",
        "source_label": "Open-Meteo Weather API",
        "data_kind": "Model-based current conditions (not a ground-station reading).",
        "temperature_c": round(float(temp), 1),
        "humidity_pct": round(float(hum), 0),
        "wind_speed_kph": cur.get("wind_speed_10m"),
        "cloud_cover_pct": cur.get("cloud_cover"),
        "weather_description": condition,
        "weather_icon_url": None,
        "observed_at": cur.get("time"),
        "observed_timezone": data.get("timezone", "Asia/Kolkata"),
        "retrieved_at": _now_utc(),
        "daily_forecast": forecasts,
        "reference_precipitation": {
            "current_hour_mm": cur.get("precipitation"),
            "current_precipitation_mm": cur.get("precipitation"),
            "past_7_days_mm": _sum(daily[0:7]),
            "today_and_next_6_days_forecast_mm": _sum(daily[7:14]),
            "current_value_description": "Current-hour model precipitation.",
            "forecast_value_description": "Daily forecast precipitation totals; reference only.",
            "note": "Reference only. Not matched to the dataset's rainfall definition.",
        },
        "rainfall_usable_for_model": False,
        "rainfall_note": RAINFALL_NOTE,
    }


def fetch_openweather(lat: float, lon: float) -> dict:
    key = config.openweather_key()
    if not key:
        raise ProviderNotConfigured("OpenWeather is not configured on the server. Use Open-Meteo or manual entry.")
    data = _get_json(OPENWEATHER_URL, {"lat": lat, "lon": lon, "appid": key, "units": "metric"}, "OpenWeather")
    main = data.get("main") or {}
    if main.get("temp") is None or main.get("humidity") is None:
        raise WeatherError("OpenWeather did not return temperature and humidity. Use manual weather entry.")
    observed = None
    if isinstance(data.get("dt"), (int, float)):
        observed = datetime.fromtimestamp(data["dt"], tz=timezone.utc).isoformat(timespec="seconds")
    wind_speed_ms = (data.get("wind") or {}).get("speed")
    weather_condition = (data.get("weather") or [{}])[0]
    return {
        "provider": "openweather",
        "source_label": "OpenWeather Current Weather API",
        "data_kind": "Current conditions reported by OpenWeather (may be model- or station-derived).",
        "temperature_c": round(float(main["temp"]), 1),
        "humidity_pct": round(float(main["humidity"]), 0),
        "wind_speed_kph": round(float(wind_speed_ms) * 3.6, 1) if isinstance(wind_speed_ms, (int, float)) else None,
        "cloud_cover_pct": (data.get("clouds") or {}).get("all"),
        "weather_description": weather_condition.get("description"),
        "weather_icon_url": (
            f"https://openweathermap.org/img/wn/{weather_condition.get('icon')}@2x.png"
            if weather_condition.get("icon") else None
        ),
        "observed_at": observed,
        "observed_timezone": "UTC",
        "retrieved_at": _now_utc(),
        "daily_forecast": [],
        "reference_precipitation": {
            "current_hour_mm": (data.get("rain") or {}).get("1h", 0.0),
            "current_precipitation_mm": (data.get("rain") or {}).get("1h", 0.0),
            "past_7_days_mm": None,
            "today_and_next_6_days_forecast_mm": None,
            "current_value_description": "OpenWeather rain.1h value; previous hour accumulation.",
            "forecast_value_description": "No forecast requested from the current-conditions endpoint.",
            "note": "Only the last hour of rain is available from this endpoint. Not matched to the dataset's rainfall definition.",
        },
        "rainfall_usable_for_model": False,
        "rainfall_note": RAINFALL_NOTE,
    }


def fetch_weatherapi(lat: float, lon: float) -> dict:
    key = config.weatherapi_key()
    if not key:
        raise ProviderNotConfigured("WeatherAPI.com is not configured on the server. Set WEATHERAPI_KEY in backend/.env or use another provider.")
    data = _get_json(WEATHERAPI_URL, {
        "key": key, "q": f"{lat},{lon}", "days": 7, "aqi": "no", "alerts": "no",
    }, "WeatherAPI.com")
    current = data.get("current") or {}
    if current.get("temp_c") is None or current.get("humidity") is None:
        raise WeatherError("WeatherAPI.com did not return temperature and humidity. Use manual weather entry.")
    condition = current.get("condition") or {}
    forecast_days = ((data.get("forecast") or {}).get("forecastday") or [])
    location = data.get("location") or {}
    observed_at = current.get("last_updated")
    observed_timezone = location.get("tz_id") or "local"
    if not observed_at and isinstance(current.get("last_updated_epoch"), (int, float)):
        observed_at = datetime.fromtimestamp(current["last_updated_epoch"], tz=timezone.utc).isoformat(timespec="seconds")
        observed_timezone = "UTC"
    icon = condition.get("icon")
    return {
        "provider": "weatherapi",
        "source_label": "WeatherAPI.com Current and Forecast API",
        "data_kind": "Provider-reported current conditions and daily forecast.",
        "temperature_c": round(float(current["temp_c"]), 1),
        "humidity_pct": round(float(current["humidity"]), 0),
        "wind_speed_kph": current.get("wind_kph"),
        "cloud_cover_pct": current.get("cloud"),
        "weather_description": condition.get("text"),
        "weather_icon_url": f"https:{icon}" if isinstance(icon, str) and icon.startswith("//") else icon,
        "observed_at": observed_at,
        "observed_timezone": observed_timezone,
        "retrieved_at": _now_utc(),
        "daily_forecast": _weatherapi_forecasts(forecast_days),
        "reference_precipitation": {
            "current_hour_mm": None,
            "current_precipitation_mm": current.get("precip_mm"),
            "past_7_days_mm": None,
            "today_and_next_6_days_forecast_mm": _sum(
                (day.get("day") or {}).get("totalprecip_mm") for day in forecast_days[:7]
            ),
            "current_value_description": "WeatherAPI.com current precip_mm reading; its accumulation period is not specified and it is not the model rainfall feature.",
            "forecast_value_description": "Sum of daily forecast totalprecip_mm for up to 7 returned forecast days; reference only.",
            "note": "Current precipitation and forecast accumulation are separate reference values. Neither is matched to the dataset's rainfall definition.",
        },
        "rainfall_usable_for_model": False,
        "rainfall_note": RAINFALL_NOTE,
    }


def fetch_met_no(lat: float, lon: float) -> dict:
    """Official MET Norway Locationforecast 2.0 (no key required, descriptive User-Agent)."""
    try:
        r = httpx.get(
            "https://api.met.no/weatherapi/locationforecast/2.0/compact",
            params={"lat": round(lat, 4), "lon": round(lon, 4)},
            headers={"User-Agent": "SmartCropAI/2.0 github.com/mohanvitta7/Smart-Ai-crop"},
            timeout=10.0,
        )
        if r.status_code != 200:
            raise WeatherError(f"MET Norway returned HTTP {r.status_code}.")
        ts = (r.json().get("properties") or {}).get("timeseries") or []
        if not ts:
            raise WeatherError("MET Norway returned no timeseries.")
        first = ts[0]
        inst = ((first.get("data") or {}).get("instant") or {}).get("details") or {}
        if inst.get("air_temperature") is None or inst.get("relative_humidity") is None:
            raise WeatherError("MET Norway response missing temperature/humidity.")
        wind_ms = inst.get("wind_speed")
        return {
            "provider": "met-no",
            "source_label": "MET Norway Locationforecast 2.0 (Open-Meteo 429 Fallback)",
            "data_kind": "Official meteorological model forecast/nowcast.",
            "temperature_c": round(float(inst["air_temperature"]), 1),
            "humidity_pct": round(float(inst["relative_humidity"]), 0),
            "wind_speed_kph": round(float(wind_ms) * 3.6, 1) if isinstance(wind_ms, (int, float)) else None,
            "cloud_cover_pct": inst.get("cloud_area_fraction"),
            "weather_description": "MET Norway model nowcast",
            "weather_icon_url": None,
            "observed_at": first.get("time"),
            "observed_timezone": "UTC",
            "retrieved_at": _now_utc(),
            "daily_forecast": [],
            "reference_precipitation": {
                "current_hour_mm": None,
                "current_precipitation_mm": None,
                "past_7_days_mm": None,
                "today_and_next_6_days_forecast_mm": None,
                "current_value_description": "Precipitation omitted in compact fallback.",
                "forecast_value_description": "Reference only.",
                "note": "Reference only; not matched to dataset rainfall period.",
            },
            "rainfall_usable_for_model": False,
            "rainfall_note": RAINFALL_NOTE,
        }
    except WeatherError:
        raise
    except Exception:
        raise WeatherError("MET Norway weather fallback could not be reached.")


def _fetch_weather(provider: str, lat: float, lon: float) -> dict:
    if provider == "openweather":
        try:
            return fetch_openweather(lat, lon)
        except ProviderNotConfigured:
            raise
        except WeatherError as exc:
            res = fetch_open_meteo(lat, lon)
            res["fallback_used"] = True
            res["fallback_from"] = "openweather"
            res["fallback_reason"] = str(exc)
            return res
    if provider == "weatherapi":
        try:
            return fetch_weatherapi(lat, lon)
        except ProviderNotConfigured:
            raise
        except WeatherError as exc:
            res = fetch_open_meteo(lat, lon)
            res["fallback_used"] = True
            res["fallback_from"] = "weatherapi"
            res["fallback_reason"] = str(exc)
            return res
    try:
        return fetch_open_meteo(lat, lon)
    except WeatherError as exc:
        if "rate limit" in str(exc).lower() or "429" in str(exc):
            res = fetch_met_no(lat, lon)
            res["fallback_used"] = True
            res["fallback_from"] = "open-meteo"
            res["fallback_reason"] = str(exc)
            return res
        raise


def get_weather(
    state: str | None,
    district: str | None,
    village: str | None,
    provider: str,
    latitude: float | None = None,
    longitude: float | None = None,
    force_refresh: bool = False,
    subdistrict: str | None = None,
    location_method: str = "browser_geolocation",
) -> dict:
    loc = resolve_coordinates(
        state, district, village, latitude, longitude, subdistrict, location_method
    )
    cache_key = (provider, round(loc["lat"], 5), round(loc["lon"], 5))
    now = monotonic()
    with _weather_cache_lock:
        cached = _weather_cache.get(cache_key)
        if not force_refresh and cached and now - cached[0] < CACHE_TTL_SECONDS:
            result = deepcopy(cached[1])
        else:
            result = None
    if result is None:
        result = _fetch_weather(provider, loc["lat"], loc["lon"])
        with _weather_cache_lock:
            _weather_cache[cache_key] = (monotonic(), deepcopy(result))
            if len(_weather_cache) > 256:
                _weather_cache.pop(next(iter(_weather_cache)))
    result["location"] = loc
    return result
