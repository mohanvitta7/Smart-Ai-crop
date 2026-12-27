"""Tests for Weather Alerts, Fertilizer Cost Estimates, Notifications, MSP Comparison & Admin Metrics."""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal, init_db
from app.main import app
from app.services import advisory_service, mandi_service, weather_service

init_db()
client = TestClient(app)


def test_notifications_and_weather_alerts():
    notifs = client.get("/api/v2/notifications", params={"state": "Andhra Pradesh"})
    assert notifs.status_code == 200
    assert "notifications" in notifs.json()

    alerts = weather_service.compute_weather_alerts({
        "available": True,
        "current": {"temperature_c": 41.5},
        "daily_forecast": [{"rain_mm": 42.0, "temp_max_c": 41.5}],
    })
    types = {a["type"] for a in alerts["alerts"]}
    assert "heavy_rainfall" in types and "heatwave" in types


def test_fertilizer_cost_and_msp_reference():
    assert "Rice / Paddy" in mandi_service.MSP_INR_PER_QTL
    assert "Wheat" in mandi_service.MSP_INR_PER_QTL

    with SessionLocal() as db:
        plan = advisory_service.build_fertilizer_plan(db, "rice", area_acres=2.0)
        assert "estimated_bags_and_cost" in plan
        assert plan["estimated_bags_and_cost"]["estimated_total_inr"] >= 0


def test_removed_routes_return_404():
    assert client.post("/api/v2/disease/identify", json={}).status_code in (404, 405)
    assert client.post("/api/v2/assistant/chat", json={}).status_code in (404, 405)
    assert client.post("/api/v2/auth/register", json={}).status_code in (404, 405)
    assert client.post("/api/v2/auth/login", json={}).status_code in (404, 405)
