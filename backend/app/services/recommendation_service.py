"""Hybrid Crop Recommendation Engine (ML + Verified AP/TS Agricultural Rules).

STRICT 4-MONTH WINDOW:
Only crops/varieties whose verified duration fits <= 120 days are returned as
recommended crops when `strict_4_month=True` (default).
Long-duration and perennial crops are transparently returned in `excluded_crops`
with their exact duration and factual exclusion reason.

NEVER silently invents missing soil N/P/K or pH values.
"""
from datetime import date, timedelta

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.db.models import Crop, CropVariety
from app.ml.predictor import FEATURES, CropPredictor

SOWING_WINDOWS = {
    "Kharif": ("June – July", "September – October"),
    "Rabi": ("October – December", "February – April"),
    "Zaid": ("February – March", "May – June"),
}

_xgb_bundle: dict | None = None


def _load_xgb():
    global _xgb_bundle
    if _xgb_bundle is None and config.XGB_MODEL_PATH.exists():
        _xgb_bundle = joblib.load(config.XGB_MODEL_PATH)
    return _xgb_bundle


def _ml_probabilities(
    predictor: CropPredictor,
    model_choice: str,
    features_dict: dict[str, float],
) -> tuple[dict[str, float], str]:
    X = pd.DataFrame([[features_dict[f] for f in FEATURES]], columns=FEATURES)
    if model_choice == "xgboost":
        bundle = _load_xgb()
        if bundle is not None:
            probs = bundle["model"].predict_proba(X)[0]
            classes = bundle["label_encoder"].inverse_transform(np.arange(len(probs)))
            return {str(c): float(p) for c, p in zip(classes, probs)}, "XGBClassifier"
    if predictor.ready:
        probs = predictor.model.predict_proba(X)[0]
        return {str(c): float(p) for c, p in zip(predictor.classes, probs)}, "RandomForestClassifier"
    return {}, "RulesOnly"


def _soil_compatibility(
    crop: Crop,
    soil_type: str | None,
    ph: float | None,
    moisture_pct: float | None,
) -> tuple[float, list[str]]:
    score = 0.0
    notes: list[str] = []
    weights = 0.0

    # pH compatibility
    if ph is not None:
        weights += 0.50
        if crop.ph_min <= ph <= crop.ph_max:
            score += 0.50
            notes.append(f"pH {ph} fits optimal range ({crop.ph_min}–{crop.ph_max}).")
        else:
            dist = min(abs(ph - crop.ph_min), abs(ph - crop.ph_max))
            part = max(0.0, 0.50 * (1.0 - dist / 2.0))
            score += part
            notes.append(f"pH {ph} is outside optimal ({crop.ph_min}–{crop.ph_max}); correction advised.")

    # Soil type compatibility
    if soil_type:
        weights += 0.30
        pref = [s.lower() for s in (crop.preferred_soil_types_json or [])]
        st_l = soil_type.lower()
        if any(st_l in p or p in st_l for p in pref):
            score += 0.30
            notes.append(f"{soil_type} soil matches preferred types.")
        elif "loam" in st_l and any("loam" in p for p in pref):
            score += 0.22
            notes.append(f"{soil_type} is reasonably compatible with {crop.display_name}.")
        else:
            score += 0.08
            notes.append(f"{soil_type} is suboptimal; preferred: {', '.join(crop.preferred_soil_types_json)}.")

    # Soil moisture compatibility (root zone)
    if moisture_pct is not None:
        weights += 0.20
        need = crop.water_need_level
        if (need == "high" and moisture_pct >= 28) or (need == "medium" and 18 <= moisture_pct <= 40) or (need == "low" and moisture_pct <= 32):
            score += 0.20
            notes.append(f"Root-zone soil moisture ({moisture_pct}%) aligns with {need} water demand.")
        else:
            score += 0.10
            notes.append(f"Soil moisture ({moisture_pct}%) differs from ideal {need}-water demand; manage irrigation.")

    if weights == 0:
        return 50.0, ["Soil inputs unavailable — compatibility defaulted to neutral 50%."]
    return round((score / weights) * 100.0, 1), notes


