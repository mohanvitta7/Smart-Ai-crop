"""Tests for SmartCrop AI v2 platform: DB, geography, soil, hybrid ML, 4-month planner, advisories, market."""
from datetime import date

from fastapi.testclient import TestClient
import pytest

from app.db.seed import seed_all
from app.main import app
from app.services.soil_service import classify_usda_texture

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def ensure_seeded():
    seed_all()


def test_v2_health_and_sources():
    h = client.get("/api/v2/health")
    assert h.status_code == 200
    body = h.json()
    assert body["database"]["connected"] is True
    assert body["ml"]["random_forest_loaded"] is True
    assert body["ml"]["xgboost_artifact_present"] is True

    s = client.get("/api/v2/sources")
    assert s.status_code == 200
    ids = {item["id"] for item in s.json()["sources"]}
    assert {"open-meteo-forecast", "nasa-power", "isric-soilgrids", "imd", "apsdma", "ap-des-soil", "tgdps", "soil-health-card", "nrsc-bhuvan", "krishi-dss", "agmarknet-data-gov-in"}.issubset(ids)


def test_ap_and_ts_all_districts_have_verified_coordinates():
    ps = client.get("/api/v2/geography/priority-states").json()["states"]
    counts = {s["name"]: s["district_count"] for s in ps}
    assert counts["Andhra Pradesh"] == 28
    assert counts["Telangana"] == 33

    for state in ("Andhra Pradesh", "Telangana"):
        dists = client.get("/api/v2/geography/districts", params={"state": state}).json()["districts"]
        missing = [d["name"] for d in dists if d["lat"] is None or d["lon"] is None]
        assert missing == [], f"Missing coordinates in {state}: {missing}"


