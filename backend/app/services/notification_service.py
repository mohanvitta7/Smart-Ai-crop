"""In-App Farmer Notifications Service (Weather, Cultivation Tasks & Mandi Highlights)."""
from datetime import date, timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import CultivationPlan, CultivationTask, MarketPrice, WeatherObservation


def get_farmer_notifications(db: Session, state: str | None = None, district: str | None = None) -> dict:
    items: list[dict] = []

    # 1. Weather alerts from latest stored observations
    wx_q = select(WeatherObservation).order_by(desc(WeatherObservation.observed_at))
    if state:
        wx_q = wx_q.where(WeatherObservation.state_name.ilike(f"%{state}%"))
    if district:
        wx_q = wx_q.where(WeatherObservation.district_name.ilike(f"%{district}%"))
    wx = db.scalars(wx_q.limit(1)).first()
    if wx:
        if (wx.temperature_c or 0) >= 40:
            items.append({
                "id": f"wx-heat-{wx.id}",
                "category": "weather",
                "severity": "high",
                "title": f"Heat Alert in {wx.district_name}",
                "message": f"Temperature reached {wx.temperature_c} °C. Schedule irrigation in early morning/evening.",
                "timestamp": wx.observed_at.isoformat() if wx.observed_at else None,
            })
        elif (wx.rainfall_mm or 0) >= 25:
            items.append({
                "id": f"wx-rain-{wx.id}",
                "category": "weather",
                "severity": "high",
                "title": f"Rainfall Alert in {wx.district_name}",
                "message": f"Recorded {wx.rainfall_mm} mm rainfall. Pause spraying and check field drainage.",
                "timestamp": wx.observed_at.isoformat() if wx.observed_at else None,
            })

    # 2. Upcoming Cultivation Tasks (within next 7 days)
    horizon = (date.today() + timedelta(days=7)).isoformat()
    tasks = db.scalars(
        select(CultivationTask)
        .where(CultivationTask.completed.is_(False), CultivationTask.due_date <= horizon)
        .order_by(CultivationTask.due_date)
        .limit(5)
    ).all()
    for t in tasks:
        plan = db.get(CultivationPlan, t.plan_id)
        items.append({
            "id": f"task-{t.id}",
            "category": "planner",
            "severity": "medium",
            "title": f"Upcoming Task: {t.title}",
            "message": f"{plan.crop_name if plan else 'Crop'} · Due {t.due_date} (Month {t.month_number})",
            "timestamp": t.due_date,
        })

    # 3. Top Mandi Highlight
    mp_q = select(MarketPrice).where(MarketPrice.modal_price_inr.is_not(None))
    if state:
        mp_q = mp_q.where(MarketPrice.state_name.ilike(f"%{state}%"))
    top_mp = db.scalars(mp_q.order_by(desc(MarketPrice.price_date), desc(MarketPrice.modal_price_inr)).limit(1)).first()
    if top_mp:
        items.append({
            "id": f"mandi-{top_mp.id}",
            "category": "mandi",
            "severity": "info",
            "title": f"Top Mandi Highlight: {top_mp.commodity}",
            "message": f"{top_mp.market_name} ({top_mp.state_name}): ₹{top_mp.modal_price_inr}/qtl on {top_mp.price_date}",
            "timestamp": top_mp.price_date,
        })

    return {"count": len(items), "notifications": items}