def _weather_compatibility(
    crop: Crop,
    temp_c: float | None,
    humidity_pct: float | None,
    seasonal_rain_mm: float | None,
    season: str,
) -> tuple[float, list[str]]:
    score = 0.0
    weights = 0.0
    notes: list[str] = []

    if temp_c is not None:
        weights += 0.45
        if crop.temp_min_c <= temp_c <= crop.temp_max_c:
            score += 0.45
            notes.append(f"Temperature {temp_c}°C is ideal ({crop.temp_min_c}–{crop.temp_max_c}°C).")
        else:
            dist = min(abs(temp_c - crop.temp_min_c), abs(temp_c - crop.temp_max_c))
            score += max(0.0, 0.45 * (1.0 - dist / 12.0))
            notes.append(f"Temperature {temp_c}°C is outside optimal ({crop.temp_min_c}–{crop.temp_max_c}°C).")

    if seasonal_rain_mm is not None:
        weights += 0.35
        rlo, rhi = crop.rainfall_min_mm_season, crop.rainfall_max_mm_season
        if rlo <= seasonal_rain_mm <= rhi:
            score += 0.35
            notes.append(f"Seasonal rainfall ({seasonal_rain_mm} mm) matches 4-month demand ({rlo}–{rhi} mm).")
        elif seasonal_rain_mm < rlo:
            deficit_ratio = max(0.0, seasonal_rain_mm / max(rlo, 1))
            score += 0.35 * deficit_ratio * 0.75
            notes.append(f"Rainfall ({seasonal_rain_mm} mm) below need ({rlo} mm); supplemental irrigation required.")
        else:
            score += 0.20
            notes.append(f"Rainfall ({seasonal_rain_mm} mm) exceeds optimal ({rhi} mm); ensure drainage.")

    weights += 0.20
    if season in (crop.seasons_json or []):
        score += 0.20
        notes.append(f"Recommended for {season} season.")
    else:
        score += 0.03
        notes.append(f"Best grown in {', '.join(crop.seasons_json or [])}, not typically {season}.")

    if humidity_pct is not None and humidity_pct > 88 and crop.category == "pulse":
        notes.append("High humidity (>88%) increases foliar fungal disease risk for pulses.")

    return round((score / weights) * 100.0, 1), notes


