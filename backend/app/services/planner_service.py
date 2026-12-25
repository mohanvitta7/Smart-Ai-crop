"""Interactive Four-Month Cultivation Planner Service.

Month 1: Sowing & Establishment (Days 0–29)
Month 2: Vegetative Growth (Days 30–59)
Month 3: Flowering, Fruiting & Maturity (Days 60–89)
Month 4: Harvesting & Post-Harvest (Days 90–120)
"""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import Crop, CropCalendar, CropVariety, CultivationPlan, CultivationTask


def _classify_category(text: str) -> str:
    t = text.lower()
    if any(w in t for w in ("irrigat", "water", "drain", "awd")):
        return "irrigation"
    if any(w in t for w in ("fertiliz", "urea", "npk", "basal", "top-dress", "gypsum", "potash", "phosphorus", "boron")):
        return "fertilizer"
    if any(w in t for w in ("weed", "inter-cultiv", "thin")):
        return "weed"
    if any(w in t for w in ("pest", "disease", "blight", "borer", "mildew", "trap", "virus", "scout", "aphid", "fly", "rogue", "rust")):
        return "pest"
    if any(w in t for w in ("harvest", "pick", "lift", "thresh")):
        return "harvest"
    if any(w in t for w in ("store", "storage", "bag", "dry", "sell", "market", "pack")):
        return "storage"
    return "sowing"


def generate_plan_preview(
    db: Session,
    crop_slug: str,
    sowing_date: date,
    variety_name: str | None = None,
    area_acres: float = 1.0,
) -> dict:
    crop = db.scalar(select(Crop).where(Crop.slug == crop_slug))
    if not crop:
        raise LookupError(f"Unknown crop '{crop_slug}'.")
    if not crop.fits_4_month_window:
        raise ValueError(
            f"{crop.display_name} ({crop.duration_min_days}–{crop.duration_max_days} days) does NOT fit "
            f"within the strict 4-month (120-day) cultivation window. {crop.exclusion_reason or ''}"
        )

    varieties = db.scalars(
        select(CropVariety).where(CropVariety.crop_id == crop.id, CropVariety.fits_4_month_window.is_(True))
    ).all()
    selected_variety = next((v for v in varieties if variety_name and v.variety_name.lower() == variety_name.lower()), None)
    if selected_variety is None and varieties:
        selected_variety = varieties[0]

    cals = db.scalars(
        select(CropCalendar).where(CropCalendar.crop_id == crop.id).order_by(CropCalendar.month_number)
    ).all()

    months = []
    for c in cals:
        start_d = sowing_date + timedelta(days=(c.month_number - 1) * 30)
        end_d = sowing_date + timedelta(days=min(c.month_number * 30 - 1, crop.duration_max_days))
        if c.month_number == 4:
            end_d = sowing_date + timedelta(days=crop.duration_max_days)
        tasks = []
        n_tasks = max(len(c.tasks_json), 1)
        for i, task_text in enumerate(c.tasks_json):
            day_offset = (c.month_number - 1) * 30 + int((i / n_tasks) * 24)
            tasks.append({
                "title": task_text,
                "category": _classify_category(task_text),
                "due_date": (sowing_date + timedelta(days=day_offset)).isoformat(),
                "completed": False,
            })
        months.append({
            "month_number": c.month_number,
            "stage_name": c.stage_name,
            "title": c.title,
            "start_date": start_d.isoformat(),
            "end_date": end_d.isoformat(),
            "irrigation_note": c.irrigation_note,
            "nutrient_note": c.nutrient_note,
            "monitoring_note": c.monitoring_note,
            "tasks": tasks,
            "source_reference": c.source_reference,
        })

    return {
        "crop_slug": crop.slug,
        "crop_name": crop.display_name,
        "variety_name": selected_variety.variety_name if selected_variety else None,
        "duration_days": f"{crop.duration_min_days}–{crop.duration_max_days}",
        "seed_rate_kg_acre": crop.seed_rate_kg_acre,
        "area_acres": area_acres,
        "sowing_date": sowing_date.isoformat(),
        "expected_harvest_start": (sowing_date + timedelta(days=crop.duration_min_days)).isoformat(),
        "expected_harvest_end": (sowing_date + timedelta(days=crop.duration_max_days)).isoformat(),
        "months": months,
        "source_reference": crop.source_reference,
    }


