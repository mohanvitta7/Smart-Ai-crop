"""FastAPI Router for Nationwide Agricultural Mandi Price Intelligence (/api/market-prices/*)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.routers.platform import require_admin
from app.services import mandi_service

router = APIRouter(prefix="/api/market-prices", tags=["Nationwide Mandi Prices"])


class MandiCsvIn(BaseModel):
    csv_text: str = Field(..., min_length=10)
    source_label: Optional[str] = None


@router.get("")
def get_market_prices(
    state: Optional[str] = None,
    district: Optional[str] = None,
    city: Optional[str] = None,
    village: Optional[str] = None,
    market: Optional[str] = None,
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    grade: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: Literal["modal_desc", "modal_asc", "market_asc", "date_desc"] = "date_desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return mandi_service.list_market_prices(
        db,
        state=state,
        district=district,
        city=city,
        village=village,
        market=market,
        commodity=commodity,
        variety=variety,
        grade=grade,
        search=search,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )


@router.get("/states")
def get_states(db: Session = Depends(get_db)):
    return {"states": mandi_service.get_geo_states(db)}


@router.get("/districts")
def get_districts(state: str = Query(..., min_length=2), db: Session = Depends(get_db)):
    return {"state": state, "districts": mandi_service.get_geo_districts(db, state)}


@router.get("/cities")
def get_cities(
    state: Optional[str] = None,
    district: Optional[str] = None,
    db: Session = Depends(get_db),
):
    return {"cities": mandi_service.get_geo_cities(db, state, district)}


@router.get("/markets")
def get_markets(
    state: Optional[str] = None,
    district: Optional[str] = None,
    city: Optional[str] = None,
    db: Session = Depends(get_db),
):
    return {"markets": mandi_service.get_geo_markets(db, state, district, city)}


@router.get("/commodities")
def get_commodities(search: Optional[str] = None, db: Session = Depends(get_db)):
    return mandi_service.get_commodities(db, search)


@router.get("/top-state")
def get_top_state(
    state: str = Query(..., min_length=2),
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    grade: Optional[str] = None,
    limit: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
):
    return mandi_service.get_top_state_markets(db, state, commodity, variety, grade, limit)


@router.get("/top-india")
def get_top_india(
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    grade: Optional[str] = None,
    limit: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
):
    return mandi_service.get_top_india_markets(db, commodity, variety, grade, limit)


@router.get("/history")
def get_history(
    days: int = Query(30, ge=7, le=90),
    state: Optional[str] = None,
    district: Optional[str] = None,
    city: Optional[str] = None,
    market: Optional[str] = None,
    markets: Optional[str] = Query(None, description="Comma-separated market names"),
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    grade: Optional[str] = None,
    db: Session = Depends(get_db),
):
    market_list = [m.strip() for m in markets.split(",") if m.strip()] if markets else None
    return mandi_service.get_price_history(
        db,
        days=days,
        state=state,
        district=district,
        city=city,
        market=market,
        markets=market_list,
        commodity=commodity,
        variety=variety,
        grade=grade,
    )


@router.get("/compare")
def compare_markets(
    markets: str = Query(..., min_length=2, description="Comma-separated market names"),
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db),
):
    market_list = [m.strip() for m in markets.split(",") if m.strip()]
    if not market_list:
        raise HTTPException(422, "Provide at least one market name.")
    return mandi_service.compare_markets(db, market_list, commodity, variety, days)


@router.get("/nearby")
def nearby_markets(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    commodity: Optional[str] = None,
    limit: int = Query(10, ge=1, le=30),
    db: Session = Depends(get_db),
):
    return {"markets": mandi_service.find_nearby_markets(db, lat, lon, commodity, limit)}


@router.get("/sync-status")
def sync_status(db: Session = Depends(get_db)):
    return mandi_service.get_sync_status(db)


@router.post("/sync", dependencies=[Depends(require_admin)])
def trigger_sync(
    state: Optional[str] = None,
    page_size: int = Query(2000, ge=10, le=5000),
    max_pages: int = Query(10, ge=1, le=20),
    db: Session = Depends(get_db),
):
    return mandi_service.sync_agmarknet_prices(db, state=state, page_size=page_size, max_pages=max_pages)


@router.post("/import-csv", dependencies=[Depends(require_admin)])
def import_csv(body: MandiCsvIn, db: Session = Depends(get_db)):
    return mandi_service.import_agmarknet_csv(
        db, body.csv_text, body.source_label or "AGMARKNET Official CSV"
    )
