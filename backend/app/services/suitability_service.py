"""Agricultural suitability, district commercial intelligence & market viability layer.

The Random Forest model is trained ONLY on 7 numeric features (N, P, K, temperature,
humidity, ph, rainfall). It is NOT trained on Soil Type, Available Water Sources,
Growing Season, or District Commercial History.

This module combines:
1. Random Forest ML probabilities (all 22 trained classes) + verified DB regional crops
2. Soil Type & pH compatibility
3. Water Availability & Irrigation Reliability (does not assume Borewell = unlimited water)
4. Growing Season & Crop Calendar sowing/harvesting windows
5. Historical Climate & Live Weather compatibility
6. District-level Commercial Cultivation Evidence (YieldRecord)
7. Nearby Mandis & Latest Available Prices (MarketPrice)

And organizes results into:
- locally_established (A. Locally Established Commercial Crops)
- agronomic_alternatives (B. Agronomically Suitable Alternatives)
- market_opportunities (C. Market Opportunities)
- not_recommended_popular (Why certain popular/high-ML crops were not recommended)
"""
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import Crop, CropCalendar, CropVariety, District, MarketPrice, RecommendationLog, State, YieldRecord
from app.services import weather_service

SEASON_MAP = {
    "Kharif (June – October)": "Kharif",
    "Rabi (November – February)": "Rabi",
    "Summer (March – May)": "Zaid",
}