def create_saved_plan(
    db: Session,
    crop_slug: str,
    sowing_date: date,
    state: str,
    district: str | None = None,
    mandal: str | None = None,
    village: str | None = None,
    season: str = "Kharif",
    variety_name: str | None = None,
    area_acres: float = 1.0,
    notes: str | None = None,
) -> dict:
    preview = generate_plan_preview(db, crop_slug, sowing_date, variety_name, area_acres)
    plan = CultivationPlan(
        crop_slug=preview["crop_slug"],
        crop_name=preview["crop_name"],
        variety_name=preview["variety_name"],
        state_name=state,
        district_name=district,
        mandal_name=mandal,
        village_name=village,
        season=season,
        sowing_date=sowing_date,
        expected_harvest_start=date.fromisoformat(preview["expected_harvest_start"]),
        expected_harvest_end=date.fromisoformat(preview["expected_harvest_end"]),
        area_acres=area_acres,
        status="active",
        notes=notes,
    )
    db.add(plan)
    db.flush()

    for m in preview["months"]:
        for t in m["tasks"]:
            db.add(
                CultivationTask(
                    plan_id=plan.id,
                    month_number=m["month_number"],
                    stage_name=m["stage_name"],
                    title=t["title"],
                    category=t["category"],
                    due_date=date.fromisoformat(t["due_date"]),
                    completed=False,
                )
            )
    db.commit()
    db.refresh(plan)
    return serialize_plan(plan)


def serialize_plan(plan: CultivationPlan) -> dict:
    today = date.today()
    tasks = [
        {
            "id": t.id,
            "month_number": t.month_number,
            "stage_name": t.stage_name,
            "title": t.title,
            "category": t.category,
            "due_date": t.due_date.isoformat(),
            "completed": t.completed,
            "completed_at": t.completed_at.isoformat() if t.completed_at else None,
            "farmer_note": t.farmer_note,
            "is_upcoming": (not t.completed) and today <= t.due_date <= (today + timedelta(days=7)),
            "is_overdue": (not t.completed) and t.due_date < today,
        }
        for t in plan.tasks
    ]
    total = len(tasks)
    done = sum(1 for t in tasks if t["completed"])
    return {
        "id": plan.id,
        "crop_slug": plan.crop_slug,
        "crop_name": plan.crop_name,
        "variety_name": plan.variety_name,
        "location": {
            "state": plan.state_name,
            "district": plan.district_name,
            "mandal": plan.mandal_name,
            "village": plan.village_name,
        },
        "season": plan.season,
        "sowing_date": plan.sowing_date.isoformat(),
        "expected_harvest_start": plan.expected_harvest_start.isoformat(),
        "expected_harvest_end": plan.expected_harvest_end.isoformat(),
        "area_acres": plan.area_acres,
        "status": plan.status,
        "notes": plan.notes,
        "progress_pct": round((done / total) * 100, 1) if total else 0.0,
        "completed_tasks": done,
        "total_tasks": total,
        "upcoming_alerts": [t for t in tasks if t["is_upcoming"] or t["is_overdue"]][:5],
        "tasks": tasks,
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
    }


def list_plans(db: Session) -> list[dict]:
    plans = db.scalars(select(CultivationPlan).order_by(desc(CultivationPlan.created_at)).limit(30)).all()
    return [serialize_plan(p) for p in plans]


def get_plan(db: Session, plan_id: int) -> dict | None:
    plan = db.get(CultivationPlan, plan_id)
    return serialize_plan(plan) if plan else None


def update_task(db: Session, task_id: int, completed: bool, farmer_note: str | None = None) -> dict | None:
    task = db.get(CultivationTask, task_id)
    if not task:
        return None
    task.completed = completed
    task.completed_at = datetime.now(timezone.utc) if completed else None
    if farmer_note is not None:
        task.farmer_note = farmer_note
    db.commit()
    plan = db.get(CultivationPlan, task.plan_id)
    return serialize_plan(plan) if plan else None
