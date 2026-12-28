"""Smart Crop – FastAPI backend."""
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import time

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app import config
from app.agriculture import agricultural_source_catalog
from app.db.seed import seed_if_empty
from app.db.session import get_db, init_db
from app.districts import (
    find_district,
    find_district_by_code,
    find_state,
    geography_metadata,
    list_districts,
    list_districts_for_state,
    list_states,
)
from app.fertilizer import recommend_fertilizers
from app.lgd_directory import LGDDirectoryError, list_subdistricts
from app.location_search import LocationSearchError, search_locations
from app.ml.predictor import CropPredictor, ModelNotReady
from app.routers.market_prices import router as market_prices_router
from app.routers.platform import router as platform_router
from app.schemas import RecommendRequest, SoilInput
from app.services.scheduler_service import start_scheduler, stop_scheduler
from app.services.suitability_service import persist_recommendation_log, rank_with_suitability
from app.soil import analyze_soil
from app.weather import ProviderNotConfigured, WeatherError, get_weather

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
# Prevent httpx from logging full request URLs that may contain query-string API keys.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("smartcrop")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    try:
        seed_if_empty()
    except Exception as exc:
        logger.warning("Startup seed skipped: %s", exc)
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(
    title="SmartCrop AI API",
    version="2.0.0",
    description="Real-time intelligent agricultural decision-support platform for Andhra Pradesh & Telangana.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Admin-Key"],
)

# Lightweight in-memory per-IP rate limiter
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path.startswith("/api/") and config.RATE_LIMIT_PER_MINUTE > 0:
        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        bucket = _rate_buckets[client_ip]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= config.RATE_LIMIT_PER_MINUTE:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Please wait briefly."})
        bucket.append(now)
    return await call_next(request)


app.include_router(platform_router)
app.include_router(market_prices_router)

predictor = CropPredictor()

SCORE_NOTE = ("Scores are Random Forest vote shares from predict_proba(). They are not guaranteed "
              "probabilities of crop success.")


def _need_model() -> None:
    if not predictor.ready:
        raise HTTPException(503, "Model not trained yet. Run `python train_model.py` in the backend folder.")


@app.get("/")
def api_root():
    return {
        "name": "SmartCrop AI API",
        "version": "2.0.0",
        "status": "ok",
        "health": "/api/health",
        "v2_health": "/api/v2/health",
        "docs": "/docs",
        "openapi": "/openapi.json",
    }


@app.get("/api/health")
def health():
    m = predictor.metrics
    return {
        "status": "ok",
        "model_loaded": predictor.ready,
        "crop_classes": len(predictor.classes) if predictor.ready else 0,
        "openweather_configured": config.openweather_key() is not None,  # boolean only; key never exposed
        "weatherapi_configured": config.weatherapi_key() is not None,  # boolean only; key never exposed
        "model_info": {k: m.get(k) for k in (
            "algorithm", "n_estimators", "n_rows", "n_features", "n_classes", "split", "n_train", "n_test",
            "test_accuracy", "test_precision_macro", "test_recall_macro", "test_f1_macro",
            "test_f1_weighted", "per_class_metrics", "confusion_matrix_labels", "confusion_matrix",
            "scikit_learn_version", "feature_importances", "trained_at", "note")} if m else None,
    }


@app.get("/api/districts")
def districts(state: str | None = Query(None, min_length=1, max_length=80)):
    if state:
        state_record = find_state(state)
        if state_record is None:
            raise HTTPException(404, f"Unknown Indian state or union territory '{state}'.")
        selected = list_districts_for_state(state_record["name"])
        if selected is None:
            raise HTTPException(404, f"Unknown Indian state or union territory '{state}'.")
        return {
            "state": state_record["name"],
            "districts": selected,
            "source": geography_metadata()["source_url"],
        }
    return {
        "states": list_districts(),
        "note": "District names and LGD codes are official. Coordinates are available for the original Andhra Pradesh and Telangana entries; other districts are geocoded when requested.",
        "source": geography_metadata()["source_url"],
    }


@app.get("/api/locations/states")
def locations_states():
    return {
        "country": "India",
        "states": list_states(),
        "source": geography_metadata(),
    }


