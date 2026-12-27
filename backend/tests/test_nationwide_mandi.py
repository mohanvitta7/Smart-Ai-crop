"""Comprehensive tests for Nationwide AGMARKNET Mandi Price Intelligence."""
from datetime import date, timedelta

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import Base, get_db
from app.main import app
from app.services import mandi_service, scheduler_service

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def isolated_mandi_db(tmp_path_factory):
    """Run nationwide mandi tests against an isolated temp SQLite DB so live smartcrop.db is untouched."""
    db_file = tmp_path_factory.mktemp("mandi_test") / "test_mandi.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    mp = pytest.MonkeyPatch()
    mp.setattr("tests.test_nationwide_mandi.SessionLocal", TestSession, raising=False)
    app.dependency_overrides[get_db] = _override_get_db
    yield
    app.dependency_overrides.pop(get_db, None)
    mp.undo()
    eng.dispose()


def test_commodity_normalization_and_variety_preservation():
    n1, _, cat1 = mandi_service.normalize_commodity("Paddy(Dhan)(Common)")
    n2, _, cat2 = mandi_service.normalize_commodity("Arhar (Tur/Red Gram)(Whole)")
    n3, _, cat3 = mandi_service.normalize_commodity("Bengal Gram(Gram)(Whole)")
    assert n1 == "Rice / Paddy" and cat1 == "cereal"
    assert n2 == "Red Gram" and cat2 == "pulse"
    assert n3 == "Bengal Gram" and cat3 == "pulse"


def test_sync_auth_required_without_key_and_admin_protection(monkeypatch):
    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-secret")

    # Ordinary farmer cannot trigger sync; removed CSV import returns 404/405
    assert client.post("/api/market-prices/sync").status_code == 401
    assert client.post("/api/market-prices/import-csv", json={"csv_text": "State,Market,Commodity,Arrival_Date,Modal_Price\n"}).status_code in (404, 405)

    res = client.post("/api/market-prices/sync", headers={"X-Admin-Key": "test-admin-secret"})
    assert res.status_code == 200
    assert res.json()["status"] == "auth_required"


def test_agmarknet_pagination_upsert_and_validation(monkeypatch):
    monkeypatch.setenv("DATA_GOV_IN_API_KEY", "fake-ogd-key")
    calls = []

    def fake_get(url, params=None, timeout=20.0, headers=None, **kwargs):
        offset = params["offset"]
        calls.append(offset)

        class Resp:
            status_code = 200

            def json(self):
                if offset == 0:
                    return {
                        "records": [
                            {"State": "Karnataka", "District": "Kolar", "Market": "Kolar", "Commodity": "Tomato", "Variety": "Hybrid", "Grade": "FAQ", "Arrival_Date": "26/12/2026", "Min_Price": "1800", "Max_Price": "2600", "Modal_Price": "2200"},
                            {"State": "Karnataka", "District": "Kolar", "Market": "Kolar", "Commodity": "Tomato", "Variety": "Desi", "Grade": "FAQ", "Arrival_Date": "26/12/2026", "Min_Price": "1500", "Max_Price": "2100", "Modal_Price": "1850"},
                            # Invalid row (negative price) must be rejected
                            {"State": "Karnataka", "District": "Kolar", "Market": "BadMandi", "Commodity": "Tomato", "Arrival_Date": "26/12/2026", "Modal_Price": "-50"},
                        ]
                    }
                return {"records": []}

        return Resp()

    monkeypatch.setattr(mandi_service.httpx, "get", fake_get)
    with SessionLocal() as db:
        out1 = mandi_service.sync_agmarknet_prices(
            db, state="Karnataka", page_size=2, max_pages=3, arrival_dates=[date(2026, 12, 26)]
        )
        assert out1["status"] == "success"
        assert out1["records_inserted"] == 2
        assert calls == [0, 2]

        # Re-run with identical data -> duplicates skipped
        out2 = mandi_service.sync_agmarknet_prices(
            db, state="Karnataka", page_size=2, max_pages=3, arrival_dates=[date(2026, 12, 26)]
        )
        assert out2["records_inserted"] == 0
        assert out2["duplicates_skipped"] == 2


