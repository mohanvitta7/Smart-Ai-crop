"""Tests for Soil Type, Available Water Sources, and Growing Season in /api/recommend."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import RecommendationLog
from app.db.seed import seed_all
from app.db.session import SessionLocal, init_db
from app.main import app

init_db()
seed_all()
client = TestClient(app)


def test_recommend_persists_field_conditions_and_scores():
    payload = {
        "N": 85,
        "P": 45,
        "K": 40,
        "ph": 6.5,
        "temperature": 27.0,
        "humidity": 80.0,
        "rainfall": 200.0,
        "state": "Andhra Pradesh",
        "district": "Guntur",
        "soil_type": "Black Soil",
        "water_sources": ["Borewell", "Canal Irrigation", "Borewell"],
        "growing_season": "Kharif (June – October)",
    }
    res = client.post("/api/recommend", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert body["farm_conditions"]["soil_type"] == "Black Soil"
    assert body["farm_conditions"]["water_sources"] == ["Borewell", "Canal Irrigation"]
    assert body["farm_conditions"]["growing_season"] == "Kharif (June – October)"
    assert len(body["recommendations"]) == 3
    for rec in body["recommendations"]:
        assert "ml_confidence_pct" in rec
        assert "suitability_score_pct" in rec
        assert rec["soil_compatibility"]["status"] in ("High", "Moderate", "Low", "Neutral")
        assert rec["water_compatibility"]["status"] in ("High", "Moderate", "Low", "Neutral")
        assert rec["season_compatibility"]["status"] in ("High", "Moderate", "Low", "Neutral")
        assert rec["recommendation_reason"]

    with SessionLocal() as db:
        row = db.scalars(
            select(RecommendationLog).order_by(RecommendationLog.id.desc()).limit(1)
        ).first()
        assert row is not None
        assert row.soil_type == "Black Soil"
        assert row.water_sources_json == ["Borewell", "Canal Irrigation"]
        assert row.growing_season == "Kharif (June – October)"
        assert row.top_crop == body["recommendations"][0]["crop"]


def test_recommend_all_seasons_and_other_soil_type():
    for season in ("Kharif (June – October)", "Rabi (November – February)", "Summer (March – May)"):
        res = client.post(
            "/api/recommend",
            json={
                "N": 40,
                "P": 50,
                "K": 30,
                "ph": 6.8,
                "temperature": 26.0,
                "humidity": 65.0,
                "rainfall": 90.0,
                "state": "Telangana",
                "district": "Warangal",
                "soil_type": "Other / Don't Know",
                "water_sources": ["Rainwater Only"],
                "growing_season": season,
            },
        )
        assert res.status_code == 200
        recs = res.json()["recommendations"]
        assert len(recs) == 3
        assert recs[0]["soil_compatibility"]["status"] == "Neutral"


def test_recommend_rejects_invalid_field_conditions():
    base = {
        "N": 50,
        "P": 40,
        "K": 40,
        "ph": 6.5,
        "temperature": 25.0,
        "humidity": 60.0,
        "rainfall": 100.0,
    }
    r1 = client.post("/api/recommend", json={**base, "soil_type": "Volcanic Ash"})
    assert r1.status_code == 422
    r2 = client.post("/api/recommend", json={**base, "water_sources": ["Desalination Plant"]})
    assert r2.status_code == 422
    r3 = client.post("/api/recommend", json={**base, "growing_season": "Monsoon 2027"})
    assert r3.status_code == 422


def test_kurnool_commercial_intelligence_and_water_scarcity():
    base = {
        "N": 75,
        "P": 45,
        "K": 40,
        "ph": 6.8,
        "temperature": 28.0,
        "humidity": 68.0,
        "rainfall": 120.0,
        "state": "Andhra Pradesh",
        "district": "Kurnool",
        "soil_type": "Black Soil",
        "water_sources": ["Borewell"],
        "growing_season": "Kharif (June – October)",
    }
    res_assured = client.post("/api/recommend", json={**base, "water_availability": "Year-round assured"})
    assert res_assured.status_code == 200
    body_a = res_assured.json()
    assert "categories" in body_a
    assert len(body_a["categories"]["locally_established"]) >= 1
    assert "not_recommended_popular" in body_a
    assert "climate_context" in body_a

    # Borewell with seasonal water shortage must NOT assume unlimited water
    res_scarce = client.post(
        "/api/recommend",
        json={
            **base,
            "water_availability": "Scarce / Uncertain",
            "irrigation_frequency": "Life-saving / Limited",
            "seasonal_water_shortage": True,
        },
    )
    assert res_scarce.status_code == 200
    body_s = res_scarce.json()
    not_rec_names = {x["crop"] for x in body_s["not_recommended_popular"]}
    assert any("Rice" in name for name in not_rec_names)
    assert any("Muskmelon" in name for name in not_rec_names)

    # Dashboard summary for Kurnool returns district_agriculture and DB-only climate_profile
    dash = client.post(
        "/api/v2/dashboard/summary",
        json={"state": "Andhra Pradesh", "district": "Kurnool", "season": "Kharif", "include_live_external": False},
    )
    assert dash.status_code == 200
    djson = dash.json()
    assert len(djson["district_agriculture"]["major_crops"]) >= 5
    kurnool_crops = {c["crop_slug"] for c in djson["district_agriculture"]["major_crops"]}
    assert {"onion", "chickpea", "groundnut", "cotton"}.issubset(kurnool_crops)


def test_east_godavari_never_leaks_kurnool_evidence():
    res = client.post(
        "/api/recommend",
        json={
            "N": 80,
            "P": 40,
            "K": 40,
            "ph": 6.5,
            "temperature": 26.0,
            "humidity": 78.0,
            "rainfall": 110.0,
            "state": "Andhra Pradesh",
            "district": "East Godavari",
            "soil_type": "Alluvial Soil",
            "water_sources": ["River / Lift Irrigation"],
            "growing_season": "Rabi (November – February)",
        },
    )
    assert res.status_code == 200
    body = res.json()
    for group in body["categories"].values():
        for item in group:
            assert "Kurnool" not in item.get("cultivation_evidence", "")
            assert all("Kurnool" not in src for src in item.get("data_sources", []))