@app.get("/api/locations/subdistricts")
def locations_subdistricts(district_code: int = Query(..., gt=0)):
    district = find_district_by_code(district_code)
    if district is None:
        raise HTTPException(404, "Unknown LGD district code.")
    try:
        subdistricts = list_subdistricts(district_code)
    except ValueError as error:
        raise HTTPException(404, str(error))
    except LGDDirectoryError as error:
        raise HTTPException(502, str(error))
    return {
        "district_code": district_code,
        "district": district["name"],
        "subdistricts": subdistricts,
        "source": "https://lgdirectory.gov.in/",
    }


@app.get("/api/locations/search")
def locations_search(
    query: str = Query(..., min_length=2, max_length=100),
    state: str | None = Query(None, min_length=1, max_length=80),
    district: str | None = Query(None, min_length=1, max_length=80),
    subdistrict: str | None = Query(None, min_length=1, max_length=100),
):
    if state and find_state(state) is None:
        raise HTTPException(422, f"Unknown Indian state or union territory '{state}'.")
    if state and district and find_district(state, district) is None:
        raise HTTPException(422, f"'{district}' is not a district of {state}.")
    try:
        results = search_locations(query, state, district, subdistrict)
    except LocationSearchError as error:
        raise HTTPException(502, str(error))
    return {
        "query": query,
        "results": results,
        "source": "Open-Meteo Geocoding API",
    }


@app.get("/api/agriculture/sources")
def agriculture_sources():
    return agricultural_source_catalog()


@app.get("/api/crops")
def crops():
    _need_model()
    return {"crops": predictor.classes}


