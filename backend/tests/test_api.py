import pytest
from fastapi.testclient import TestClient

from app import config, location_search, main as main_module, weather
from app.main import app
from app.schemas import RecommendRequest

client = TestClient(app)
pytestmark = pytest.mark.skipif(not config.MODEL_PATH.exists(), reason="run python train_model.py first")

GOOD = {"N": 90, "P": 42, "K": 43, "ph": 6.5, "temperature": 28, "humidity": 72, "rainfall": 110,
        "state": "Andhra Pradesh", "district": "Guntur"}


def test_health_hides_key(monkeypatch):
    monkeypatch.setenv("OPENWEATHER_API_KEY", "TESTKEY123")
    monkeypatch.setenv("WEATHERAPI_KEY", "WEATHERTESTKEY456")
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["model_loaded"] and r.json()["crop_classes"] == 22
    assert r.json()["openweather_configured"] is True and "TESTKEY123" not in r.text
    assert r.json()["weatherapi_configured"] is True and "WEATHERTESTKEY456" not in r.text


def test_health_includes_model_evaluation_metadata():
    model_info = client.get("/api/health").json()["model_info"]
    assert model_info["scikit_learn_version"] == "1.10.0"
    assert model_info["test_precision_macro"] is not None
    assert model_info["test_recall_macro"] is not None
    assert model_info["test_f1_macro"] is not None


def test_crops_returns_loaded_model_classes():
    response = client.get("/api/crops")
    assert response.status_code == 200
    assert len(response.json()["crops"]) == 22


def test_districts_counts():
    s = client.get("/api/districts").json()["states"]
    assert len(s) == 36
    assert len(s["Andhra Pradesh"]) == 28 and len(s["Telangana"]) == 33


def test_location_directory_lists_all_states_ut_and_districts():
    response = client.get("/api/locations/states")
    assert response.status_code == 200
    states = response.json()["states"]
    assert len(states) == 36
    assert sum(state["type"] == "state" for state in states) == 28
    assert sum(state["type"] == "union_territory" for state in states) == 8
    districts = client.get("/api/districts", params={"state": "Karnataka"})
    assert districts.status_code == 200
    assert districts.json()["state"] == "Karnataka"
    assert all(item["code"] and item["name"] for item in districts.json()["districts"])


def test_location_subdistrict_endpoint_uses_official_directory(monkeypatch):
    district = client.get("/api/districts", params={"state": "Karnataka"}).json()["districts"][0]
    monkeypatch.setattr(main_module, "list_subdistricts", lambda code: [{"code": 1, "name": "Example"}])
    response = client.get("/api/locations/subdistricts", params={"district_code": district["code"]})
    assert response.status_code == 200
    assert response.json()["district_code"] == district["code"]
    assert response.json()["subdistricts"] == [{"code": 1, "name": "Example"}]


def test_location_search_validates_and_filters_directory_context(monkeypatch):
    seen = {}

    def search(query, state, district, subdistrict):
        seen.update(query=query, state=state, district=district, subdistrict=subdistrict)
        return [{"name": "Bengaluru", "latitude": 12.97, "longitude": 77.59}]

    monkeypatch.setattr(main_module, "search_locations", search)
    response = client.get("/api/locations/search", params={
        "query": "Bengaluru", "state": "Karnataka", "district": "Bengaluru Urban", "subdistrict": "Bengaluru North",
    })
    assert response.status_code == 200
    assert seen == {
        "query": "Bengaluru", "state": "Karnataka", "district": "Bengaluru Urban",
        "subdistrict": "Bengaluru North",
    }
    assert client.get("/api/locations/search", params={
        "query": "Bengaluru", "state": "Karnataka", "district": "Not a district",
    }).status_code == 422


def test_location_search_does_not_match_district_prefixes(monkeypatch):
    monkeypatch.setattr(location_search, "geocode_results", lambda *a, **k: [
        {"name": "Bengaluru", "latitude": 12.97, "longitude": 77.59,
         "admin1": "Karnataka", "admin2": "Bengaluru Urban", "admin3": "Bengaluru North"},
        {"name": "Other place", "latitude": 13.0, "longitude": 77.6,
         "admin1": "Karnataka", "admin2": "Bengaluru Urban Extension"},
    ])
    results = location_search.search_locations(
        "Bengaluru", "Karnataka", "Bengaluru Urban", "Bengaluru North",
    )
    assert [item["name"] for item in results] == ["Bengaluru"]


def test_location_search_supports_missing_admin_district_and_state_alias(monkeypatch):
    monkeypatch.setattr(location_search, "geocode_results", lambda *a, **k: [
        {"name": "Mumbai", "latitude": 19.07, "longitude": 72.88, "admin1": "Maharashtra"},
    ])
    results = location_search.search_locations("Mumbai", "Maharashtra", "Mumbai City")
    assert len(results) == 1
    assert results[0]["district_match"] is False

    monkeypatch.setattr(location_search, "geocode_results", lambda *a, **k: [
        {"name": "Delhi", "latitude": 28.65, "longitude": 77.23, "admin1": "National Capital Territory of Delhi"},
    ])
    results = location_search.search_locations("Delhi", "Delhi")
    assert len(results) == 1


def test_location_search_normalizes_official_district_alias(monkeypatch):
    monkeypatch.setattr(location_search, "geocode_results", lambda *a, **k: [
        {"name": "Guwahati", "latitude": 26.14, "longitude": 91.74,
         "admin1": "Assam", "admin2": "Kamrup Metropolitan"},
    ])
    results = location_search.search_locations("Guwahati", "Assam", "Kamrup Metro")
    assert len(results) == 1
    assert results[0]["district_match"] is True