def test_top5_state_top5_india_history_7_30_90_and_compare(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-secret")
    from datetime import datetime, timezone
    today = date(2026, 12, 27)
    raw_rows = [
        ("Karnataka", "Bengaluru Urban", "Bengaluru", "Binny Mill (F&V)", "Tomato", "Hybrid", "FAQ", (today - timedelta(days=1)).isoformat(), 2000, 3200, 2800),
        ("Karnataka", "Mysuru", "Mysuru", "Mysuru Bandipalya", "Tomato", "Hybrid", "FAQ", today.isoformat(), 1900, 3000, 2600),
        ("Karnataka", "Belagavi", "Belagavi", "Belagavi Market", "Tomato", "Hybrid", "FAQ", today.isoformat(), 1800, 2800, 2450),
        ("Karnataka", "Hassan", "Hassan", "Hassan Mandi", "Tomato", "Hybrid", "FAQ", today.isoformat(), 1700, 2500, 2300),
        ("Karnataka", "Davanagere", "Davanagere", "Davanagere APMC", "Tomato", "Hybrid", "FAQ", today.isoformat(), 1600, 2400, 2150),
        ("Karnataka", "Ballari", "Ballari", "Ballari Market", "Tomato", "Hybrid", "FAQ", today.isoformat(), 1500, 2200, 1950),
        ("Maharashtra", "Nashik", "Lasalgaon", "Lasalgaon APMC", "Tomato", "Hybrid", "FAQ", today.isoformat(), 2400, 3600, 3100),
        ("Andhra Pradesh", "Chittoor", "Madanapalle", "Madanapalle Market", "Tomato", "Hybrid", "FAQ", today.isoformat(), 2300, 3400, 2950),
        ("Karnataka", "Mysuru", "Mysuru", "Mysuru Bandipalya", "Tomato", "Hybrid", "FAQ", (today - timedelta(days=5)).isoformat(), 1500, 2200, 2000),
        ("Karnataka", "Mysuru", "Mysuru", "Mysuru Bandipalya", "Tomato", "Hybrid", "FAQ", (today - timedelta(days=20)).isoformat(), 1200, 1900, 1600),
        ("Karnataka", "Mysuru", "Mysuru", "Mysuru Bandipalya", "Tomato", "Hybrid", "FAQ", (today - timedelta(days=75)).isoformat(), 1000, 1700, 1400),
    ]
    now_utc = datetime.now(timezone.utc)
    with SessionLocal() as db:
        inserted = 0
        for st, dist, city, mkt, comm, var, grd, dt, mn, mx, md in raw_rows:
            res = mandi_service._upsert_price_record(
                db,
                {
                    "State": st, "District": dist, "City": city, "Market": mkt,
                    "Commodity": comm, "Variety": var, "Grade": grd, "Arrival_Date": dt,
                    "Min_Price": mn, "Max_Price": mx, "Modal_Price": md,
                },
                "TEST_AGMARKNET", "HISTORICAL", now_utc,
            )
            if res == "inserted":
                inserted += 1
        db.commit()
        assert inserted == 11

    # Geographical hierarchy
    states = client.get("/api/market-prices/states").json()["states"]
    assert len(states) == 36
    assert len(client.get("/api/market-prices/cities", params={"state": "Karnataka"}).json()["cities"]) >= 5

    # Table A: Top 5 Karnataka Tomato Hybrid
    top_ka = client.get("/api/market-prices/top-state", params={"state": "Karnataka", "commodity": "Tomato", "variety": "Hybrid"}).json()
    assert len(top_ka["markets"]) == 5
    assert top_ka["markets"][0]["market"] == "Binny Mill (F&V)"
    assert top_ka["markets"][0]["modal_price_inr"] == 2800.0

    # Table B: Top 5 All-India Tomato Hybrid
    top_in = client.get("/api/market-prices/top-india", params={"commodity": "Tomato", "variety": "Hybrid"}).json()
    assert len(top_in["markets"]) == 5
    assert top_in["markets"][0]["market"] == "Lasalgaon APMC"
    assert top_in["markets"][1]["market"] == "Madanapalle Market"

    # 7-day, 30-day, 90-day historical graphs (daily points, NO interpolation)
    h7 = client.get("/api/market-prices/history", params={"days": 7, "market": "Mysuru Bandipalya", "commodity": "Tomato"}).json()
    h30 = client.get("/api/market-prices/history", params={"days": 30, "market": "Mysuru Bandipalya", "commodity": "Tomato"}).json()
    h90 = client.get("/api/market-prices/history", params={"days": 90, "market": "Mysuru Bandipalya", "commodity": "Tomato"}).json()
    assert h7["interpolation_applied"] is False
    assert h7["observed_days"] == 2 and h7["missing_days"] == 5
    assert h30["observed_days"] == 3
    assert h90["observed_days"] == 4 and h90["price_change_pct"] > 0

    # Multi-mandi comparison & nearby
    cmp_res = client.get("/api/market-prices/compare", params={"markets": "Lasalgaon APMC,Madanapalle Market", "commodity": "Tomato", "days": 30}).json()
    assert len(cmp_res["snapshots"]) == 2
    assert len(client.get("/api/market-prices/nearby", params={"lat": 13.55, "lon": 78.50, "commodity": "Tomato"}).json()["markets"]) >= 1

    # Sync status & scheduler integration
    assert client.get("/api/market-prices/sync-status").json()["states_covered"] >= 3
    with SessionLocal() as db:
        sched_res = scheduler_service._run_market_sync(db)
        assert "failed" in sched_res
