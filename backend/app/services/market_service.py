"""Market Intelligence & Profitability Service (Agmarknet via data.gov.in).

Official API:
  https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070
Requires DATA_GOV_IN_API_KEY in backend/.env.
When unconfigured, clearly reports UNAVAILABLE/AUTH_REQUIRED — NEVER fabricates live mandi prices.
Also supports CSV import of official Agmarknet/AP/TS market bulletins.
"""
import csv
from datetime import datetime, timedelta, timezone
import io

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app import config
from app.db.models import MarketPrice, MarketSyncLog
from app.services import mandi_service

AGMARKNET_RESOURCE_ID = config.agmarknet_resource_id()


def fetch_and_cache_mandi_prices(
    db: Session,
    state: str,
    commodity: str | None = None,
    district: str | None = None,
    limit: int = 50,
) -> dict:
    """Serve AGMARKNET mandi prices using the unified mandi_service (35985678-0d79-46b4-9ed6-6f13308a1d24)."""
    key = config.data_gov_in_key()
    api_status = "configured" if key else "auth_required"
    api_note = None
    ingested = 0

    # Only trigger a live AGMARKNET check if no recent sync ran in the last 3 hours
    cutoff = datetime.now(timezone.utc) - timedelta(hours=3)
    recent_sync = db.scalars(
        select(MarketSyncLog)
        .where(MarketSyncLog.status == "success", MarketSyncLog.finished_at >= cutoff)
        .order_by(desc(MarketSyncLog.finished_at))
        .limit(1)
    ).first()

    if key and recent_sync is None:
        res = mandi_service.sync_agmarknet_prices(db, state=state, page_size=500, max_pages=1)
        ingested = int(res.get("records_inserted", 0))
        if res.get("status") == "success":
            api_status = "live_synced"
        else:
            api_note = f"Live AGMARKNET refresh unavailable ({res.get('error_message') or 'network timeout'}); showing stored historical records."
    elif not key:
        api_note = (
            "Live Agmarknet prices require a free DATA_GOV_IN_API_KEY in backend/.env "
            f"(resource {AGMARKNET_RESOURCE_ID}). Fake prices are never generated. "
            "You can also import an official Agmarknet CSV bulletin."
        )
    else:
        api_status = "cached_fresh"

    q = select(MarketPrice).where(func.lower(MarketPrice.state_name) == state.lower())
    if commodity:
        q = q.where(MarketPrice.commodity.ilike(f"%{commodity}%"))
    if district:
        q = q.where(MarketPrice.district_name.ilike(f"%{district}%"))
    rows = db.scalars(q.order_by(desc(MarketPrice.price_date)).limit(limit)).all()

    if not rows and district and commodity:
        q2 = select(MarketPrice).where(
            func.lower(MarketPrice.state_name) == state.lower(),
            MarketPrice.commodity.ilike(f"%{commodity}%"),
        )
        rows = db.scalars(q2.order_by(desc(MarketPrice.price_date)).limit(limit)).all()
    if not rows and (district or commodity):
        q3 = select(MarketPrice).where(func.lower(MarketPrice.state_name) == state.lower())
        rows = db.scalars(q3.order_by(desc(MarketPrice.price_date)).limit(limit)).all()

    return {
        "state": state,
        "district": district,
        "commodity_filter": commodity,
        "api_status": api_status,
        "ingested_now": ingested,
        "quality_status": "DELAYED" if rows else ("AUTH_REQUIRED" if not key else "UNAVAILABLE"),
        "source": f"AGMARKNET (data.gov.in · {config.agmarknet_resource_id()})" if key else "Local DB cache / Official CSV import",
        "note": api_note,
        "prices": [
            {
                "state": p.state_name,
                "district": p.district_name,
                "market": p.market_name,
                "commodity": p.commodity,
                "variety": p.variety,
                "min_price_inr": p.min_price_inr,
                "max_price_inr": p.max_price_inr,
                "modal_price_inr": p.modal_price_inr,
                "unit": p.unit,
                "price_date": p.price_date,
                "source": p.source,
                "quality_status": p.quality_status,
                "retrieved_at": p.retrieved_at.isoformat() if p.retrieved_at else None,
            }
            for p in rows
        ],
    }


def calculate_profitability(
    expected_yield_qtl_per_acre: float,
    selling_price_inr_per_qtl: float,
    cultivation_cost_inr_per_acre: float,
    area_acres: float = 1.0,
    price_source: str = "User-entered estimate",
) -> dict:
    revenue_per_acre = round(expected_yield_qtl_per_acre * selling_price_inr_per_qtl, 2)
    profit_per_acre = round(revenue_per_acre - cultivation_cost_inr_per_acre, 2)
    total_revenue = round(revenue_per_acre * area_acres, 2)
    total_cost = round(cultivation_cost_inr_per_acre * area_acres, 2)
    total_profit = round(total_revenue - total_cost, 2)
    roi_pct = round((total_profit / total_cost) * 100.0, 1) if total_cost > 0 else None
    return {
        "area_acres": area_acres,
        "expected_yield_qtl_per_acre": expected_yield_qtl_per_acre,
        "selling_price_inr_per_qtl": selling_price_inr_per_qtl,
        "cultivation_cost_inr_per_acre": cultivation_cost_inr_per_acre,
        "estimated_revenue_per_acre_inr": revenue_per_acre,
        "estimated_profit_per_acre_inr": profit_per_acre,
        "estimated_total_revenue_inr": total_revenue,
        "estimated_total_cost_inr": total_cost,
        "estimated_total_profit_inr": total_profit,
        "roi_pct": roi_pct,
        "price_source": price_source,
        "quality_status": "ESTIMATED",
        "disclaimer": "All revenue, cost, and profit figures are ESTIMATES only — actual market prices, transport, grading, and weather affect farm returns.",
    }