def test_nearest_station_and_village_csv_import_dedup(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-secret")
    headers = {"X-Admin-Key": "test-admin-secret"}
    st = client.get("/api/v2/geography/nearest-station", params={"lat": 16.31, "lon": 80.44})
    assert st.status_code == 200
    assert st.json()["district"] == "Guntur"
    assert st.json()["distance_km"] < 2.0

    csv_payload = (
        "state,district,mandal,village,lgd_code,latitude,longitude\n"
        "Andhra Pradesh,Guntur,Chebrolu,TestChebroluVillage,999001,16.19,80.52\n"
        "Andhra Pradesh,Guntur,Chebrolu,TestChebroluVillage,999001,16.19,80.52\n"
    )
    assert client.post("/api/v2/geography/import-villages", json={"csv_text": csv_payload}).status_code == 401
    r1 = client.post("/api/v2/geography/import-villages", json={"csv_text": csv_payload}, headers=headers)
    assert r1.status_code == 200
    r2 = client.post("/api/v2/geography/import-villages", json={"csv_text": csv_payload}, headers=headers)
    assert r2.status_code == 200 and r2.json()["inserted"] == 0

    search = client.get("/api/v2/geography/search", params={"q": "TestChebroluVillage", "state": "Andhra Pradesh"})
    assert search.status_code == 200
    assert len(search.json()["villages"]) == 1


def test_usda_texture_and_icar_soil_assessment_never_fabricates():
    assert classify_usda_texture(30, 35, 35) == "Clay Loam"
    assert classify_usda_texture(10, 80, 10) == "Loamy Sand"
    assert classify_usda_texture(None, 30, 30) is None

    res = client.post("/api/v2/soil/assess", json={"n_kg_ha": 200, "ph": 5.5, "soil_type": "Red Loam"})
    assert res.status_code == 200
    d = res.json()
    p_map = {p["key"]: p for p in d["parameters"]}
    assert p_map["N"]["status"] == "low"
    assert p_map["P"]["status"] == "unavailable"
    assert p_map["P"]["value"] is None
    assert p_map["ph"]["status"] == "acidic"
    assert d["data_completeness_warning"] is not None


def test_hybrid_recommendation_enforces_strict_4_month_window():
    r = client.post("/api/v2/recommend/hybrid", json={
        "state": "Andhra Pradesh",
        "district": "Guntur",
        "season": "Kharif",
        "soil_type": "Clay Loam",
        "ph": 6.6,
        "nitrogen_dataset_scale": 90,
        "phosphorus_dataset_scale": 42,
        "potassium_dataset_scale": 43,
        "temperature_c": 29,
        "humidity_pct": 78,
        "seasonal_rainfall_mm": 620,
        "soil_moisture_pct": 30,
        "strict_4_month": True,
        "ml_model": "random_forest",
    })
    assert r.status_code == 200
    body = r.json()
    assert len(body["recommendations"]) == 3
    for rec in body["recommendations"]:
        assert rec["fits_4_month_window"] is True
        assert rec["duration_max_days"] <= 120
    excluded_slugs = {e["slug"] for e in body["excluded_crops"]}
    assert {"cotton", "pigeonpeas", "banana", "apple", "mango", "coconut", "chilli"}.issubset(excluded_slugs)


def test_hybrid_recommendation_works_with_xgboost_and_missing_inputs():
    r = client.post("/api/v2/recommend/hybrid", json={
        "state": "Telangana",
        "district": "Warangal",
        "season": "Rabi",
        "soil_type": "Black Cotton",
        "ph": 7.1,
        "strict_4_month": True,
        "ml_model": "xgboost",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["confidence"] in ("LOW", "MODERATE")
    assert len(body["missing_inputs"]) >= 2
    assert len(body["recommendations"]) == 3


def test_planner_rejects_long_duration_crop_and_tracks_4_month_tasks():
    bad = client.post("/api/v2/planner/preview", json={"crop_slug": "cotton", "sowing_date": "2026-07-01"})
    assert bad.status_code == 422

    prev = client.post("/api/v2/planner/preview", json={"crop_slug": "mungbean", "sowing_date": "2026-07-01", "area_acres": 2.0})
    assert prev.status_code == 200
    assert [m["month_number"] for m in prev.json()["months"]] == [1, 2, 3, 4]

    created = client.post("/api/v2/planner/plans", json={
        "crop_slug": "rice",
        "sowing_date": date.today().isoformat(),
        "state": "Telangana",
        "district": "Karimnagar",
        "season": "Kharif",
        "area_acres": 2.5,
    })
    assert created.status_code == 200
    plan = created.json()
    assert plan["completed_tasks"] == 0 and plan["total_tasks"] > 0

    first_task_id = plan["tasks"][0]["id"]
    upd = client.patch(f"/api/v2/planner/tasks/{first_task_id}", json={"completed": True, "farmer_note": "Nursery ready"})
    assert upd.status_code == 200
    assert upd.json()["completed_tasks"] == 1
    assert upd.json()["progress_pct"] > 0


def test_fertilizer_irrigation_disease_yield_and_market(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-secret")
    headers = {"X-Admin-Key": "test-admin-secret"}
    f = client.post("/api/v2/advisory/fertilizer", json={"crop_slug": "rice", "area_acres": 2.0, "n_kg_ha": 210, "ph": 6.5})
    assert f.status_code == 200 and len(f.json()["stages"]) >= 2

    irr = client.post("/api/v2/advisory/irrigation", json={
        "crop_slug": "groundnut", "month_number": 3, "soil_moisture_pct": 14, "et0_mm_day": 5.2, "next_7d_rain_mm": 0,
    })
    assert irr.status_code == 200 and irr.json()["action"] == "IRRIGATE_SOON"

    dis = client.post("/api/v2/advisory/disease-risk", json={
        "crop_slug": "rice", "growth_month": 3, "temp_c": 26, "humidity_pct": 88, "rainfall_mm": 22,
    })
    assert dis.status_code == 200 and dis.json()["risks"][0]["risk_level"] == "HIGH"
    assert "NOT a confirmed disease diagnosis" in dis.json()["disclaimer"]

    yld = client.post("/api/v2/advisory/yield", json={
        "crop_slug": "soybean", "state": "Telangana", "district": "Adilabad", "season": "Kharif", "area_acres": 3.0,
    })
    assert yld.status_code == 200 and yld.json()["available"] is True
    assert yld.json()["estimated_total_production_qtl"]["expected"] > 15

    # Market CSV import & profitability
    m_csv = (
        "State,District,Market,Commodity,Variety,Min Price,Max Price,Modal Price,Price Date\n"
        "Andhra Pradesh,Guntur,Tenali,Paddy(Dhan)(Common),MTU-1010,2180,2350,2260,2026-12-20\n"
    )
    imp = client.post("/api/v2/market/import-csv", json={"csv_text": m_csv}, headers=headers)
    assert imp.status_code == 200
    mp = client.get("/api/v2/market/prices", params={"state": "Andhra Pradesh", "commodity": "Paddy"})
    assert mp.status_code == 200 and len(mp.json()["prices"]) >= 1

    prof = client.post("/api/v2/market/profitability", json={
        "expected_yield_qtl_per_acre": 24, "selling_price_inr_per_qtl": 2260, "cultivation_cost_inr_per_acre": 24000, "area_acres": 2,
    })
    assert prof.status_code == 200
    assert prof.json()["estimated_total_revenue_inr"] == 108480.0
    assert prof.json()["estimated_total_profit_inr"] == 60480.0


def test_ml_comparison_and_dashboard_summary_offline():
    comp = client.get("/api/v2/ml/comparison")
    assert comp.status_code == 200
    assert "random_forest" in comp.json()["models"] and "xgboost" in comp.json()["models"]

    dash = client.post("/api/v2/dashboard/summary", json={
        "state": "Andhra Pradesh", "district": "Guntur", "season": "Kharif", "include_live_external": False,
    })
    assert dash.status_code == 200
    d = dash.json()
    assert d["location"]["nearest_station"]["district"] == "Guntur"
    assert len(d["recommendations"]["recommendations"]) == 3
    assert len(d["planner_preview"]["months"]) == 4
