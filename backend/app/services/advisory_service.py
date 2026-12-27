"""Integrated Advisory Services:
1. Crop-specific Stage-wise Fertilizer & Organic Recommendations
2. ET0-driven Irrigation Management
3. Environmental Crop Disease-Risk Monitoring (NOT confirmed diagnosis)
4. Regional Yield Prediction (with transparent uncertainty range)
"""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Crop, CropVariety, FertilizerSchedule, YieldRecord


# ---------------------------------------------------------------------------
# 1. Stage-wise Fertilizer Recommendations (ANGRAU / PJTSAU / ICAR)
# ---------------------------------------------------------------------------
def build_fertilizer_plan(
    db: Session,
    crop_slug: str,
    area_acres: float = 1.0,
    n_kg_ha: float | None = None,
    p_kg_ha: float | None = None,
    k_kg_ha: float | None = None,
    ph: float | None = None,
    oc_pct: float | None = None,
    growth_stage_month: int | None = None,
) -> dict:
    crop = db.scalar(select(Crop).where(Crop.slug == crop_slug))
    if not crop:
        raise LookupError(f"Unknown crop '{crop_slug}'.")

    # Adjust recommended dosage ONLY when real Soil Health Card kg/ha values are provided
    def _factor(val: float | None, low: float, high: float) -> tuple[float, str]:
        if val is None:
            return 1.0, "standard baseline (no lab kg/ha supplied)"
        if val < low:
            return 1.15, "low in soil (+15% guidance, verify with KVK)"
        if val > high:
            return 0.80, "high in soil (-20% savings)"
        return 1.0, "medium / adequate in soil"

    nf, n_note = _factor(n_kg_ha, 280, 560)
    pf, p_note = _factor(p_kg_ha, 10, 25)
    kf, k_note = _factor(k_kg_ha, 108, 280)

    n_total = round((crop.n_req_kg_acre or 0) * nf * area_acres, 1) if crop.n_req_kg_acre else None
    p_total = round((crop.p_req_kg_acre or 0) * pf * area_acres, 1) if crop.p_req_kg_acre else None
    k_total = round((crop.k_req_kg_acre or 0) * kf * area_acres, 1) if crop.k_req_kg_acre else None

    schedules = db.scalars(
        select(FertilizerSchedule).where(FertilizerSchedule.crop_id == crop.id)
    ).all()

    stages = []
    for s in schedules:
        stages.append({
            "growth_stage": s.growth_stage,
            "timing_days": s.timing_days,
            "n_kg": round(n_total * (s.n_share_pct / 100.0), 1) if n_total is not None else None,
            "p_kg": round(p_total * (s.p_share_pct / 100.0), 1) if p_total is not None else None,
            "k_kg": round(k_total * (s.k_share_pct / 100.0), 1) if k_total is not None else None,
            "guidance": s.guidance,
            "organic_alternatives": s.organic_alternatives_json or [],
            "source_reference": s.source_reference,
        })

    soil_notes = []
    if ph is not None and ph < 6.0:
        soil_notes.append(f"Acidic soil (pH {ph}): Phosphorus fixation risk is high; discuss agricultural lime application with your KVK before basal NPK.")
    elif ph is not None and ph > 8.0:
        soil_notes.append(f"Alkaline soil (pH {ph}): Micronutrients (Zn, Fe) become less available; consider ZnSO4/gypsum and organic matter.")
    if oc_pct is not None and oc_pct < 0.5:
        soil_notes.append(f"Low Organic Carbon ({oc_pct}%): Prioritize FYM/vermicompost to improve fertilizer efficiency.")

    # Reference Govt of India / IFFCO MRP bag cost estimates (for planning only)
    # Urea: 45 kg bag @ Rs 266.50 (46% N -> ~20.7 kg N/bag)
    # DAP: 50 kg bag @ Rs 1350 (46% P2O5, 18% N -> ~23 kg P2O5/bag)
    # MOP: 50 kg bag @ Rs 1700 (60% K2O -> ~30 kg K2O/bag)
    dap_bags = round((p_total or 0) / 23.0, 2) if p_total else 0.0
    n_from_dap = dap_bags * 9.0
    urea_bags = round(max(0.0, (n_total or 0) - n_from_dap) / 20.7, 2) if n_total else 0.0
    mop_bags = round((k_total or 0) / 30.0, 2) if k_total else 0.0
    est_cost_inr = round(urea_bags * 266.5 + dap_bags * 1350.0 + mop_bags * 1700.0, 2)

    return {
        "crop_slug": crop.slug,
        "crop_name": crop.display_name,
        "area_acres": area_acres,
        "basis": "ANGRAU / PJTSAU / ICAR baseline nutrient guide adjusted for Soil Health Card kg/ha bands" if any(x is not None for x in (n_kg_ha, p_kg_ha, k_kg_ha)) else "ANGRAU / PJTSAU standard baseline per acre (lab kg/ha not supplied)",
        "quality_status": "ESTIMATED",
        "nutrient_totals_kg": {
            "N": {"value": n_total, "note": n_note},
            "P2O5": {"value": p_total, "note": p_note},
            "K2O": {"value": k_total, "note": k_note},
        },
        "estimated_bags_and_cost": {
            "urea_45kg_bags": urea_bags,
            "dap_50kg_bags": dap_bags,
            "mop_50kg_bags": mop_bags,
            "estimated_total_inr": est_cost_inr,
            "note": "Reference estimate using standard Indian Govt/IFFCO MRP bag rates (Urea ₹266.50, DAP ₹1,350, MOP ₹1,700).",
        },
        "stages": stages,
        "soil_condition_notes": soil_notes,
        "active_month": growth_stage_month,
        "disclaimer": "Validate final fertilizer quantities with your local Agriculture Officer / Rythu Bharosa Kendra / Rythu Vedika and a verified Soil Health Card lab report.",
    }


