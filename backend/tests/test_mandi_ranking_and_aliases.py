"""Tests for Mandi commodity alias mapping, district ranking validation, and date/summary filters."""
from fastapi.testclient import TestClient

from app.db.seed import seed_all
from app.db.session import init_db
from app.main import app

init_db()
seed_all()
client = TestClient(app)


def test_mandi_seven_commodities_and_state_isolation():
    for comm in ("Chilli", "Tomato", "Onion", "Paddy", "Groundnut", "Cotton", "Bengal Gram"):
        for state in (None, "Andhra Pradesh", "Telangana"):
            params = {"commodity": comm, "page_size": 5}
            if state:
                params["state"] = state
            r = client.get("/api/market-prices", params=params)
            assert r.status_code == 200
            body = r.json()
            assert "summary" in body
            for item in body["items"]:
                if comm == "Bengal Gram":
                    low = item["commodity"].lower()
                    assert "green gram" not in low and "black gram" not in low and "red gram" not in low
                if comm == "Chilli":
                    assert "chill" in item["commodity"].lower()


def test_top5_distinct_districts_sorted_by_modal_price():
    for comm in ("Chilli", "Tomato", "Onion", "Paddy", "Groundnut", "Cotton", "Bengal Gram"):
        ti = client.get("/api/market-prices/top-india", params={"commodity": comm, "limit": 5})
        assert ti.status_code == 200
        mkts = ti.json()["markets"]
        assert len(mkts) <= 5
        # Distinct (state, district) pairs
        dist_keys = [(m["state"], (m["district"] or m["market"]).lower()) for m in mkts]
        assert len(dist_keys) == len(set(dist_keys))
        # Sorted by modal_price_inr descending and valid min <= modal <= max
        modals = [m["modal_price_inr"] for m in mkts]
        assert modals == sorted(modals, reverse=True)
        for m in mkts:
            assert m["modal_price_inr"] > 0
            if m["min_price_inr"] is not None:
                assert m["min_price_inr"] <= m["modal_price_inr"]
            if m["max_price_inr"] is not None:
                assert m["modal_price_inr"] <= m["max_price_inr"]


def test_date_range_filters_and_state_ranking():
    for dr in ("latest", "7d", "30d", "90d"):
        r = client.get("/api/market-prices", params={"commodity": "Tomato", "date_range": dr, "page_size": 5})
        assert r.status_code == 200
    ts = client.get("/api/market-prices/top-state", params={"state": "Andhra Pradesh", "commodity": "Tomato", "limit": 5})
    assert ts.status_code == 200
    for m in ts.json()["markets"]:
        assert m["state"] == "Andhra Pradesh"


def test_district_history_five_combinations_and_windows():
    combos = [
        ("Andhra Pradesh", "Kurnool", "Chilli"),
        ("Andhra Pradesh", "Kurnool", "Tomato"),
        ("Andhra Pradesh", "East Godavari", "Paddy"),
        ("Telangana", "Khammam", "Chilli"),
        ("Telangana", "Nalgonda", "Paddy"),
    ]
    for state, district, commodity in combos:
        for d in (7, 30, 90):
            r = client.get(
                "/api/market-prices/history",
                params={"state": state, "district": district, "commodity": commodity, "days": d},
            )
            assert r.status_code == 200
            body = r.json()
            assert body["days"] == d
            assert body["interpolation_applied"] is False
            assert body["scope"]["state"] == state
            assert body["scope"]["district"] == district
            assert "summary" in body
            assert "aggregation_method" in body
            if body["markets_included"]:
                # Test filtering to a single mandi within the district
                m0 = body["markets_included"][0]
                rm = client.get(
                    "/api/market-prices/history",
                    params={"state": state, "district": district, "commodity": commodity, "market": m0, "days": d},
                )
                assert rm.status_code == 200
                assert m0 in rm.json()["aggregation_method"]
