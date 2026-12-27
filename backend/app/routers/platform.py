"""SmartCrop AI v2 platform API endpoints (AP & Telangana full-stack decision-support)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hmac
import json
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.db.models import Crop, CropVariety
from app.db.session import SessionLocal, db_healthcheck, get_db
from app.lgd_directory import LGDDirectoryError
from app.ml.predictor import CropPredictor
from app.services import (
    advisory_service,
    geography_service,
    market_service,
    notification_service,
    planner_service,
    recommendation_service,
    scheduler_service,
    soil_service,
    source_registry,
    weather_service,
)

router = APIRouter(prefix="/api/v2", tags=["SmartCrop v2 Platform"])

_predictor = CropPredictor()


def require_admin(
    x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
) -> None:
    """Enforce server-side ADMIN_API_KEY for privileged sync/import endpoints (fail-closed)."""
    expected = config.admin_api_key()
    if not expected:
        raise HTTPException(
            503,
            "Admin endpoints are disabled because ADMIN_API_KEY is not configured on the server.",
        )
    token = (x_admin_key or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise HTTPException(401, "Admin authentication required.")
    if not hmac.compare_digest(token, expected):
        raise HTTPException(403, "Invalid admin credentials.")


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------
class SoilObservationIn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    state: Optional[str] = None
    district: Optional[str] = None
    mandal: Optional[str] = None
    village: Optional[str] = None
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    unit_system: Literal["lab_kg_ha", "dataset_scale"] = "lab_kg_ha"
    soil_type: Optional[str] = None
    nitrogen: Optional[float] = Field(None, ge=0, le=2000)
    phosphorus: Optional[float] = Field(None, ge=0, le=1000)
    potassium: Optional[float] = Field(None, ge=0, le=2000)
    ph: Optional[float] = Field(None, ge=0, le=14)
    organic_carbon: Optional[float] = Field(None, ge=0, le=15)
    ec_ds_m: Optional[float] = Field(None, ge=0, le=30)
    moisture_30cm_pct: Optional[float] = Field(None, ge=0, le=100)
    moisture_60cm_pct: Optional[float] = Field(None, ge=0, le=100)
    moisture_100cm_pct: Optional[float] = Field(None, ge=0, le=100)
    source: str = "Farmer Soil Health Card Lab Report"
    quality_status: Literal["LIVE", "DELAYED", "HISTORICAL", "ESTIMATED"] = "HISTORICAL"
    observed_at: Optional[str] = None


class SoilAssessIn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    n_kg_ha: Optional[float] = Field(None, ge=0, le=2000)
    p_kg_ha: Optional[float] = Field(None, ge=0, le=1000)
    k_kg_ha: Optional[float] = Field(None, ge=0, le=2000)
    ph: Optional[float] = Field(None, ge=0, le=14)
    oc_pct: Optional[float] = Field(None, ge=0, le=15)
    ec_ds_m: Optional[float] = Field(None, ge=0, le=30)
    moisture_pct: Optional[float] = Field(None, ge=0, le=100)
    soil_type: Optional[str] = None


class HybridRecommendIn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    state: str = "Andhra Pradesh"
    district: Optional[str] = None
    season: Literal["Kharif", "Rabi", "Zaid"] = "Kharif"
    soil_type: Optional[str] = None
    ph: Optional[float] = Field(None, ge=0, le=14)
    nitrogen_dataset_scale: Optional[float] = Field(None, ge=0, le=300)
    phosphorus_dataset_scale: Optional[float] = Field(None, ge=0, le=300)
    potassium_dataset_scale: Optional[float] = Field(None, ge=0, le=400)
    temperature_c: Optional[float] = Field(None, ge=-10, le=60)
    humidity_pct: Optional[float] = Field(None, ge=0, le=100)
    seasonal_rainfall_mm: Optional[float] = Field(None, ge=0, le=5000)
    soil_moisture_pct: Optional[float] = Field(None, ge=0, le=100)
    sowing_date: Optional[date] = None
    strict_4_month: bool = True
    ml_model: Literal["random_forest", "xgboost"] = "random_forest"


class PlanPreviewIn(BaseModel):
    crop_slug: str
    sowing_date: date
    variety_name: Optional[str] = None
    area_acres: float = Field(1.0, gt=0, le=500)


class PlanCreateIn(PlanPreviewIn):
    state: str = "Andhra Pradesh"
    district: Optional[str] = None
    mandal: Optional[str] = None
    village: Optional[str] = None
    season: Literal["Kharif", "Rabi", "Zaid"] = "Kharif"
    notes: Optional[str] = None


class TaskUpdateIn(BaseModel):
    completed: bool
    farmer_note: Optional[str] = None


class FertilizerIn(BaseModel):
    crop_slug: str
    area_acres: float = Field(1.0, gt=0, le=500)
    n_kg_ha: Optional[float] = Field(None, ge=0, le=2000)
    p_kg_ha: Optional[float] = Field(None, ge=0, le=1000)
    k_kg_ha: Optional[float] = Field(None, ge=0, le=2000)
    ph: Optional[float] = Field(None, ge=0, le=14)
    oc_pct: Optional[float] = Field(None, ge=0, le=15)
    growth_stage_month: Optional[int] = Field(None, ge=1, le=4)


class IrrigationIn(BaseModel):
    crop_slug: str
    month_number: int = Field(1, ge=1, le=4)
    soil_moisture_pct: Optional[float] = Field(None, ge=0, le=100)
    moisture_source: str = "ESTIMATED (Open-Meteo model grid)"
    et0_mm_day: Optional[float] = Field(None, ge=0, le=20)
    temp_c: Optional[float] = Field(None, ge=-10, le=60)
    humidity_pct: Optional[float] = Field(None, ge=0, le=100)
    next_7d_rain_mm: Optional[float] = Field(None, ge=0, le=1000)


class DiseaseRiskIn(BaseModel):
    crop_slug: str
    growth_month: int = Field(2, ge=1, le=4)
    temp_c: Optional[float] = Field(None, ge=-10, le=60)
    humidity_pct: Optional[float] = Field(None, ge=0, le=100)
    rainfall_mm: Optional[float] = Field(None, ge=0, le=1000)


class YieldPredictIn(BaseModel):
    crop_slug: str
    state: str = "Andhra Pradesh"
    district: Optional[str] = None
    season: Literal["Kharif", "Rabi", "Zaid"] = "Kharif"
    area_acres: float = Field(1.0, gt=0, le=500)
    ph: Optional[float] = Field(None, ge=0, le=14)
    irrigation_assured: bool = True
    soil_health_status: str = "Moderate"
    sowing_date: Optional[date] = None


class ProfitabilityIn(BaseModel):
    expected_yield_qtl_per_acre: float = Field(..., ge=0, le=500)
    selling_price_inr_per_qtl: float = Field(..., ge=0, le=200000)
    cultivation_cost_inr_per_acre: float = Field(..., ge=0, le=500000)
    area_acres: float = Field(1.0, gt=0, le=500)
    price_source: str = "User-entered estimate"


class CsvImportIn(BaseModel):
    csv_text: str = Field(..., min_length=5)
    source_label: Optional[str] = None


class DashboardSummaryIn(BaseModel):
    state: str = "Andhra Pradesh"
    district: str = "Guntur"
    mandal: Optional[str] = None
    village: Optional[str] = None
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)
    season: Literal["Kharif", "Rabi", "Zaid"] = "Kharif"
    area_acres: float = Field(2.0, gt=0, le=500)
    soil_type: Optional[str] = None
    ph: Optional[float] = Field(None, ge=0, le=14)
    n_kg_ha: Optional[float] = Field(None, ge=0, le=2000)
    p_kg_ha: Optional[float] = Field(None, ge=0, le=1000)
    k_kg_ha: Optional[float] = Field(None, ge=0, le=2000)
    oc_pct: Optional[float] = Field(None, ge=0, le=15)
    ec_ds_m: Optional[float] = Field(None, ge=0, le=30)
    sowing_date: Optional[date] = None
    weather_provider: Literal["open-meteo", "weatherapi"] = "open-meteo"
    include_live_external: bool = True


# ---------------------------------------------------------------------------
# Health, Data Sources & ML Comparison
# ---------------------------------------------------------------------------
@router.get("/health")
def v2_health(db: Session = Depends(get_db)):
    return {
        "status": "ok",
        "database": db_healthcheck(),
        "ml": {
            "random_forest_loaded": _predictor.ready,
            "xgboost_artifact_present": config.XGB_MODEL_PATH.exists(),
            "comparison_report_present": config.MODEL_COMPARISON_PATH.exists(),
        },
        "scheduler_enabled": config.ENABLE_SCHEDULER,
        "external_keys_configured": {
            "weatherapi": config.weatherapi_key() is not None,
            "openweather": config.openweather_key() is not None,
            "data_gov_in_agmarknet": config.data_gov_in_key() is not None,
            "imd_token": config.imd_api_token() is not None,
        },
        "sources_summary": source_registry.get_sources_status(db)["summary"],
    }


@router.get("/sources")
def v2_sources(db: Session = Depends(get_db)):
    return source_registry.get_sources_status(db)


@router.post("/sources/{source_id}/probe", dependencies=[Depends(require_admin)])
def v2_probe_source(source_id: str, db: Session = Depends(get_db)):
    try:
        return source_registry.probe_source(source_id, db)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@router.get("/ml/comparison")
def v2_ml_comparison():
    if not config.MODEL_COMPARISON_PATH.exists():
        raise HTTPException(404, "Model comparison report not generated yet. Run: python -m app.ml.evaluate_models")
    return json.loads(config.MODEL_COMPARISON_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Geography Service
# ---------------------------------------------------------------------------
@router.get("/geography/priority-states")
def geo_priority_states(db: Session = Depends(get_db)):
    return {"states": geography_service.list_priority_states(db)}


@router.get("/geography/districts")
def geo_districts(state: str = Query(..., min_length=2), db: Session = Depends(get_db)):
    rows = geography_service.list_districts_db(db, state)
    if not rows:
        raise HTTPException(404, f"No districts found for '{state}'.")
    return {"state": state, "count": len(rows), "districts": rows}


@router.get("/geography/mandals")
def geo_mandals(
    district_code: int = Query(..., gt=0),
    refresh: bool = Query(False),
    db: Session = Depends(get_db),
):
    try:
        return geography_service.get_or_sync_mandals(db, district_code, force_refresh=refresh)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except LGDDirectoryError as exc:
        raise HTTPException(502, str(exc))


@router.get("/geography/villages")
def geo_villages(
    district_code: int = Query(..., gt=0),
    mandal: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    rows = geography_service.list_villages_db(db, district_code, mandal)
    return {
        "district_code": district_code,
        "mandal": mandal,
        "count": len(rows),
        "villages": rows,
        "note": (
            None
            if rows
            else "No official village CSV records imported for this district yet. Use Open-Meteo locality search or POST /api/v2/geography/import-villages with an official LGD CSV."
        ),
    }


@router.get("/geography/search")
def geo_search(
    q: str = Query(..., min_length=2, max_length=100),
    state: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    return geography_service.search_geography_db(db, q, state)


@router.get("/geography/nearest-station")
def geo_nearest_station(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    provider: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    st = geography_service.find_nearest_station(db, lat, lon, provider)
    if not st:
        raise HTTPException(404, "No monitoring stations available.")
    return st


@router.post("/geography/import-villages", dependencies=[Depends(require_admin)])
def geo_import_villages(body: CsvImportIn, db: Session = Depends(get_db)):
    return geography_service.import_villages_csv(
        db, body.csv_text, body.source_label or "Official LGD Village CSV"
    )


# ---------------------------------------------------------------------------
# Soil Intelligence Service
# ---------------------------------------------------------------------------
@router.get("/soil/estimate")
def soil_estimate(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    db: Session = Depends(get_db),
):
    return soil_service.fetch_soilgrids(lat, lon, db)


@router.get("/soil/latest")
def soil_latest(
    state: Optional[str] = None,
    district: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    db: Session = Depends(get_db),
):
    obs = soil_service.get_latest_soil_observation(db, state, district, lat, lon)
    if not obs:
        return {"available": False, "quality_status": "UNAVAILABLE", "message": "No stored soil observation found for this location."}
    return {"available": True, "observation": obs}


@router.post("/soil/observations")
def soil_create_observation(body: SoilObservationIn, db: Session = Depends(get_db)):
    return soil_service.save_soil_observation(db, body.model_dump())


@router.post("/soil/assess")
def soil_assess(body: SoilAssessIn):
    return soil_service.assess_soil_health_icar(
        n_kg_ha=body.n_kg_ha,
        p_kg_ha=body.p_kg_ha,
        k_kg_ha=body.k_kg_ha,
        ph=body.ph,
        oc_pct=body.oc_pct,
        ec_ds_m=body.ec_ds_m,
        moisture_pct=body.moisture_pct,
        soil_type=body.soil_type,
    )


# ---------------------------------------------------------------------------
# Weather & Historical Climate Services
# ---------------------------------------------------------------------------
@router.get("/weather/live")
def weather_live(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    provider: Literal["open-meteo", "weatherapi"] = Query("open-meteo"),
    state: Optional[str] = None,
    district: Optional[str] = None,
    mandal: Optional[str] = None,
    village: Optional[str] = None,
    db: Session = Depends(get_db),
):
    return weather_service.fetch_live_weather_and_moisture(
        lat,
        lon,
        preferred_provider=provider,
        db=db,
        location_meta={"state": state, "district": district, "mandal": mandal, "village": village},
    )


@router.get("/weather/climate-normals")
def weather_climate_normals(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    season: Literal["Kharif", "Rabi", "Zaid"] = Query("Kharif"),
    db: Session = Depends(get_db),
):
    climate = weather_service.fetch_historical_climate_normals(lat, lon, db)
    summary = weather_service.seasonal_climate_summary(climate, season)
    return {"climate_normals": climate, "seasonal_summary": summary}


# ---------------------------------------------------------------------------
# Crops Catalog & Hybrid Recommendation
# ---------------------------------------------------------------------------
@router.get("/crops/catalog")
def crops_catalog(fits_4_month: Optional[bool] = Query(None), db: Session = Depends(get_db)):
    q = select(Crop).order_by(Crop.display_name)
    if fits_4_month is not None:
        q = q.where(Crop.fits_4_month_window.is_(fits_4_month))
    crops = db.scalars(q).all()
    out = []
    for c in crops:
        vars_list = db.scalars(select(CropVariety).where(CropVariety.crop_id == c.id)).all()
        out.append({
            "slug": c.slug,
            "display_name": c.display_name,
            "scientific_name": c.scientific_name,
            "category": c.category,
            "in_ml_model": c.in_ml_model,
            "duration_min_days": c.duration_min_days,
            "duration_max_days": c.duration_max_days,
            "fits_4_month_window": c.fits_4_month_window,
            "exclusion_reason": c.exclusion_reason,
            "seasons": c.seasons_json,
            "ap_suitable": c.ap_suitable,
            "ts_suitable": c.ts_suitable,
            "water_need_level": c.water_need_level,
            "preferred_soil_types": c.preferred_soil_types_json,
            "ph_range": [c.ph_min, c.ph_max],
            "temp_range_c": [c.temp_min_c, c.temp_max_c],
            "rainfall_range_mm_season": [c.rainfall_min_mm_season, c.rainfall_max_mm_season],
            "estimated_cost_inr_acre": c.estimated_cost_inr_acre,
            "base_yield_qtl_acre": [c.base_yield_qtl_acre_min, c.base_yield_qtl_acre_max],
            "agmarknet_commodity": c.agmarknet_commodity,
            "varieties": [
                {"name": v.variety_name, "duration_days": v.duration_days, "state_scope": v.state_scope, "traits": v.traits}
                for v in vars_list
            ],
            "source_reference": c.source_reference,
        })
    return {
        "count": len(out),
        "eligible_4_month_count": sum(1 for x in out if x["fits_4_month_window"]),
        "excluded_count": sum(1 for x in out if not x["fits_4_month_window"]),
        "crops": out,
    }


@router.post("/recommend/hybrid")
def recommend_hybrid(body: HybridRecommendIn, db: Session = Depends(get_db)):
    return recommendation_service.recommend_hybrid(
        db,
        _predictor,
        state=body.state,
        district=body.district,
        season=body.season,
        soil_type=body.soil_type,
        ph=body.ph,
        nitrogen_dataset_scale=body.nitrogen_dataset_scale,
        phosphorus_dataset_scale=body.phosphorus_dataset_scale,
        potassium_dataset_scale=body.potassium_dataset_scale,
        temperature_c=body.temperature_c,
        humidity_pct=body.humidity_pct,
        seasonal_rainfall_mm=body.seasonal_rainfall_mm,
        soil_moisture_pct=body.soil_moisture_pct,
        sowing_date=body.sowing_date,
        strict_4_month=body.strict_4_month,
        ml_model=body.ml_model,
    )


# ---------------------------------------------------------------------------
# 4-Month Interactive Cultivation Planner
# ---------------------------------------------------------------------------
@router.post("/planner/preview")
def planner_preview(body: PlanPreviewIn, db: Session = Depends(get_db)):
    try:
        return planner_service.generate_plan_preview(db, body.crop_slug, body.sowing_date, body.variety_name, body.area_acres)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.post("/planner/plans")
def planner_create(body: PlanCreateIn, db: Session = Depends(get_db)):
    try:
        return planner_service.create_saved_plan(
            db,
            body.crop_slug,
            body.sowing_date,
            state=body.state,
            district=body.district,
            mandal=body.mandal,
            village=body.village,
            season=body.season,
            variety_name=body.variety_name,
            area_acres=body.area_acres,
            notes=body.notes,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/planner/plans")
def planner_list(db: Session = Depends(get_db)):
    return {"plans": planner_service.list_plans(db)}


@router.get("/planner/plans/{plan_id}")
def planner_get(plan_id: int, db: Session = Depends(get_db)):
    plan = planner_service.get_plan(db, plan_id)
    if not plan:
        raise HTTPException(404, "Plan not found.")
    return plan


@router.patch("/planner/tasks/{task_id}")
def planner_update_task(task_id: int, body: TaskUpdateIn, db: Session = Depends(get_db)):
    updated = planner_service.update_task(db, task_id, body.completed, body.farmer_note)
    if not updated:
        raise HTTPException(404, "Task not found.")
    return updated


# ---------------------------------------------------------------------------
# Fertilizer, Irrigation, Disease Risk & Yield Advisories
# ---------------------------------------------------------------------------
@router.post("/advisory/fertilizer")
def advisory_fertilizer(body: FertilizerIn, db: Session = Depends(get_db)):
    try:
        return advisory_service.build_fertilizer_plan(
            db, body.crop_slug, body.area_acres, body.n_kg_ha, body.p_kg_ha, body.k_kg_ha,
            body.ph, body.oc_pct, body.growth_stage_month,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc))


@router.post("/advisory/irrigation")
def advisory_irrigation(body: IrrigationIn, db: Session = Depends(get_db)):
    try:
        return advisory_service.build_irrigation_advice(
            db, body.crop_slug, body.month_number, body.soil_moisture_pct, body.moisture_source,
            body.et0_mm_day, body.temp_c, body.humidity_pct, body.next_7d_rain_mm,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc))


@router.post("/advisory/disease-risk")
def advisory_disease(body: DiseaseRiskIn):
    return advisory_service.assess_disease_risk(
        body.crop_slug, body.growth_month, body.temp_c, body.humidity_pct, body.rainfall_mm
    )


@router.post("/advisory/yield")
def advisory_yield(body: YieldPredictIn, db: Session = Depends(get_db)):
    try:
        return advisory_service.predict_yield(
            db, body.crop_slug, body.state, body.district, body.season, body.area_acres,
            body.ph, body.irrigation_assured, body.soil_health_status, body.sowing_date,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc))


# ---------------------------------------------------------------------------
# Market Intelligence & Profitability
# ---------------------------------------------------------------------------
@router.get("/market/prices")
def market_prices(
    state: str = Query("Andhra Pradesh"),
    commodity: Optional[str] = None,
    district: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return market_service.fetch_and_cache_mandi_prices(db, state, commodity, district, limit)


@router.post("/market/import-csv", dependencies=[Depends(require_admin)])
def market_import_csv(body: CsvImportIn, db: Session = Depends(get_db)):
    return market_service.import_mandi_csv(
        db, body.csv_text, body.source_label or "Official Agmarknet CSV Import"
    )


@router.post("/market/profitability")
def market_profitability(body: ProfitabilityIn):
    return market_service.calculate_profitability(
        body.expected_yield_qtl_per_acre,
        body.selling_price_inr_per_qtl,
        body.cultivation_cost_inr_per_acre,
        body.area_acres,
        body.price_source,
    )


# ---------------------------------------------------------------------------
# Unified Real-Time Dashboard Aggregator
# ---------------------------------------------------------------------------
@router.post("/dashboard/summary")
def dashboard_summary(body: DashboardSummaryIn, db: Session = Depends(get_db)):
    # Resolve district coordinates from DB
    dist_rows = geography_service.list_districts_db(db, body.state)
    dist = next((d for d in dist_rows if d["name"].lower() == body.district.lower()), None)
    lat = body.lat if body.lat is not None else (dist["lat"] if dist else None)
    lon = body.lon if body.lon is not None else (dist["lon"] if dist else None)

    if lat is None or lon is None:
        raise HTTPException(404, f"Coordinates unavailable for {body.district}, {body.state}.")

    nearest_station = geography_service.find_nearest_station(db, lat, lon)

    if body.include_live_external:
        def _run_weather():
            with SessionLocal() as wdb:
                return weather_service.get_weather_with_freshness(
                    lat, lon, body.weather_provider, wdb,
                    {"state": body.state, "district": body.district, "mandal": body.mandal, "village": body.village},
                    max_age_minutes=15,
                )

        def _run_climate():
            with SessionLocal() as cdb:
                return weather_service.fetch_historical_climate_normals(lat, lon, cdb)

        def _run_soilgrids():
            with SessionLocal() as sdb:
                return soil_service.fetch_soilgrids(lat, lon, sdb)

        with ThreadPoolExecutor(max_workers=3) as pool:
            fw = pool.submit(_run_weather)
            fc = pool.submit(_run_climate)
            fs = pool.submit(_run_soilgrids)
            try:
                live_weather = fw.result(timeout=15.0)
            except Exception:
                live_weather = {"available": False, "quality_status": "UNAVAILABLE"}
            try:
                climate = fc.result(timeout=15.0)
            except Exception:
                climate = {"available": False, "quality_status": "UNAVAILABLE", "months": []}
            try:
                soilgrids = fs.result(timeout=15.0)
            except Exception:
                soilgrids = {"available": False, "quality_status": "UNAVAILABLE"}
    else:
        live_weather = {"available": False, "quality_status": "UNAVAILABLE"}
        climate = {"available": False, "quality_status": "UNAVAILABLE", "months": []}
        soilgrids = {"available": False, "quality_status": "UNAVAILABLE"}

    seasonal = weather_service.seasonal_climate_summary(climate, body.season)
    soil_latest = soil_service.get_latest_soil_observation(db, body.state, body.district, lat, lon)

    eff_ph = body.ph if body.ph is not None else (
        soil_latest["ph"] if soil_latest and soil_latest.get("ph") is not None
        else ((soilgrids.get("ph") or {}).get("value") if soilgrids.get("available") else None)
    )
    eff_soil_type = body.soil_type or (
        soil_latest["soil_type"] if soil_latest and soil_latest.get("soil_type")
        else ((soilgrids.get("soil_texture") or {}).get("value") if soilgrids.get("available") else None)
    )
    eff_oc = body.oc_pct if body.oc_pct is not None else (
        soil_latest["organic_carbon_pct"] if soil_latest and soil_latest.get("organic_carbon_pct") is not None
        else ((soilgrids.get("organic_carbon_pct") or {}).get("value") if soilgrids.get("available") else None)
    )
    root_moisture = (live_weather.get("soil_moisture") or {}).get("root_zone_pct") if live_weather.get("available") else None

    soil_assessment = soil_service.assess_soil_health_icar(
        n_kg_ha=body.n_kg_ha,
        p_kg_ha=body.p_kg_ha,
        k_kg_ha=body.k_kg_ha,
        ph=eff_ph,
        oc_pct=eff_oc,
        ec_ds_m=body.ec_ds_m,
        moisture_pct=root_moisture,
        soil_type=eff_soil_type,
    )

    cur_temp = (live_weather.get("current") or {}).get("temperature_c") if live_weather.get("available") else None
    cur_rh = (live_weather.get("current") or {}).get("humidity_pct") if live_weather.get("available") else None
    et0 = (live_weather.get("current") or {}).get("et0_mm_day") if live_weather.get("available") else None
    rain_7d = live_weather.get("next_7d_rainfall_mm") if live_weather.get("available") else None

    # Use 4-month historical seasonal climate averages for crop planning (NOT 7-day forecast!)
    plan_temp = seasonal.get("avg_temp_c") if seasonal.get("available") else cur_temp
    plan_rh = seasonal.get("avg_humidity_pct") if seasonal.get("available") else cur_rh
    plan_rain = seasonal.get("total_rainfall_mm") if seasonal.get("available") else None

    hybrid = recommendation_service.recommend_hybrid(
        db,
        _predictor,
        state=body.state,
        district=body.district,
        season=body.season,
        soil_type=eff_soil_type,
        ph=eff_ph,
        temperature_c=plan_temp,
        humidity_pct=plan_rh,
        seasonal_rainfall_mm=plan_rain,
        soil_moisture_pct=root_moisture,
        sowing_date=body.sowing_date,
        strict_4_month=True,
    )

    top_crop_slug = hybrid["recommendations"][0]["slug"] if hybrid["recommendations"] else "rice"
    sow_d = body.sowing_date or date.today()
    planner = planner_service.generate_plan_preview(db, top_crop_slug, sow_d, area_acres=body.area_acres)
    fertilizer = advisory_service.build_fertilizer_plan(
        db, top_crop_slug, body.area_acres, body.n_kg_ha, body.p_kg_ha, body.k_kg_ha, eff_ph, eff_oc, 1
    )
    irrigation = advisory_service.build_irrigation_advice(
        db, top_crop_slug, 1, root_moisture,
        (live_weather.get("soil_moisture") or {}).get("source", "UNAVAILABLE"),
        et0, cur_temp, cur_rh, rain_7d,
    )
    disease = advisory_service.assess_disease_risk(top_crop_slug, 2, cur_temp, cur_rh, rain_7d)
    yield_est = advisory_service.predict_yield(
        db, top_crop_slug, body.state, body.district, body.season, body.area_acres,
        eff_ph, True, soil_assessment["overall_health"], sow_d,
    )
    commodity = hybrid["recommendations"][0].get("agmarknet_commodity") if hybrid["recommendations"] else None
    market = market_service.fetch_and_cache_mandi_prices(db, body.state, commodity, body.district, limit=15)
    sync_info = scheduler_service.get_sync_overview(db)

    # Farmer-friendly DATA UPDATED summary (no raw API error dumps)
    soil_obs_date = (
        soil_latest.get("observed_at")
        if soil_latest and soil_latest.get("observed_at")
        else (soilgrids.get("retrieved_at") if soilgrids.get("available") else None)
    )
    market_latest_date = market["prices"][0]["price_date"] if market.get("prices") else None
    data_updated = {
        "weather_observed_at": (live_weather.get("current") or {}).get("observed_at") if live_weather.get("available") else None,
        "weather_source": live_weather.get("source_label") if live_weather.get("available") else "Unavailable",
        "weather_freshness": live_weather.get("quality_status", "UNAVAILABLE"),
        "soil_recorded_at": soil_obs_date,
        "soil_source": (
            soil_latest.get("source")
            if soil_latest
            else ("ISRIC SoilGrids 250m estimate" if soilgrids.get("available") else "No lab soil test recorded")
        ),
        "soil_freshness": (
            soil_latest.get("quality_status")
            if soil_latest
            else ("ESTIMATED" if soilgrids.get("available") else "UNAVAILABLE")
        ),
        "rainfall_observed_at": (live_weather.get("current") or {}).get("observed_at") if live_weather.get("available") else None,
        "rainfall_freshness": live_weather.get("quality_status", "UNAVAILABLE"),
        "market_price_date": market_latest_date,
        "market_freshness": market.get("quality_status", "UNAVAILABLE"),
        "last_successful_sync_ist": sync_info.get("last_successful_sync_ist"),
        "next_scheduled_sync_ist": sync_info.get("next_scheduled_sync_ist"),
        "next_daily_5am_ist": sync_info.get("next_daily_5am_ist"),
    }

    return {
        "location": {
            "state": body.state,
            "district": body.district,
            "mandal": body.mandal,
            "village": body.village,
            "lat": lat,
            "lon": lon,
            "nearest_station": nearest_station,
        },
        "data_updated": data_updated,
        "soil": {
            "assessment": soil_assessment,
            "soilgrids_estimate": soilgrids,
            "latest_stored_observation": soil_latest,
        },
        "weather": live_weather,
        "weather_alerts": weather_service.compute_weather_alerts(live_weather),
        "seasonal_climate": seasonal,
        "recommendations": hybrid,
        "planner_preview": planner,
        "fertilizer": fertilizer,
        "irrigation": irrigation,
        "disease_risk": disease,
        "yield_prediction": yield_est,
        "market": market,
    }


# ---------------------------------------------------------------------------
# Administrative Data Synchronisation & Scheduler Monitoring (Admin Only)
# ---------------------------------------------------------------------------
@router.get("/notifications")
def list_notifications(
    state: Optional[str] = None,
    district: Optional[str] = None,
    db: Session = Depends(get_db),
):
    return notification_service.get_farmer_notifications(db, state=state, district=district)


@router.get("/admin/sync/status", dependencies=[Depends(require_admin)])
def admin_sync_status(db: Session = Depends(get_db)):
    from sqlalchemy import func
    from app.db.models import MarketPrice
    from app.db.session import db_dialect

    overview = scheduler_service.get_sync_overview(db)
    overview["mandi_records_count"] = int(db.scalar(select(func.count(MarketPrice.id))) or 0)
    overview["db_dialect"] = db_dialect()
    return overview


@router.post("/admin/sync/run", dependencies=[Depends(require_admin)])
def admin_sync_run(
    job_id: str = Query("daily_full_sync_5am_ist"),
    db: Session = Depends(get_db),
):
    try:
        return scheduler_service.execute_sync_job(db, job_id, trigger_type="manual")
    except ValueError as exc:
        raise HTTPException(404, str(exc))
