"""Agricultural suitability filtering & scoring layer alongside Random Forest ML predictions.

The Random Forest model is trained ONLY on 7 numeric features (N, P, K, temperature,
humidity, ph, rainfall). It is NOT trained on Soil Type, Available Water Sources, or
Growing Season. This module applies transparent agronomic compatibility rules using
verified Crop metadata from the database and combines them with ML confidence without
ever misrepresenting ML vote share as agronomic suitability.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Crop, RecommendationLog

SEASON_MAP = {
    "Kharif (June – October)": "Kharif",
    "Rabi (November – February)": "Rabi",
    "Summer (March – May)": "Zaid",
}

SOIL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Black Soil": ("black", "black cotton", "black loam", "deep loam"),
    "Red Soil": ("red", "red loam", "red sandy loam", "red shallow"),
    "Sandy Soil": ("sandy", "sandy loam", "light alluvial", "light loam"),
    "Sandy Loam": ("sandy loam", "red sandy loam", "light loam", "loam"),
    "Clay Soil": ("clay", "clay loam", "black cotton"),
    "Alluvial Soil": ("alluvial", "coastal alluvial", "light alluvial"),
    "Laterite Soil": ("laterite", "red", "red loam", "forest loam", "red shallow"),
    "Mixed Soil": ("loam", "red", "black", "alluvial"),
}

ASSURED_WATER = {"Canal Irrigation", "River / Lift Irrigation", "Borewell"}
SUPPLEMENTAL_WATER = {"Open Well", "Farm Pond / Tank", "Other"}


def _compat_label(score_pct: float) -> str:
    if score_pct >= 80:
        return "High"
    if score_pct >= 55:
        return "Moderate"
    return "Low"


def _evaluate_soil(crop: Crop | None, soil_type: str | None) -> dict:
    if not soil_type or soil_type == "Other / Don't Know":
        return {
            "status": "Neutral",
            "score_pct": 70.0,
            "note": "Soil type not specified; verify local soil texture compatibility before sowing.",
        }
    if not crop or not crop.preferred_soil_types_json:
        return {
            "status": "Moderate",
            "score_pct": 65.0,
            "note": f"Selected {soil_type}; general loam/drained soils are typically preferred.",
        }

    preferred = [s.lower() for s in crop.preferred_soil_types_json]
    keywords = SOIL_KEYWORDS.get(soil_type, ())
    if any(kw in p or p in kw for p in preferred for kw in keywords[:2]):
        return {
            "status": "High",
            "score_pct": 100.0,
            "note": f"{soil_type} aligns well with {crop.display_name}'s preferred soils ({', '.join(crop.preferred_soil_types_json)}).",
        }
    if any(kw in p or p in kw for p in preferred for kw in keywords):
        return {
            "status": "Moderate",
            "score_pct": 75.0,
            "note": f"{soil_type} is moderately suitable; preferred soils: {', '.join(crop.preferred_soil_types_json)}.",
        }
    return {
        "status": "Low",
        "score_pct": 30.0,
        "note": f"{soil_type} is less suitable for {crop.display_name} (prefers {', '.join(crop.preferred_soil_types_json)}).",
    }


def _evaluate_water(crop: Crop | None, water_sources: list[str]) -> dict:
    need = (crop.water_need_level if crop else "medium").lower()
    if not water_sources:
        return {
            "status": "Neutral",
            "score_pct": 70.0,
            "note": f"Crop water need is {need}; no water source specified.",
        }

    has_assured = any(w in ASSURED_WATER for w in water_sources) or len([w for w in water_sources if w != "Rainwater Only"]) >= 2
    has_supplemental = any(w in SUPPLEMENTAL_WATER for w in water_sources)
    rain_only = set(water_sources) == {"Rainwater Only"}

    if has_assured:
        return {
            "status": "High",
            "score_pct": 95.0 if need == "high" else 100.0,
            "note": f"Assured irrigation ({', '.join(water_sources)}) supports this {need}-water-demand crop.",
        }
    if has_supplemental:
        if need == "low":
            return {
                "status": "High",
                "score_pct": 95.0,
                "note": f"Low water requirement fits supplemental irrigation ({', '.join(water_sources)}).",
            }
        if need == "medium":
            return {
                "status": "High",
                "score_pct": 85.0,
                "note": f"Supplemental irrigation ({', '.join(water_sources)}) meets moderate water demand.",
            }
        return {
            "status": "Moderate",
            "score_pct": 55.0,
            "note": f"High water demand; {', '.join(water_sources)} may require careful scheduling during peak growth.",
        }
    if rain_only:
        if need == "low":
            return {
                "status": "High",
                "score_pct": 95.0,
                "note": "Low water requirement makes it well suited for Rainwater Only cultivation.",
            }
        if need == "medium":
            return {
                "status": "Moderate",
                "score_pct": 55.0,
                "note": "Moderate water demand; Rainwater Only carries risk during prolonged dry spells.",
            }
        return {
            "status": "Low",
            "score_pct": 20.0,
            "note": "High water requirement; Rainwater Only is insufficient without supplemental irrigation.",
        }
    return {
        "status": "Moderate",
        "score_pct": 70.0,
        "note": f"Water need is {need} with selected source(s): {', '.join(water_sources)}.",
    }


def _evaluate_season(crop: Crop | None, growing_season: str | None) -> tuple[dict, bool]:
    if not growing_season:
        return {
            "status": "Neutral",
            "score_pct": 75.0,
            "note": "Growing season not specified.",
        }, True

    mapped = SEASON_MAP.get(growing_season, growing_season)
    if not crop or not crop.seasons_json:
        return {
            "status": "Moderate",
            "score_pct": 65.0,
            "note": f"Selected {growing_season}; verify local sowing calendar.",
        }, True

    seasons = crop.seasons_json
    if mapped in seasons or "Year-round" in seasons:
        return {
            "status": "High",
            "score_pct": 100.0,
            "note": f"Recommended for {growing_season} (crop seasons: {', '.join(seasons)}).",
        }, True
    if "Perennial" in seasons:
        return {
            "status": "Low",
            "score_pct": 30.0,
            "note": f"Perennial crop (not a single-season {growing_season} crop).",
        }, False
    return {
        "status": "Low",
        "score_pct": 20.0,
        "note": f"Not typically sown in {growing_season}; suitable seasons: {', '.join(seasons)}.",
    }, False


def rank_with_suitability(
    all_ml_candidates: list[dict],
    db: Session | None,
    *,
    state: str | None = None,
    soil_type: str | None = None,
    water_sources: list[str] | None = None,
    growing_season: str | None = None,
) -> list[dict]:
    """Re-rank all 22 ML crops using Soil Type, Water Sources, Growing Season, and regional suitability."""
    crops_by_slug: dict[str, Crop] = {}
    if db is not None:
        for c in db.scalars(select(Crop)).all():
            crops_by_slug[c.slug.lower()] = c

    st_lower = (state or "").lower()
    is_ap = "andhra" in st_lower
    is_ts = "telangana" in st_lower
    water_list = water_sources or []

    scored: list[tuple[tuple, dict]] = []
    for item in all_ml_candidates:
        slug = item["crop"].lower()
        crop = crops_by_slug.get(slug)
        ml_pct = float(item["score_percent"])

        soil_compat = _evaluate_soil(crop, soil_type)
        water_compat = _evaluate_water(crop, water_list)
        season_compat, season_ok = _evaluate_season(crop, growing_season)

        regional_ok = True
        limitations: list[str] = []
        if crop is not None:
            if is_ap and not crop.ap_suitable:
                regional_ok = False
                limitations.append(f"Not commercially cultivated in Andhra Pradesh ({crop.source_reference}).")
            elif is_ts and not crop.ts_suitable:
                regional_ok = False
                limitations.append(f"Not commercially cultivated in Telangana ({crop.source_reference}).")
            if not crop.fits_4_month_window:
                limitations.append(
                    crop.exclusion_reason
                    or f"Long-duration/perennial crop ({crop.duration_min_days}–{crop.duration_max_days} days, exceeds 120-day window)."
                )

        if soil_compat["status"] == "Low":
            limitations.append(soil_compat["note"])
        if water_compat["status"] == "Low":
            limitations.append(water_compat["note"])
        if not season_ok:
            limitations.append(season_compat["note"])

        # Normalize ML confidence softly so agronomically compatible crops with solid ML signal beat mismatched classes
        ml_component = min(100.0, ml_pct * 1.4 if ml_pct < 70 else ml_pct)
        suitability_raw = (
            0.35 * ml_component
            + 0.25 * season_compat["score_pct"]
            + 0.20 * soil_compat["score_pct"]
            + 0.20 * water_compat["score_pct"]
        )
        if not regional_ok:
            suitability_raw *= 0.45
        if crop is not None and not crop.fits_4_month_window:
            suitability_raw *= 0.85

        suitability_pct = round(min(100.0, max(0.0, suitability_raw)), 1)

        reasons: list[str] = [
            f"ML confidence {ml_pct}% from NPK, pH, and weather inputs",
        ]
        if season_ok and growing_season:
            reasons.append(f"fits {growing_season}")
        if soil_compat["status"] == "High" and soil_type:
            reasons.append(f"suits {soil_type}")
        if water_compat["status"] == "High" and water_list:
            reasons.append(f"matches available water ({', '.join(water_list)})")
        if regional_ok and state and crop is not None:
            reasons.append(f"cultivated in {state}")
        recommendation_reason = "; ".join(reasons) + "."

        enriched = dict(item)
        enriched["ml_confidence_pct"] = ml_pct
        enriched["suitability_score_pct"] = suitability_pct
        enriched["soil_compatibility"] = soil_compat
        enriched["water_compatibility"] = water_compat
        enriched["season_compatibility"] = season_compat
        enriched["recommendation_reason"] = recommendation_reason
        enriched["limitations"] = limitations

        is_short_duration = crop.fits_4_month_window if crop is not None else True
        sort_key = (
            1 if regional_ok else 0,
            1 if season_ok else 0,
            1 if is_short_duration else 0,
            suitability_pct,
            ml_pct,
        )
        scored.append((sort_key, enriched))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    top3 = [pair[1] for pair in scored[:3]]
    for idx, rec in enumerate(top3, start=1):
        rec["rank"] = idx
    return top3


def persist_recommendation_log(
    db: Session | None,
    *,
    state: str | None,
    district: str | None,
    subdistrict: str | None,
    village: str | None,
    soil_type: str | None,
    water_sources: list[str],
    growing_season: str | None,
    values: dict[str, float],
    recommendations: list[dict],
    is_sample_data: bool,
) -> None:
    if db is None:
        return
    try:
        entry = RecommendationLog(
            state_name=state,
            district_name=district,
            subdistrict_name=subdistrict,
            village_name=village,
            soil_type=soil_type,
            water_sources_json=water_sources,
            growing_season=growing_season,
            n_val=values["N"],
            p_val=values["P"],
            k_val=values["K"],
            ph_val=values["ph"],
            temperature_c=values["temperature"],
            humidity_pct=values["humidity"],
            rainfall_mm=values["rainfall"],
            top_crop=recommendations[0]["crop"] if recommendations else None,
            recommendations_json=[
                {
                    "rank": r["rank"],
                    "crop": r["crop"],
                    "ml_confidence_pct": r.get("ml_confidence_pct", r["score_percent"]),
                    "suitability_score_pct": r.get("suitability_score_pct", r["score_percent"]),
                }
                for r in recommendations
            ],
            is_sample_data=is_sample_data,
        )
        db.add(entry)
        db.commit()
    except Exception:
        db.rollback()