@app.get("/api/weather")
def weather(state: str | None = Query(None, min_length=1, max_length=80),
            district: str | None = Query(None, min_length=1, max_length=80),
            subdistrict: str | None = Query(None, max_length=100),
            village: str | None = Query(None, max_length=80),
            provider: str = Query("open-meteo", pattern="^(open-meteo|openweather|weatherapi)$"),
            latitude: float | None = Query(None, ge=-90, le=90),
            longitude: float | None = Query(None, ge=-180, le=180),
            location_method: str = Query("browser_geolocation", pattern="^(browser_geolocation|geocoded_place)$"),
            refresh: bool = Query(False)):
    if (latitude is None) != (longitude is None):
        raise HTTPException(422, "Both latitude and longitude are required.")
    if latitude is None and longitude is None and state and district and find_district(state, district) is None:
        raise HTTPException(404, f"Unknown district '{district}' for state '{state}'.")
    try:
        return get_weather(
            state,
            district,
            village,
            provider,
            latitude,
            longitude,
            refresh,
            subdistrict=subdistrict,
            location_method=location_method,
        )
    except ProviderNotConfigured as e:
        raise HTTPException(400, str(e))
    except WeatherError as e:
        if state and district and ("rate limit" in str(e).lower() or "429" in str(e)):
            from sqlalchemy import desc, select
            from app.db.models import WeatherObservation
            from app.db.session import SessionLocal
            from app.weather import RAINFALL_NOTE, resolve_coordinates

            def _iso(val):
                return val.isoformat() if hasattr(val, "isoformat") else val

            with SessionLocal() as db:
                row = db.scalars(
                    select(WeatherObservation)
                    .where(
                        WeatherObservation.state_name.ilike(state),
                        WeatherObservation.district_name.ilike(district),
                        WeatherObservation.temperature_c.is_not(None),
                        WeatherObservation.humidity_pct.is_not(None),
                    )
                    .order_by(desc(WeatherObservation.observed_at))
                    .limit(1)
                ).first()
                if row is not None:
                    loc = resolve_coordinates(state, district, village, latitude, longitude, subdistrict, location_method)
                    return {
                        "provider": "open-meteo-cached",
                        "source_label": f"{row.source} (Cached Fallback)",
                        "data_kind": "Cached weather observation from Neon database (upstream provider rate-limited).",
                        "temperature_c": round(float(row.temperature_c), 1),
                        "humidity_pct": round(float(row.humidity_pct), 0),
                        "wind_speed_kph": row.wind_speed_kph,
                        "cloud_cover_pct": row.cloud_cover_pct,
                        "weather_description": row.weather_description,
                        "weather_icon_url": None,
                        "observed_at": _iso(row.observed_at),
                        "observed_timezone": "UTC",
                        "retrieved_at": _iso(row.retrieved_at),
                        "daily_forecast": [],
                        "reference_precipitation": {
                            "current_hour_mm": row.rainfall_mm,
                            "current_precipitation_mm": row.rainfall_mm,
                            "past_7_days_mm": None,
                            "today_and_next_6_days_forecast_mm": None,
                            "current_value_description": "Cached observation precipitation; reference only.",
                            "forecast_value_description": "Unavailable during upstream rate limit.",
                            "note": "Reference only; not matched to dataset rainfall period.",
                        },
                        "rainfall_usable_for_model": False,
                        "rainfall_note": RAINFALL_NOTE,
                        "fallback_used": True,
                        "fallback_from": provider,
                        "fallback_reason": str(e),
                        "location": loc,
                    }
        raise HTTPException(502, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


def _soil_and_fertilizer(n, p, k, ph):
    if not predictor.ranges:
        raise HTTPException(503, "Soil reference ranges missing. Run `python train_model.py`.")
    soil = analyze_soil(n, p, k, ph, predictor.ranges)
    return soil, recommend_fertilizers(soil)


@app.post("/api/analyze-soil")
def analyze(body: SoilInput):
    soil, fert = _soil_and_fertilizer(body.N, body.P, body.K, body.ph)
    return {
        "soil_analysis": soil,
        "fertilizer": fert,
        "soil_source": body.soil_source,
    }


@app.post("/api/recommend")
def recommend(body: RecommendRequest, db: Session = Depends(get_db)):
    _need_model()
    if body.state and body.district and find_district(body.state, body.district) is None:
        raise HTTPException(422, f"'{body.district}' is not a district of {body.state}.")
    values = {"N": body.N, "P": body.P, "K": body.K, "temperature": body.temperature,
              "humidity": body.humidity, "ph": body.ph, "rainfall": body.rainfall}
    try:
        all_candidates = predictor.predict_all(values)
    except ModelNotReady as e:
        raise HTTPException(503, str(e))
    ranked = rank_with_suitability(
        all_candidates,
        db,
        state=body.state,
        district=body.district,
        soil_type=body.soil_type,
        water_sources=body.water_sources,
        water_availability=body.water_availability,
        irrigation_frequency=body.irrigation_frequency,
        seasonal_water_shortage=body.seasonal_water_shortage,
        growing_season=body.growing_season,
        values=values,
    )
    recs = ranked["recommendations"]
    persist_recommendation_log(
        db,
        state=body.state,
        district=body.district,
        subdistrict=body.subdistrict,
        village=body.village,
        soil_type=body.soil_type,
        water_sources=body.water_sources,
        growing_season=body.growing_season,
        values=values,
        recommendations=recs,
        is_sample_data=body.is_sample_data,
    )
    soil, fert = _soil_and_fertilizer(body.N, body.P, body.K, body.ph)
    return {
        "inputs": values,
        "location": {
            "state": body.state,
            "district": body.district,
            "subdistrict": body.subdistrict,
            "village": body.village,
        },
        "farm_conditions": {
            "soil_type": body.soil_type,
            "water_sources": body.water_sources,
            "water_availability": body.water_availability,
            "irrigation_frequency": body.irrigation_frequency,
            "seasonal_water_shortage": body.seasonal_water_shortage,
            "growing_season": body.growing_season,
        },
        "soil_source": body.soil_source,
        "weather_source": body.weather_source.model_dump(),
        "is_sample_data": body.is_sample_data,
        "recommendations": recs,
        "categories": ranked["categories"],
        "not_recommended_popular": ranked["not_recommended_popular"],
        "climate_context": ranked["climate_context"],
        "soil_analysis": soil,
        "fertilizer": fert,
        "warnings": predictor.out_of_range_warnings(values),
        "model": {"algorithm": "RandomForestClassifier", "n_classes": len(predictor.classes),
                  "test_accuracy": predictor.metrics.get("test_accuracy"), "score_note": SCORE_NOTE},
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


# --- Serve the built React app (production / single-process demo) ---------------------------
if config.FRONTEND_DIST.exists():
    dist = config.FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(dist / "index.html")