# ---------------------------------------------------------------------------
# 2. ET0-driven Irrigation Management Service
# ---------------------------------------------------------------------------
def build_irrigation_advice(
    db: Session,
    crop_slug: str,
    month_number: int = 1,
    soil_moisture_pct: float | None = None,
    moisture_source: str = "ESTIMATED (Open-Meteo model grid)",
    et0_mm_day: float | None = None,
    temp_c: float | None = None,
    humidity_pct: float | None = None,
    next_7d_rain_mm: float | None = None,
) -> dict:
    crop = db.scalar(select(Crop).where(Crop.slug == crop_slug))
    if not crop:
        raise LookupError(f"Unknown crop '{crop_slug}'.")

    m_key = str(max(1, min(4, month_number)))
    kc = float((crop.kc_stages_json or {}).get(m_key, 0.8))
    et0 = et0_mm_day if (et0_mm_day is not None and et0_mm_day > 0) else (
        5.5 if (temp_c is not None and temp_c >= 35) else 4.2 if (temp_c is not None and temp_c >= 27) else 3.2
    )
    et0_status = "ESTIMATED (Open-Meteo FAO-56 ET0)" if et0_mm_day is not None else "ESTIMATED (temperature proxy)"
    crop_et_day = round(et0 * kc, 2)
    weekly_need_mm = round(crop_et_day * 7, 1)
    rain_7d = next_7d_rain_mm or 0.0
    effective_rain_mm = round(rain_7d * 0.75, 1)
    net_irrigation_7d_mm = round(max(0.0, weekly_need_mm - effective_rain_mm), 1)
    # 1 mm over 1 acre = 4,046.86 liters
    net_liters_per_acre_7d = int(round(net_irrigation_7d_mm * 4046.86))

    alerts = []
    if rain_7d >= weekly_need_mm * 0.8 and rain_7d >= 15:
        action = "DEFER_IRRIGATION"
        summary = f"Expected 7-day rain ({rain_7d} mm) covers most crop demand ({weekly_need_mm} mm). Defer irrigation and monitor drainage."
    elif soil_moisture_pct is not None and soil_moisture_pct < 16:
        action = "IRRIGATE_SOON"
        summary = f"Low root-zone moisture ({soil_moisture_pct}%). Water stress risk — schedule irrigation immediately."
        alerts.append({"severity": "HIGH", "message": f"Water stress alert: soil moisture ({soil_moisture_pct}%) is critically low."})
    elif soil_moisture_pct is not None and soil_moisture_pct > 38 and crop.water_need_level != "high":
        action = "HOLD_EXCESS_MOISTURE"
        summary = f"Soil moisture is high ({soil_moisture_pct}%). Hold irrigation to avoid root rot and aeration loss."
    elif month_number == 4:
        action = "REDUCE_PRE_HARVEST"
        summary = "Month 4 (maturity/harvest): taper off irrigation 7–12 days before harvest for uniform ripening."
    elif net_irrigation_7d_mm > 20:
        action = "IRRIGATE_SCHEDULED"
        summary = f"Irrigate ~{net_irrigation_7d_mm} mm/acre over the next 7 days (split into 1–2 sessions)."
    else:
        action = "LIGHT_SUPPLEMENTAL"
        summary = f"Light supplemental irrigation (~{net_irrigation_7d_mm} mm/acre) if topsoil feels dry at 5–10 cm depth."

    if temp_c is not None and temp_c >= 38:
        alerts.append({"severity": "MODERATE", "message": "High heat: irrigate early morning (5–8 AM) or evening to cut evaporation loss."})

    return {
        "crop_slug": crop.slug,
        "crop_name": crop.display_name,
        "growth_month": month_number,
        "kc_coefficient": kc,
        "et0_mm_day": et0,
        "et0_source": et0_status,
        "crop_water_demand_mm_day": crop_et_day,
        "weekly_crop_demand_mm": weekly_need_mm,
        "forecast_7d_rain_mm": rain_7d,
        "effective_rain_mm": effective_rain_mm,
        "net_irrigation_7d_mm": net_irrigation_7d_mm,
        "estimated_liters_per_acre_7d": net_liters_per_acre_7d,
        "soil_moisture_pct": soil_moisture_pct,
        "soil_moisture_source": moisture_source,
        "action": action,
        "summary": summary,
        "alerts": alerts,
        "quality_status": "ESTIMATED",
        "note": "Irrigation quantities are FAO-56 model ESTIMATES — always verify actual field moisture by hand-feel or tensiometer before irrigating.",
    }


