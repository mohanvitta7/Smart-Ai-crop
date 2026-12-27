import pytest

from app import weather

SECRET = "TESTKEY123"

OM = {"timezone": "Asia/Kolkata",
      "current": {"time": "2026-12-14T10:15", "temperature_2m": 27.4, "relative_humidity_2m": 61, "precipitation": 0.0},
      "daily": {"precipitation_sum": [1, 2, 0, 0, 0, 3, 0, 0, 5, 0, 0, 0, 1, None]}}
OW = {"main": {"temp": 26.2, "humidity": 70}, "dt": 1765700000, "rain": {"1h": 0.4}}
WA = {
    "location": {"tz_id": "Asia/Kolkata"},
    "current": {
        "temp_c": 25.2, "humidity": 68, "precip_mm": 1.4, "wind_kph": 12.6, "cloud": 45,
        "condition": {"text": "Light rain", "icon": "//cdn.weatherapi.com/weather/64x64/day/296.png"},
        "last_updated": "2026-12-23 14:30",
    },
    "forecast": {"forecastday": [{
        "date": f"2026-12-{day:02d}",
        "day": {
            "maxtemp_c": 29.0, "mintemp_c": 20.0, "avghumidity": 71,
            "totalprecip_mm": 2.5, "daily_chance_of_rain": 60,
        },
    } for day in range(24, 31)]},
}


@pytest.fixture(autouse=True)
def clear_weather_cache():
    with weather._weather_cache_lock:
        weather._weather_cache.clear()


def test_open_meteo_parsing(monkeypatch):
    monkeypatch.setattr(weather, "_get_json", lambda *a, **k: OM)
    r = weather.fetch_open_meteo(17.38, 78.48)
    assert r["temperature_c"] == 27.4 and r["humidity_pct"] == 61
    assert r["reference_precipitation"]["past_7_days_mm"] == 6.0
    assert r["reference_precipitation"]["today_and_next_6_days_forecast_mm"] == 6.0
    assert r["rainfall_usable_for_model"] is False
    assert r["retrieved_at"] and r["observed_at"] == "2026-12-14T10:15"


def test_open_meteo_missing_fields(monkeypatch):
    monkeypatch.setattr(weather, "_get_json", lambda *a, **k: {"current": {}})
    with pytest.raises(weather.WeatherError):
        weather.fetch_open_meteo(1, 1)


def test_openweather_needs_key(monkeypatch):
    monkeypatch.delenv("OPENWEATHER_API_KEY", raising=False)
    with pytest.raises(weather.ProviderNotConfigured):
        weather.fetch_openweather(1, 1)


def test_openweather_parsing_and_key_not_leaked(monkeypatch):
    monkeypatch.setenv("OPENWEATHER_API_KEY", SECRET)
    monkeypatch.setattr(weather, "_get_json", lambda *a, **k: OW)
    r = weather.fetch_openweather(1, 1)
    assert r["temperature_c"] == 26.2 and SECRET not in str(r)


def test_weatherapi_needs_server_key(monkeypatch):
    monkeypatch.delenv("WEATHERAPI_KEY", raising=False)
    with pytest.raises(weather.ProviderNotConfigured):
        weather.fetch_weatherapi(17.38, 78.48)


def test_weatherapi_parses_current_and_seven_day_forecast_without_leaking_key(monkeypatch):
    monkeypatch.setenv("WEATHERAPI_KEY", SECRET)
    request = {}

    def get_json(url, params, service):
        request.update(url=url, params=params, service=service)
        return WA

    monkeypatch.setattr(weather, "_get_json", get_json)

    result = weather.fetch_weatherapi(17.38, 78.48)

    assert request["url"] == weather.WEATHERAPI_URL
    assert request["params"]["key"] == SECRET and request["params"]["days"] == 7
    assert request["params"]["q"] == "17.38,78.48"
    assert result["provider"] == "weatherapi"
    assert result["temperature_c"] == 25.2 and result["humidity_pct"] == 68
    assert result["wind_speed_kph"] == 12.6 and result["cloud_cover_pct"] == 45
    assert result["weather_description"] == "Light rain"
    assert result["weather_icon_url"].startswith("https://")
    assert result["observed_at"] == "2026-12-23 14:30"
    assert len(result["daily_forecast"]) == 7
    assert result["daily_forecast"][0] == {
        "date": "2026-12-24", "max_temp_c": 29.0, "min_temp_c": 20.0,
        "humidity_pct": 71, "precipitation_mm": 2.5, "rain_probability_pct": 60,
    }
    assert result["reference_precipitation"]["current_hour_mm"] is None
    assert result["reference_precipitation"]["current_precipitation_mm"] == 1.4
    assert result["reference_precipitation"]["today_and_next_6_days_forecast_mm"] == 17.5
    assert result["rainfall_usable_for_model"] is False
    assert SECRET not in str(result)


def test_weather_cache_expires_by_refresh_request(monkeypatch):
    calls = []

    def fetch(provider, lat, lon):
        calls.append((provider, lat, lon))
        return {"temperature_c": len(calls)}

    monkeypatch.setattr(weather, "_fetch_weather", fetch)
    first = weather.get_weather(None, None, None, "weatherapi", 17.38, 78.48)
    cached = weather.get_weather(None, None, None, "weatherapi", 17.38, 78.48)
    refreshed = weather.get_weather(None, None, None, "weatherapi", 17.38, 78.48, force_refresh=True)

    assert len(calls) == 2
    assert first["temperature_c"] == cached["temperature_c"] == 1
    assert refreshed["temperature_c"] == 2