def recommend_hybrid(
    db: Session,
    predictor: CropPredictor,
    *,
    state: str,
    district: str | None = None,
    season: str = "Kharif",
    soil_type: str | None = None,
    ph: float | None = None,
    nitrogen_dataset_scale: float | None = None,
    phosphorus_dataset_scale: float | None = None,
    potassium_dataset_scale: float | None = None,
    temperature_c: float | None = None,
    humidity_pct: float | None = None,
    seasonal_rainfall_mm: float | None = None,
    soil_moisture_pct: float | None = None,
    sowing_date: date | None = None,
    strict_4_month: bool = True,
    ml_model: str = "random_forest",
) -> dict:
    """Rank TOP 3 suitable crops using Hybrid ML + AP/TS Agricultural Rules."""
    crops = db.scalars(select(Crop).order_by(Crop.display_name)).all()
    missing_inputs: list[str] = []
    if ph is None:
        missing_inputs.append("Soil pH")
    if soil_type is None:
        missing_inputs.append("Soil type")
    if nitrogen_dataset_scale is None or phosphorus_dataset_scale is None or potassium_dataset_scale is None:
        missing_inputs.append("Complete N/P/K (Kaggle scale) — ML score skipped or blended from rules only")
    if temperature_c is None:
        missing_inputs.append("Temperature")
    if humidity_pct is None:
        missing_inputs.append("Humidity")
    if seasonal_rainfall_mm is None:
        missing_inputs.append("Seasonal rainfall (4-month historical or entered)")

    ml_available = all(
        v is not None
        for v in (nitrogen_dataset_scale, phosphorus_dataset_scale, potassium_dataset_scale, temperature_c, humidity_pct, ph, seasonal_rainfall_mm)
    )
    ml_probs: dict[str, float] = {}
    ml_engine_used = "RulesOnly (missing complete 7 ML features)"
    if ml_available:
        # Kaggle rainfall column is ~20–300 mm; clamp politely ONLY for ML feature input and record note
        ml_rain = min(300.0, max(20.0, float(seasonal_rainfall_mm)))
        ml_probs, ml_engine_used = _ml_probabilities(
            predictor,
            ml_model,
            {
                "N": float(nitrogen_dataset_scale),
                "P": float(phosphorus_dataset_scale),
                "K": float(potassium_dataset_scale),
                "temperature": float(temperature_c),
                "humidity": float(humidity_pct),
                "ph": float(ph),
                "rainfall": ml_rain,
            },
        )

    eligible: list[dict] = []
    excluded: list[dict] = []

    st_lower = (state or "").lower()
    is_ap = "andhra" in st_lower
    is_ts = "telangana" in st_lower

    sow_start = sowing_date or date.today()
    sow_label, harv_label = SOWING_WINDOWS.get(season, ("June – July", "September – October"))

    for crop in crops:
        if strict_4_month and not crop.fits_4_month_window:
            excluded.append({
                "slug": crop.slug,
                "crop": crop.display_name,
                "duration_days": f"{crop.duration_min_days}–{crop.duration_max_days}",
                "reason": crop.exclusion_reason or "Duration exceeds the strict 120-day (4-month) cultivation window.",
                "ml_vote_share_pct": round(ml_probs.get(crop.slug, 0.0) * 100, 1) if ml_available else None,
            })
            continue

        if is_ap and not crop.ap_suitable:
            excluded.append({
                "slug": crop.slug,
                "crop": crop.display_name,
                "duration_days": f"{crop.duration_min_days}–{crop.duration_max_days}",
                "reason": f"Not typically recommended for Andhra Pradesh agro-climatic conditions ({crop.source_reference}).",
                "ml_vote_share_pct": round(ml_probs.get(crop.slug, 0.0) * 100, 1) if ml_available else None,
            })
            continue
        if is_ts and not crop.ts_suitable:
            excluded.append({
                "slug": crop.slug,
                "crop": crop.display_name,
                "duration_days": f"{crop.duration_min_days}–{crop.duration_max_days}",
                "reason": f"Not typically recommended for Telangana agro-climatic conditions ({crop.source_reference}).",
                "ml_vote_share_pct": round(ml_probs.get(crop.slug, 0.0) * 100, 1) if ml_available else None,
            })
            continue

        soil_score, soil_notes = _soil_compatibility(crop, soil_type, ph, soil_moisture_pct)
        weather_score, weather_notes = _weather_compatibility(crop, temperature_c, humidity_pct, seasonal_rainfall_mm, season)
        season_bonus = 100.0 if season in (crop.seasons_json or []) else 30.0
        duration_score = 100.0 if crop.duration_max_days <= 120 else 60.0

        # Blend agronomic score (always grounded in real AP/TS rules) with ML vote share when available
        rule_score = 0.35 * soil_score + 0.35 * weather_score + 0.20 * season_bonus + 0.10 * duration_score
        if ml_available and crop.in_ml_model:
            ml_score_pct = ml_probs.get(crop.slug, 0.0) * 100.0
            suitability = round(0.70 * rule_score + 0.30 * ml_score_pct, 1)
        elif ml_available:
            # Regional non-ML crop (e.g. Groundnut, Soybean, Sunflower, Sesame)
            suitability = round(rule_score * 0.96, 1)
            ml_score_pct = None
        else:
            suitability = round(rule_score, 1)
            ml_score_pct = None

        varieties = db.scalars(
            select(CropVariety).where(CropVariety.crop_id == crop.id, CropVariety.fits_4_month_window.is_(True))
        ).all()
        rec_var = varieties[0] if varieties else None

        exp_harv_start = sow_start + timedelta(days=crop.duration_min_days)
        exp_harv_end = sow_start + timedelta(days=crop.duration_max_days)

        eligible.append({
            "slug": crop.slug,
            "crop": crop.display_name,
            "scientific_name": crop.scientific_name,
            "category": crop.category,
            "source_type": "Hybrid (ML + Agronomic Rules)" if (ml_available and crop.in_ml_model) else "Verified AP/TS Agronomic Rules",
            "suitability_score": suitability,
            "soil_compatibility_score": soil_score,
            "weather_compatibility_score": weather_score,
            "ml_vote_share_pct": round(ml_score_pct, 1) if ml_score_pct is not None else None,
            "growing_duration_days": f"{crop.duration_min_days}–{crop.duration_max_days} days",
            "duration_min_days": crop.duration_min_days,
            "duration_max_days": crop.duration_max_days,
            "fits_4_month_window": crop.fits_4_month_window,
            "water_need_level": crop.water_need_level,
            "recommended_variety": {
                "name": rec_var.variety_name,
                "duration_days": rec_var.duration_days,
                "traits": rec_var.traits,
                "yield_range_qtl_acre": [rec_var.yield_qtl_per_acre_min, rec_var.yield_qtl_per_acre_max],
                "source": rec_var.source_reference,
            } if rec_var else None,
            "sowing_period": sow_label if sowing_date is None else sow_start.isoformat(),
            "expected_harvest_period": f"{exp_harv_start.isoformat()} to {exp_harv_end.isoformat()}" if sowing_date else harv_label,
            "soil_notes": soil_notes,
            "weather_notes": weather_notes,
            "estimated_cost_inr_acre": crop.estimated_cost_inr_acre,
            "base_yield_qtl_acre": [crop.base_yield_qtl_acre_min, crop.base_yield_qtl_acre_max],
            "agmarknet_commodity": crop.agmarknet_commodity,
            "source_reference": crop.source_reference,
        })

    eligible.sort(key=lambda x: x["suitability_score"], reverse=True)
    top3 = [{**item, "rank": idx + 1} for idx, item in enumerate(eligible[:3])]

    # Compute transparent confidence indicator
    if len(missing_inputs) == 0:
        confidence = "HIGH"
    elif len(missing_inputs) <= 2:
        confidence = "MODERATE"
    else:
        confidence = "LOW"

    limitations = [
        "ML probabilities come from the generic Kaggle benchmark (not AP/TS field trials); agronomic rules carry 70% weight.",
        "Only verified <= 120-day crops/varieties are recommended when strict 4-month mode is active.",
    ]
    if missing_inputs:
        limitations.append("Missing inputs (not silently fabricated): " + ", ".join(missing_inputs) + ".")
    if ml_available and seasonal_rainfall_mm is not None and seasonal_rainfall_mm > 300:
        limitations.append(
            f"Seasonal rainfall ({seasonal_rainfall_mm} mm) exceeds the Kaggle dataset's rainfall max (~299 mm); "
            "ML input was clamped to 300 mm while agronomic rules used the full seasonal rainfall."
        )

    return {
        "location": {"state": state, "district": district},
        "season": season,
        "strict_4_month": strict_4_month,
        "ml_engine": ml_engine_used,
        "confidence": confidence,
        "missing_inputs": missing_inputs,
        "recommendations": top3,
        "all_eligible_count": len(eligible),
        "excluded_crops": excluded,
        "data_quality_limitations": limitations,
    }