# ---------------------------------------------------------------------------
# 3. Validated Environmental Crop Disease-Risk Rules (NOT a Diagnosis)
# ---------------------------------------------------------------------------
DISEASE_RULES: dict[str, list[dict]] = {
    "rice": [
        {"name": "Rice Blast (Magnaporthe oryzae)", "months": [2, 3], "temp": (20, 29), "rh_min": 80, "rain_min": 5, "symptoms": "Diamond/spindle-shaped gray lesions with brown borders on leaves and neck rot.", "prevention": "Avoid excess nitrogen, maintain proper spacing, choose blast-resistant varieties (e.g., RNR-15048), consult KVK for targeted fungicide if lesions spread."},
        {"name": "Bacterial Leaf Blight (BLB)", "months": [2, 3], "temp": (25, 34), "rh_min": 75, "rain_min": 15, "symptoms": "Yellow-to-white wavy lesions starting from leaf tips moving downward.", "prevention": "Drain standing water temporarily, split urea properly, avoid clipping seedlings during transplanting."},
        {"name": "Brown Planthopper (BPH) / Hopperburn Risk", "months": [2, 3], "temp": (25, 32), "rh_min": 78, "rain_min": 0, "symptoms": "Circular patches of drying yellow-brown plants ('hopperburn') with insects clustering at tiller base.", "prevention": "Create 20–30 cm alleyways for airflow, practice AWD water management, avoid indiscriminate early sprays that kill spiders."},
    ],
    "maize": [
        {"name": "Turcicum Leaf Blight", "months": [2, 3], "temp": (18, 28), "rh_min": 75, "rain_min": 10, "symptoms": "Long cigar-shaped gray-green to tan lesions on lower leaves moving upward.", "prevention": "Rotate crops, remove infected debris, use resistant hybrids (DHM-117), consult KVK if >10% leaf area affected."},
        {"name": "Fall Armyworm (FAW) Risk", "months": [1, 2], "temp": (22, 35), "rh_min": 40, "rain_min": 0, "symptoms": "Ragged windowpane leaf damage and sawdust-like frass inside plant whorls.", "prevention": "Scout whorls weekly, install pheromone traps (4/acre), apply neem-based bio-control or KVK-advised IPM early."},
    ],
    "groundnut": [
        {"name": "Tikka Leaf Spot (Early & Late)", "months": [2, 3], "temp": (24, 32), "rh_min": 75, "rain_min": 10, "symptoms": "Dark brown to black circular spots with yellow halo on lower leaflets.", "prevention": "Crop rotation with cereals, intercrop with pigeonpea/pearl millet, remove volunteer groundnut plants."},
        {"name": "Groundnut Rust", "months": [3, 4], "temp": (20, 30), "rh_min": 75, "rain_min": 5, "symptoms": "Orange-red pustules on lower leaf surfaces causing premature leaf drop.", "prevention": "Use tolerant varieties (Kadiri Lepakshi), timely sowing, avoid excess late irrigation."},
    ],
    "mungbean": [
        {"name": "Yellow Mosaic Virus (YMV) Vector Risk", "months": [1, 2], "temp": (25, 38), "rh_min": 40, "rain_min": 0, "symptoms": "Bright yellow mottled patches on young leaves, stunted plants, shriveled pods.", "prevention": "Grow YMV-tolerant varieties (LGG-460, WGG-42), yellow sticky traps for whiteflies, rogue out infected plants early."},
        {"name": "Powdery Mildew", "months": [2, 3], "temp": (18, 30), "rh_min": 60, "rain_min": 0, "symptoms": "White dusty powder covering upper leaf surfaces and pods.", "prevention": "Avoid overly dense canopy and consult KVK for sulfur-based protection if spreading."},
    ],
    "blackgram": [
        {"name": "Yellow Mosaic Virus (YMV) Vector Risk", "months": [1, 2], "temp": (25, 37), "rh_min": 40, "rain_min": 0, "symptoms": "Scattered yellow specks coalescing to bright yellow mosaic on leaves.", "prevention": "Grow tolerant varieties (LBG-752, TBG-104), manage whitefly vectors early."},
        {"name": "Powdery Mildew", "months": [3], "temp": (18, 29), "rh_min": 60, "rain_min": 0, "symptoms": "White powdery coating on leaves/stems during cool dry-humid swings.", "prevention": "Ensure airflow, remove infected residue after harvest."},
    ],
    "chickpea": [
        {"name": "Fusarium Wilt", "months": [1, 2], "temp": (20, 30), "rh_min": 30, "rain_min": 0, "symptoms": "Sudden drooping and yellowing of leaves with dark brown vascular discoloration in roots.", "prevention": "Use wilt-resistant JG-11 / NBeG-3, Trichoderma seed treatment, 3-year crop rotation."},
        {"name": "Pod Borer (Helicoverpa)", "months": [2, 3], "temp": (18, 32), "rh_min": 35, "rain_min": 0, "symptoms": "Round feeding holes in pods and frass near flowers.", "prevention": "Install bird perches (10/acre) and pheromone traps, spray NSKE 5% at early egg/larval stage."},
    ],
    "soybean": [
        {"name": "Soybean Rust", "months": [2, 3], "temp": (18, 29), "rh_min": 80, "rain_min": 10, "symptoms": "Reddish-brown tiny pustules on lower leaf undersides causing premature defoliation.", "prevention": "Monitor lower canopy closely in wet spells; use resistant varieties (Basara)."},
    ],
    "watermelon": [
        {"name": "Downy Mildew", "months": [2, 3], "temp": (18, 28), "rh_min": 78, "rain_min": 5, "symptoms": "Angular yellow spots on upper leaves with purplish-gray fuzz underneath.", "prevention": "Use drip irrigation (keep foliage dry), wide spacing, resistant Arka Manik."},
        {"name": "Powdery Mildew", "months": [2, 3, 4], "temp": (22, 34), "rh_min": 50, "rain_min": 0, "symptoms": "White flour-like patches on older leaves reducing fruit sweetness.", "prevention": "Ensure airflow and avoid excessive nitrogen."},
    ],
    "muskmelon": [
        {"name": "Downy / Powdery Mildew", "months": [2, 3], "temp": (18, 32), "rh_min": 65, "rain_min": 0, "symptoms": "Yellow angular lesions or white powdery leaf patches.", "prevention": "Avoid overhead irrigation and remove senescent leaves."},
    ],
}