def test_location_search_keeps_verified_district_result_when_subdistrict_is_unavailable(monkeypatch):
    monkeypatch.setattr(location_search, "geocode_results", lambda *a, **k: [
        {"name": "Bengaluru", "latitude": 12.97, "longitude": 77.59,
         "admin1": "Karnataka", "admin2": "Bengaluru Urban"},
    ])
    results = location_search.search_locations(
        "Bengaluru", "Karnataka", "Bengaluru Urban", "Bengaluru North",
    )
    assert len(results) == 1
    assert results[0]["district_match"] is True
    assert results[0]["subdistrict_match"] is False


def test_recommend_ok():
    r = client.post("/api/recommend", json=GOOD)
    assert r.status_code == 200
    d = r.json()
    assert len(d["recommendations"]) == 3
    assert "not guaranteed" in d["model"]["score_note"]
    assert len(d["soil_analysis"]["parameters"]) == 4 and "disclaimer" in d["fertilizer"]


@pytest.mark.parametrize("field,value", [("ph", 15), ("humidity", 120), ("N", -1), ("rainfall", -5)])
def test_recommend_validation(field, value):
    r = client.post("/api/recommend", json={**GOOD, field: value})
    assert r.status_code == 422


def test_recommend_request_schema_rejects_non_finite_values():
    with pytest.raises(ValueError):
        RecommendRequest.model_validate({**GOOD, "humidity": float("inf")})


def test_recommend_missing_field():
    bad = {k: v for k, v in GOOD.items() if k != "K"}
    assert client.post("/api/recommend", json=bad).status_code == 422


def test_wrong_district_for_state():
    assert client.post("/api/recommend", json={**GOOD, "district": "Hyderabad"}).status_code == 422


def test_analyze_soil():
    r = client.post("/api/analyze-soil", json={"N": 5, "P": 5, "K": 5, "ph": 5.0})
    assert r.status_code == 200 and len(r.json()["fertilizer"]["suggestions"]) == 3


def test_weather_unknown_district():
    assert client.get("/api/weather", params={"state": "Telangana", "district": "Nowhere"}).status_code == 404


def test_weather_rejects_unsupported_provider_and_oversized_village():
    base = {"state": "Telangana", "district": "Hyderabad"}
    assert client.get("/api/weather", params={**base, "provider": "unknown"}).status_code == 422
    assert client.get("/api/weather", params={**base, "village": "x" * 81}).status_code == 422


def test_weather_accepts_browser_coordinates_without_district(monkeypatch):
    seen = {}

    def get_weather(state, district, village, provider, latitude, longitude, force_refresh, subdistrict=None, location_method=None):
        seen.update(latitude=latitude, longitude=longitude, provider=provider, force_refresh=force_refresh, subdistrict=subdistrict, location_method=location_method)
        return {"location": {"method": "browser_geolocation"}}

    monkeypatch.setattr(main_module, "get_weather", get_weather)
    response = client.get("/api/weather", params={
        "provider": "weatherapi", "latitude": 17.38, "longitude": 78.48, "refresh": "true",
        "subdistrict": "Bengaluru North",
        "location_method": "browser_geolocation",
        "state": "Not a state", "district": "Not a district",
    })

    assert response.status_code == 200
    assert response.json()["location"]["method"] == "browser_geolocation"
    assert seen == {
        "latitude": 17.38, "longitude": 78.48, "provider": "weatherapi",
        "force_refresh": True, "subdistrict": "Bengaluru North",
        "location_method": "browser_geolocation",
    }


def test_weather_rejects_partial_or_out_of_range_coordinates():
    base = {"provider": "weatherapi"}
    assert client.get("/api/weather", params={**base, "latitude": 17.38}).status_code == 422
    assert client.get("/api/weather", params={**base, "latitude": 95, "longitude": 78}).status_code == 422


def test_cors_preflight_allows_frontend_requests_only_for_supported_methods():
    response = client.options(
        "/api/recommend",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "POST" in response.headers["access-control-allow-methods"]


def test_weather_openweather_without_key(monkeypatch):
    monkeypatch.delenv("OPENWEATHER_API_KEY", raising=False)
    r = client.get("/api/weather", params={"state": "Telangana", "district": "Hyderabad", "provider": "openweather"})
    assert r.status_code == 400


def test_weather_weatherapi_without_key_returns_setup_guidance(monkeypatch):
    monkeypatch.delenv("WEATHERAPI_KEY", raising=False)
    r = client.get("/api/weather", params={
        "state": "Telangana", "district": "Hyderabad", "provider": "weatherapi",
    })
    assert r.status_code == 400
    assert "WEATHERAPI_KEY" in r.json()["detail"]


def test_weather_service_down_gives_clear_error(monkeypatch):
    def down(*a, **k):
        raise weather.WeatherError("Open-Meteo could not be reached. Check your internet connection, or switch to manual weather entry.")
    monkeypatch.setattr(weather, "_get_json", down)
    r = client.get("/api/weather", params={"state": "Telangana", "district": "Hyderabad"})
    assert r.status_code == 502 and "manual" in r.json()["detail"]


def test_weather_success_mocked(monkeypatch):
    monkeypatch.setattr(weather, "_get_json", lambda *a, **k: {"timezone": "Asia/Kolkata",
        "current": {"time": "2026-12-14T10:00", "temperature_2m": 25.0, "relative_humidity_2m": 55, "precipitation": 0},
        "daily": {"precipitation_sum": [0] * 14}})
    r = client.get("/api/weather", params={"state": "Telangana", "district": "Hyderabad"})
    assert r.status_code == 200 and r.json()["rainfall_usable_for_model"] is False