def test_weatherapi_rate_limit_has_safe_message(monkeypatch):
    import httpx

    class RateLimited:
        status_code = 429

    monkeypatch.setattr(httpx, "get", lambda *a, **k: RateLimited())
    with pytest.raises(weather.WeatherError, match="rate limit"):
        weather._get_json(weather.WEATHERAPI_URL, {"key": SECRET}, "WeatherAPI.com")


def test_weatherapi_invalid_key_error_does_not_expose_key(monkeypatch):
    import httpx

    class Unauthorized:
        status_code = 401

    monkeypatch.setattr(httpx, "get", lambda *a, **k: Unauthorized())
    with pytest.raises(weather.WeatherError) as error:
        weather._get_json(weather.WEATHERAPI_URL, {"key": SECRET}, "WeatherAPI.com")
    assert "valid and active" in str(error.value)
    assert SECRET not in str(error.value)


def test_network_error_message_hides_url(monkeypatch):
    import httpx

    def boom(*a, **k):
        raise httpx.ConnectError(f"failed https://x?appid={SECRET}")

    monkeypatch.setattr(httpx, "get", boom)
    with pytest.raises(weather.WeatherError) as e:
        weather._get_json("https://x", {"appid": SECRET}, "Svc")
    assert SECRET not in str(e.value)


def test_village_not_found_falls_back(monkeypatch):
    monkeypatch.setattr(weather, "geocode_results", lambda *a, **k: [
        {"name": "X", "admin1": "Kerala", "latitude": 1, "longitude": 1},
    ])
    loc = weather.resolve_location("Telangana", "Hyderabad", "Nowhere")
    assert loc["method"] == "district_centre"


def test_location_name_matching_does_not_accept_similar_prefixes():
    assert weather._same_location_name("Bengaluru Urban", "Bengaluru Urban District")
    assert not weather._same_location_name("Bengaluru Urban Extension", "Bengaluru Urban")
    assert weather._same_location_name("National Capital Territory of Delhi", "Delhi")
    assert weather._same_location_name("Srīnagar District", "Srinagar")
    assert weather._same_location_name("Kamrup Metropolitan", "Kamrup Metro")


def test_selected_geocoder_coordinates_are_not_reported_as_browser_location():
    location = weather.resolve_coordinates(
        "Maharashtra", "Mumbai City", "Mumbai", 19.07, 72.88,
        location_method="geocoded_place",
    )
    assert location["method"] == "geocoded_place"
    assert "Mumbai" in location["label"]
    assert "Open-Meteo geocoding" in location["note"]


def test_district_geocoder_retries_qualifier_base_but_requires_exact_admin_match(monkeypatch):
    calls = []

    def geocode(query, count):
        calls.append(query)
        if query == "Bengaluru":
            return [{
                "name": "Bengaluru", "admin1": "Karnataka",
                "admin2": "Bengaluru Urban", "latitude": 12.97, "longitude": 77.59,
            }]
        return []

    monkeypatch.setattr(weather, "geocode_results", geocode)
    match = weather._geocode_district("Karnataka", "Bengaluru Urban")
    assert calls == ["Bengaluru Urban", "Bengaluru"]
    assert match["admin2"] == "Bengaluru Urban"


def test_district_geocoder_uses_verified_search_alias(monkeypatch):
    def geocode(query, count):
        if query == "Guwahati":
            return [{
                "name": "Guwahati", "admin1": "Assam",
                "admin2": "Kamrup Metropolitan", "latitude": 26.14, "longitude": 91.74,
            }]
        return []

    monkeypatch.setattr(weather, "geocode_results", geocode)
    match = weather._geocode_district("Assam", "Kamrup Metro")
    assert match["admin2"] == "Kamrup Metropolitan"


def test_weatherapi_401_falls_back_to_open_meteo(monkeypatch):
    monkeypatch.setenv("WEATHERAPI_KEY", SECRET)
    monkeypatch.setattr(
        weather,
        "fetch_weatherapi",
        lambda _lat, _lon: (_ for _ in ()).throw(weather.WeatherError("WeatherAPI.com rejected the request (HTTP 401).")),
    )
    monkeypatch.setattr(
        weather,
        "fetch_open_meteo",
        lambda _lat, _lon: {"provider": "open-meteo", "temperature_c": 26.4, "humidity_pct": 68},
    )
    out = weather.get_weather(None, None, None, "weatherapi", 16.31, 80.44, force_refresh=True)
    assert out["provider"] == "open-meteo"
    assert out["fallback_used"] is True
    assert out["fallback_from"] == "weatherapi"
    assert out["temperature_c"] == 26.4


def test_open_meteo_429_falls_back_to_met_no(monkeypatch):
    monkeypatch.setattr(
        weather,
        "fetch_open_meteo",
        lambda _lat, _lon: (_ for _ in ()).throw(weather.WeatherError("Open-Meteo rate limit reached.")),
    )
    monkeypatch.setattr(
        weather,
        "fetch_met_no",
        lambda _lat, _lon: {"provider": "met-no", "temperature_c": 24.1, "humidity_pct": 71},
    )
    out = weather.get_weather(None, None, None, "open-meteo", 16.31, 80.44, force_refresh=True)
    assert out["provider"] == "met-no"
    assert out["fallback_used"] is True
    assert out["fallback_from"] == "open-meteo"
    assert out["temperature_c"] == 24.1