def assess_disease_risk(
    crop_slug: str,
    growth_month: int = 2,
    temp_c: float | None = None,
    humidity_pct: float | None = None,
    recent_or_forecast_rain_mm: float | None = None,
) -> dict:
    rules = DISEASE_RULES.get(crop_slug, [
        {"name": "General Fungal / Leaf Spot Risk", "months": [2, 3], "temp": (20, 34), "rh_min": 75, "rain_min": 10, "symptoms": "Spots, blights, or wilting on foliage during humid/wet weather.", "prevention": "Maintain airflow, avoid waterlogging, practice crop rotation."},
    ])
    t = temp_c if temp_c is not None else 27.0
    rh = humidity_pct if humidity_pct is not None else 65.0
    rain = recent_or_forecast_rain_mm or 0.0

    results = []
    for r in rules:
        score = 0
        if growth_month in r["months"]:
            score += 2
        if r["temp"][0] <= t <= r["temp"][1]:
            score += 2
        if rh >= r["rh_min"]:
            score += 2
        if rain >= r["rain_min"] and r["rain_min"] > 0:
            score += 1
        level = "HIGH" if score >= 5 else "MODERATE" if score >= 3 else "LOW"
        results.append({
            "disease_or_pest": r["name"],
            "risk_level": level,
            "score": score,
            "max_score": 7 if r["rain_min"] > 0 else 6,
            "symptoms_to_monitor": r["symptoms"],
            "preventive_actions": r["prevention"],
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return {
        "crop_slug": crop_slug,
        "growth_month": growth_month,
        "inputs_used": {"temperature_c": temp_c, "humidity_pct": humidity_pct, "rainfall_mm": recent_or_forecast_rain_mm},
        "quality_status": "ESTIMATED",
        "risks": results,
        "disclaimer": "Weather-based ENVIRONMENTAL RISK screening ONLY — NOT a confirmed disease diagnosis. Inspect leaves closely or consult your local Krishi Vigyan Kendra / agricultural officer.",
    }


# ---------------------------------------------------------------------------
# 4. Transparent Regional Yield Prediction Service
# ---------------------------------------------------------------------------
def predict_yield(
    db: Session,
    crop_slug: str,
    state: str,
    district: str | None = None,
    season: str = "Kharif",
    area_acres: float = 1.0,
    ph: float | None = None,
    irrigation_assured: bool = True,
    soil_health_status: str = "Moderate",
    sowing_date: date | None = None,
) -> dict:
    crop = db.scalar(select(Crop).where(Crop.slug == crop_slug))
    if not crop:
        raise LookupError(f"Unknown crop '{crop_slug}'.")

    # Prefer district historical yield -> state historical yield -> crop base benchmark
    yr = None
    if district:
        yr = db.scalar(
            select(YieldRecord).where(
                YieldRecord.state_name == state,
                YieldRecord.district_name == district,
                YieldRecord.crop_slug == crop_slug,
                YieldRecord.season == season,
            )
        )
    if yr is None:
        yr = db.scalar(
            select(YieldRecord).where(
                YieldRecord.state_name == state,
                YieldRecord.crop_slug == crop_slug,
            )
        )

    if yr is not None:
        base_mid = yr.yield_qtl_per_acre
        basis_source = f"{yr.source} ({yr.district_name or yr.state_name}, {yr.season} {yr.year})"
        quality = "HISTORICAL"
    elif crop.base_yield_qtl_acre_min is not None and crop.base_yield_qtl_acre_max is not None:
        base_mid = (crop.base_yield_qtl_acre_min + crop.base_yield_qtl_acre_max) / 2.0
        basis_source = f"{crop.source_reference} (statewide benchmark range)"
        quality = "ESTIMATED"
    else:
        return {
            "crop_slug": crop_slug,
            "available": False,
            "quality_status": "UNAVAILABLE",
            "message": "No verified regional yield benchmark available for this crop.",
        }

    multiplier = 1.0
    factors = []
    if ph is not None:
        if crop.ph_min <= ph <= crop.ph_max:
            multiplier *= 1.03
            factors.append("Optimal soil pH (+3%)")
        else:
            multiplier *= 0.88
            factors.append("Suboptimal soil pH (-12%)")
    if soil_health_status == "Healthy":
        multiplier *= 1.05
        factors.append("Healthy soil rating (+5%)")
    elif soil_health_status == "Needs Attention":
        multiplier *= 0.88
        factors.append("Nutrient deficiencies flagged (-12%)")
    if not irrigation_assured and crop.water_need_level in ("high", "medium"):
        multiplier *= 0.80
        factors.append("Rainfed only for water-demanding crop (-20%)")

    expected = round(base_mid * multiplier, 2)
    low = round(expected * 0.82, 2)
    high = round(expected * 1.15, 2)
    sow = sowing_date or date.today()
    return {
        "available": True,
        "crop_slug": crop.slug,
        "crop_name": crop.display_name,
        "area_acres": area_acres,
        "estimated_yield_qtl_per_acre": {"min": low, "expected": expected, "max": high},
        "estimated_total_production_qtl": {
            "min": round(low * area_acres, 2),
            "expected": round(expected * area_acres, 2),
            "max": round(high * area_acres, 2),
        },
        "expected_harvest_window": f"{(sow + timedelta(days=crop.duration_min_days)).isoformat()} to {(sow + timedelta(days=crop.duration_max_days)).isoformat()}",
        "adjustments_applied": factors,
        "basis_source": basis_source,
        "quality_status": quality,
        "uncertainty_note": "Yield estimates carry roughly -18% / +15% uncertainty due to weather extremes, pest pressure, and management practices. Not a guaranteed harvest.",
    }