SEASON_SOWING_HARVEST = {
    "Kharif": ("June – July", "September – October"),
    "Rabi": ("November – December", "February – March"),
    "Zaid": ("March – April", "May – June"),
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


def _evaluate_water(
    crop: Crop | None,
    water_sources: list[str],
    water_availability: str | None = None,
    irrigation_frequency: str | None = None,
    seasonal_water_shortage: bool = False,
) -> dict:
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

    # Do NOT assume Borewell = unlimited water when scarcity/shortage is reported
    water_constrained = (
        seasonal_water_shortage
        or water_availability in ("Scarce / Uncertain", "Seasonal (Kharif/Rabi only)")
        or irrigation_frequency == "Life-saving / Limited"
    )

    if has_assured and not water_constrained:
        return {
            "status": "High",
            "score_pct": 95.0 if need == "high" else 100.0,
            "note": f"Assured irrigation ({', '.join(water_sources)}) supports this {need}-water-demand crop.",
        }

    if has_assured and water_constrained:
        if need == "high":
            return {
                "status": "Low",
                "score_pct": 35.0,
                "note": f"High water demand; even with {', '.join(water_sources)}, reported water scarcity/shortage makes this crop risky.",
            }
        if need == "medium":
            return {
                "status": "Moderate",
                "score_pct": 72.0,
                "note": f"Moderate water demand; schedule irrigation carefully due to seasonal water constraints.",
            }
        return {
            "status": "High",
            "score_pct": 95.0,
            "note": f"Low water requirement fits constrained irrigation ({', '.join(water_sources)}).",
        }

    if has_supplemental:
        if need == "low":
            return {
                "status": "High",
                "score_pct": 95.0,
                "note": f"Low water requirement fits supplemental irrigation ({', '.join(water_sources)}).",
            }
        if need == "medium" and not water_constrained:
            return {
                "status": "High",
                "score_pct": 85.0,
                "note": f"Supplemental irrigation ({', '.join(water_sources)}) meets moderate water demand.",
            }
        return {
            "status": "Moderate" if need == "medium" else "Low",
            "score_pct": 60.0 if need == "medium" else 35.0,
            "note": f"{need.title()} water demand; {', '.join(water_sources)} may face stress during peak growth.",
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
            "score_pct": 25.0,
            "note": f"Perennial crop (not a single-season {growing_season} crop).",
        }, False
    return {
        "status": "Low",
        "score_pct": 20.0,
        "note": f"Not typically sown in {growing_season}; suitable seasons: {', '.join(seasons)}.",
    }, False


def _evaluate_climate(crop: Crop | None, temp_c: float | None, seasonal_climate: dict) -> dict:
    ref_temp = seasonal_climate.get("avg_temp_c") if seasonal_climate.get("available") else temp_c
    if not crop or ref_temp is None:
        return {
            "status": "Neutral",
            "score_pct": 70.0,
            "note": "Historical climate data unavailable; using entered/current weather only.",
        }
    if crop.temp_min_c <= ref_temp <= crop.temp_max_c:
        kind = "historical seasonal average" if seasonal_climate.get("available") else "current/entered"
        return {
            "status": "High",
            "score_pct": 95.0,
            "note": f"Temperature ({ref_temp}°C {kind}) fits {crop.display_name} ({crop.temp_min_c}–{crop.temp_max_c}°C).",
        }
    return {
        "status": "Moderate",
        "score_pct": 55.0,
        "note": f"Temperature ({ref_temp}°C) is outside ideal {crop.temp_min_c}–{crop.temp_max_c}°C range.",
    }


def _lookup_market_info(db: Session | None, commodity: str | None, state: str | None, district: str | None) -> dict:
    if db is None or not commodity:
        return {"available": False, "nearby_markets": [], "latest_price_inr_qtl": None, "arrival_date": None, "scope": None}
    q_dist = None
    if district and state:
        q_dist = db.scalars(
            select(MarketPrice)
            .where(
                MarketPrice.state_name.ilike(state),
                MarketPrice.district_name.ilike(district),
                MarketPrice.commodity.ilike(f"%{commodity}%"),
                MarketPrice.modal_price_inr > 0,
            )
            .order_by(desc(MarketPrice.arrival_date))
            .limit(5)
        ).all()
    rows = q_dist or []
    scope = "district" if rows else None
    if not rows and state:
        rows = db.scalars(
            select(MarketPrice)
            .where(
                MarketPrice.state_name.ilike(state),
                MarketPrice.commodity.ilike(f"%{commodity}%"),
                MarketPrice.modal_price_inr > 0,
            )
            .order_by(desc(MarketPrice.arrival_date))
            .limit(5)
        ).all()
        scope = "state" if rows else None
    if not rows:
        return {"available": False, "nearby_markets": [], "latest_price_inr_qtl": None, "arrival_date": None, "scope": None}
    markets = list(dict.fromkeys(r.market_name for r in rows if r.market_name))[:3]
    latest = rows[0]
    return {
        "available": True,
        "nearby_markets": markets,
        "latest_price_inr_qtl": round(float(latest.modal_price_inr), 2),
        "arrival_date": latest.arrival_date.isoformat() if latest.arrival_date else None,
        "scope": scope,
    }


def rank_with_suitability(
    all_ml_candidates: list[dict],
    db: Session | None,
    *,
    state: str | None = None,
    district: str | None = None,
    soil_type: str | None = None,
    water_sources: list[str] | None = None,
    water_availability: str | None = None,
    irrigation_frequency: str | None = None,
    seasonal_water_shortage: bool = False,
    growing_season: str | None = None,
    values: dict[str, float] | None = None,
) -> dict:
    """Evaluate all ML + DB regional crops across agronomic, climate, commercial, and market dimensions."""
    crops_by_slug: dict[str, Crop] = {}
    yields_by_slug: dict[str, list[YieldRecord]] = {}
    varieties_by_crop: dict[int, list[str]] = {}
    calendars_by_crop: dict[int, list[CropCalendar]] = {}

    if db is not None:
        for c in db.scalars(select(Crop)).all():
            crops_by_slug[c.slug.lower()] = c
        for v in db.scalars(select(CropVariety)).all():
            varieties_by_crop.setdefault(v.crop_id, []).append(v.variety_name)
        for cal in db.scalars(select(CropCalendar)).all():
            calendars_by_crop.setdefault(cal.crop_id, []).append(cal)
        if state:
            for yr in db.scalars(select(YieldRecord).where(YieldRecord.state_name.ilike(state))).all():
                yields_by_slug.setdefault(yr.crop_slug.lower(), []).append(yr)

    # Check stored historical climate (DB-only, never calls blocked APIs)
    seasonal_climate: dict = {"available": False}
    climate_profile: dict = {"available": False, "message": "Historical climate data is currently unavailable for this location.", "months": []}
    if db is not None and state and district:
        dist_obj = db.scalar(
            select(District).join(State).where(State.name.ilike(state), District.name.ilike(district))
        )
        if dist_obj and dist_obj.lat is not None and dist_obj.lon is not None:
            climate_profile = weather_service.fetch_historical_climate_normals(dist_obj.lat, dist_obj.lon, db)
            mapped_s = SEASON_MAP.get(growing_season or "", "Kharif")
            seasonal_climate = weather_service.seasonal_climate_summary(climate_profile, mapped_s)

    st_lower = (state or "").lower()
    is_ap = "andhra" in st_lower
    is_ts = "telangana" in st_lower
    water_list = water_sources or []
    mapped_season = SEASON_MAP.get(growing_season or "", "Kharif")
    sow_period, harvest_period = SEASON_SOWING_HARVEST.get(mapped_season, ("June – July", "September – October"))

    ml_map = {item["crop"].lower(): item for item in all_ml_candidates}
    all_slugs = list(dict.fromkeys(list(ml_map.keys()) + list(crops_by_slug.keys())))

    evaluated: list[dict] = []
    not_recommended: list[dict] = []

    for slug in all_slugs:
        crop = crops_by_slug.get(slug)
        ml_item = ml_map.get(slug)
        ml_pct = float(ml_item["score_percent"]) if ml_item else None
        display_name = crop.display_name if crop else slug.title()

        soil_compat = _evaluate_soil(crop, soil_type)
        water_compat = _evaluate_water(
            crop, water_list, water_availability, irrigation_frequency, seasonal_water_shortage
        )
        season_compat, season_ok = _evaluate_season(crop, growing_season)
        climate_compat = _evaluate_climate(crop, (values or {}).get("temperature"), seasonal_climate)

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

        # District & State cultivation evidence
        yr_list = yields_by_slug.get(slug, [])
        dist_yr = next((y for y in yr_list if district and y.district_name and y.district_name.lower() == district.lower()), None)
        state_yr = next((y for y in yr_list if y.district_name is None), None) or (yr_list[0] if yr_list else None)
        if dist_yr:
            commercial_importance = f"Major Commercial Crop in {district}"
            cultivation_evidence = (
                f"Documented in {district} ({dist_yr.season} {dist_yr.year}): benchmark yield "
                f"{dist_yr.yield_qtl_per_acre} qtl/acre ({dist_yr.source})."
            )
            evidence_score = 100.0
            is_locally_established = True
        elif state_yr:
            commercial_importance = f"Established in {state}"
            cultivation_evidence = (
                f"State/regional benchmark ({state_yr.district_name or state}, {state_yr.season} {state_yr.year}): "
                f"{state_yr.yield_qtl_per_acre} qtl/acre ({state_yr.source})."
            )
            evidence_score = 72.0
            is_locally_established = False
        else:
            commercial_importance = "Minor / Unverified Locally"
            cultivation_evidence = f"No district-level commercial cultivation record stored for {district or state or 'this region'}."
            evidence_score = 25.0
            is_locally_established = False

        # Market price lookup
        market_info = _lookup_market_info(db, crop.agmarknet_commodity if crop else display_name, state, district)
        market_score = 90.0 if (market_info["available"] and market_info["scope"] == "district") else (70.0 if market_info["available"] else 30.0)

        # Transparently separated scores
        agronomic_pct = round(
            0.30 * season_compat["score_pct"]
            + 0.25 * soil_compat["score_pct"]
            + 0.25 * water_compat["score_pct"]
            + 0.20 * climate_compat["score_pct"],
            1,
        )
        commercial_pct = round(0.60 * evidence_score + 0.40 * market_score, 1)

        ml_component = min(100.0, (ml_pct * 1.4 if ml_pct < 70 else ml_pct)) if ml_pct is not None else agronomic_pct * 0.75
        overall_raw = (
            0.25 * ml_component
            + 0.45 * agronomic_pct
            + 0.30 * commercial_pct
        )
        if not regional_ok:
            overall_raw *= 0.40
        if not season_ok:
            overall_raw *= 0.65
        if not climate_profile.get("available"):
            # Disclose slightly reduced confidence when historical climate is missing
            overall_raw *= 0.94

        overall_pct = round(min(100.0, max(0.0, overall_raw)), 1)

        reasons: list[str] = []
        if dist_yr:
            reasons.append(f"documented commercial crop in {district}")
        if ml_pct is not None:
            reasons.append(f"ML confidence {ml_pct}% from NPK/pH/weather")
        if season_ok and growing_season:
            reasons.append(f"fits {growing_season}")
        if soil_compat["status"] == "High" and soil_type:
            reasons.append(f"suits {soil_type}")
        if water_compat["status"] == "High" and water_list:
            reasons.append(f"matches {', '.join(water_list)}")
        recommendation_reason = "; ".join(reasons).capitalize() + "." if reasons else f"Evaluated for {display_name}."

        duration_str = f"{crop.duration_min_days}–{crop.duration_max_days} days" if crop else "Seasonal"
        data_sources = [s for s in [
            crop.source_reference if crop else None,
            dist_yr.source if dist_yr else (state_yr.source if state_yr else None),
            "AGMARKNET / data.gov.in" if market_info["available"] else None,
            climate_profile.get("source") if climate_profile.get("available") else None,
        ] if s]

        card = {
            "rank": 0,
            "crop": slug,
            "display_name": display_name,
            "score": round((ml_pct or 0.0) / 100.0, 4),
            "score_percent": ml_pct if ml_pct is not None else agronomic_pct,
            "ml_confidence_pct": ml_pct,
            "agronomic_suitability_pct": agronomic_pct,
            "commercial_viability_pct": commercial_pct,
            "suitability_score_pct": overall_pct,
            "overall_confidence_pct": overall_pct,
            "local_commercial_importance": commercial_importance,
            "cultivation_evidence": cultivation_evidence,
            "is_locally_established": is_locally_established,
            "soil_compatibility": soil_compat,
            "water_compatibility": water_compat,
            "season_compatibility": season_compat,
            "climate_compatibility": climate_compat,
            "sowing_period": sow_period,
            "harvest_period": harvest_period,
            "crop_duration": duration_str,
            "varieties": varieties_by_crop.get(crop.id, [])[:3] if crop else [],
            "market_info": market_info,
            "recommendation_reason": recommendation_reason,
            "limitations": limitations,
            "data_sources": data_sources,
            "explanation": ml_item["explanation"] if ml_item else {"summary": cultivation_evidence, "fit": []},
            "_regional_ok": regional_ok,
            "_season_ok": season_ok,
            "_short_dur": crop.fits_4_month_window if crop else True,
        }

        if not regional_ok or not season_ok or water_compat["status"] == "Low":
            if (ml_pct and ml_pct >= 5.0) or dist_yr or slug in ("rice", "cotton", "maize", "muskmelon", "jute", "apple"):
                not_recommended.append({
                    "crop": display_name,
                    "ml_confidence_pct": ml_pct,
                    "reasons": limitations or ["Lower suitability for selected season, water, or region."],
                })
        evaluated.append(card)

    # Sort overall eligible candidates
    evaluated.sort(
        key=lambda c: (
            1 if c["_regional_ok"] else 0,
            1 if c["_season_ok"] else 0,
            1 if c["is_locally_established"] else 0,
            1 if c["_short_dur"] else 0,
            c["suitability_score_pct"],
        ),
        reverse=True,
    )

    # Build the 3 organized categories
    eligible = [c for c in evaluated if c["_regional_ok"] and c["_season_ok"] and c["water_compatibility"]["status"] != "Low"]

    locally_established = [c for c in eligible if c["is_locally_established"]][:3]
    used_slugs = {c["crop"] for c in locally_established}

    agronomic_alternatives = [
        c for c in sorted(eligible, key=lambda x: x["agronomic_suitability_pct"], reverse=True)
        if c["crop"] not in used_slugs
    ][:3]
    used_slugs.update(c["crop"] for c in agronomic_alternatives)

    market_opportunities = [
        c for c in sorted(eligible, key=lambda x: (1 if x["market_info"]["available"] else 0, x["commercial_viability_pct"]), reverse=True)
        if c["market_info"]["available"] and c["crop"] not in used_slugs
    ][:3]

    # Top 3 overall for backward-compatible `recommendations` array
    top3 = (locally_established + agronomic_alternatives + eligible)[:3]
    # Dedupe preserving order
    seen_top = set()
    dedup_top3 = []
    for c in top3:
        if c["crop"] not in seen_top:
            seen_top.add(c["crop"])
            dedup_top3.append(c)
    dedup_top3 = dedup_top3[:3]

    for idx, rec in enumerate(dedup_top3, start=1):
        rec["rank"] = idx

    # Strip internal sort keys
    for group in (dedup_top3, locally_established, agronomic_alternatives, market_opportunities):
        for item in group:
            item.pop("_regional_ok", None)
            item.pop("_season_ok", None)
            item.pop("_short_dur", None)

    return {
        "recommendations": dedup_top3,
        "categories": {
            "locally_established": locally_established,
            "agronomic_alternatives": agronomic_alternatives,
            "market_opportunities": market_opportunities,
        },
        "not_recommended_popular": not_recommended[:5],
        "climate_context": {
            "historical_available": climate_profile.get("available", False),
            "source": climate_profile.get("source"),
            "period": climate_profile.get("period"),
            "geo_resolution": climate_profile.get("geo_resolution"),
            "message": climate_profile.get("message"),
        },
    }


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
                    "ml_confidence_pct": r.get("ml_confidence_pct"),
                    "agronomic_suitability_pct": r.get("agronomic_suitability_pct"),
                    "commercial_viability_pct": r.get("commercial_viability_pct"),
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
