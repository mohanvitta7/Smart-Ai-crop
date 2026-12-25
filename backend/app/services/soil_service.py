"""Soil Intelligence Service.

Combines:
1. Latest valid database SoilObservation (e.g., user-submitted Soil Health Card lab record in kg/ha).
2. Live ISRIC SoilGrids v2.0 250m global gridded soil map (ESTIMATED — pH, SOC, Total N,
   clay/sand/silt -> USDA soil texture, CEC). Gracefully reports UNAVAILABLE on urban masks.
3. Open-Meteo multi-depth volumetric soil moisture (ESTIMATED — mapped to ~30cm/60cm/100cm context).

NEVER invents missing N, P, K, or pH values. Clearly differentiates ICAR Soil Health Card
thresholds (kg/ha) from Kaggle benchmark quartiles.
"""
from datetime import datetime, timezone
import hashlib
import logging

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app import config
from app.data_quality import measurement, now_utc_iso
from app.db.models import SoilObservation
from app.services.source_registry import log_ingestion

logger = logging.getLogger(__name__)
SOILGRIDS_URL = "https://rest.isric.org/soilgrids/v2.0/properties/query"


def classify_usda_texture(clay: float | None, sand: float | None, silt: float | None) -> str | None:
    """Simplified USDA soil texture classification from clay, sand, silt percentages."""
    if clay is None or sand is None or silt is None:
        return None
    if clay >= 40:
        if silt >= 40:
            return "Silty Clay"
        if sand >= 45:
            return "Sandy Clay"
        return "Clay"
    if clay >= 27:
        if sand <= 20:
            return "Silty Clay Loam"
        if sand <= 45:
            return "Clay Loam"
        return "Sandy Clay Loam"
    if silt >= 50:
        return "Silt Loam"
    if sand >= 85:
        return "Sand"
    if sand >= 70 and clay < 15:
        return "Loamy Sand"
    if sand >= 52:
        return "Sandy Loam"
    return "Loam"


def fetch_soilgrids(lat: float, lon: float, db: Session | None = None) -> dict:
    """Fetch 250m gridded soil estimates from ISRIC SoilGrids v2.0 (no API key required)."""
    retrieved_at = now_utc_iso()
    params = {
        "lon": round(lon, 4),
        "lat": round(lat, 4),
        "property": ["phh2o", "soc", "nitrogen", "clay", "sand", "silt", "cec"],
        "depth": ["0-5cm", "5-15cm", "15-30cm"],
        "value": "mean",
    }
    try:
        r = httpx.get(SOILGRIDS_URL, params=params, timeout=config.HTTP_TIMEOUT_SECONDS)
    except httpx.HTTPError as exc:
        if db:
            log_ingestion(db, "isric-soilgrids", "failed", error_message=type(exc).__name__)
        return {
            "available": False,
            "quality_status": "UNAVAILABLE",
            "source": "ISRIC SoilGrids v2.0",
            "retrieved_at": retrieved_at,
            "message": "SoilGrids service could not be reached. Enter Soil Health Card values manually.",
        }

    if r.status_code != 200:
        if db:
            log_ingestion(db, "isric-soilgrids", "failed", http_status=r.status_code)
        return {
            "available": False,
            "quality_status": "UNAVAILABLE",
            "source": "ISRIC SoilGrids v2.0",
            "retrieved_at": retrieved_at,
            "message": f"SoilGrids returned HTTP {r.status_code}.",
        }

    data = r.json()
    layers = (data.get("properties") or {}).get("layers") or []
    values_0_30: dict[str, float | None] = {}
    depths_raw: dict[str, dict] = {}
    for layer in layers:
        name = layer.get("name")
        d_factor = float((layer.get("unit_measure") or {}).get("d_factor") or 1)
        depth_map = {}
        converted_vals = []
        for d in layer.get("depths") or []:
            raw_v = (d.get("values") or {}).get("mean")
            conv_v = round(raw_v / d_factor, 2) if isinstance(raw_v, (int, float)) else None
            depth_map[d.get("label")] = conv_v
            if conv_v is not None:
                converted_vals.append(conv_v)
        depths_raw[name] = depth_map
        values_0_30[name] = round(sum(converted_vals) / len(converted_vals), 2) if converted_vals else None

    if all(v is None for v in values_0_30.values()):
        if db:
            log_ingestion(db, "isric-soilgrids", "success", records_ingested=0, http_status=200, error_message="Urban/water mask — null values at coordinate")
        return {
            "available": False,
            "quality_status": "UNAVAILABLE",
            "source": "ISRIC SoilGrids v2.0",
            "geo_resolution": "250 m global grid",
            "retrieved_at": retrieved_at,
            "message": "SoilGrids masks this coordinate (likely urban built-up area or water body). Try a rural farm coordinate or enter a Soil Health Card lab report.",
        }

    clay, sand, silt = values_0_30.get("clay"), values_0_30.get("sand"), values_0_30.get("silt")
    texture = classify_usda_texture(clay, sand, silt)
    soc_g_kg = values_0_30.get("soc")
    soc_pct = round(soc_g_kg / 10.0, 2) if soc_g_kg is not None else None
    n_g_kg = values_0_30.get("nitrogen")

    if db:
        log_ingestion(db, "isric-soilgrids", "success", records_ingested=1, http_status=200)
        dedup = hashlib.sha256(f"soilgrids|{round(lat,3)}|{round(lon,3)}".encode()).hexdigest()[:40]
        existing = db.scalar(select(SoilObservation).where(SoilObservation.dedup_key == dedup))
        if existing is None:
            db.add(
                SoilObservation(
                    dedup_key=dedup,
                    lat=lat,
                    lon=lon,
                    lat_round=round(lat, 3),
                    lon_round=round(lon, 3),
                    unit_system="soilgrids_g_kg",
                    soil_type=texture,
                    nitrogen=n_g_kg,
                    nitrogen_unit="g/kg (total N)",
                    ph=values_0_30.get("phh2o"),
                    organic_carbon=soc_pct,
                    organic_carbon_unit="%",
                    clay_pct=clay,
                    sand_pct=sand,
                    silt_pct=silt,
                    cec_cmol_kg=values_0_30.get("cec"),
                    source="ISRIC SoilGrids v2.0 (250m global map)",
                    geo_resolution="250 m global grid (0–30 cm avg)",
                    quality_status="ESTIMATED",
                    raw_metadata={"depths": depths_raw},
                )
            )
            db.commit()

    return {
        "available": True,
        "quality_status": "ESTIMATED",
        "source": "ISRIC SoilGrids v2.0 (250m global digital soil map)",
        "geo_resolution": "250 m global grid (0–30 cm average)",
        "retrieved_at": retrieved_at,
        "soil_texture": measurement(texture, "USDA class", "ISRIC SoilGrids v2.0", "ESTIMATED", "250 m grid", retrieved_at=retrieved_at),
        "ph": measurement(values_0_30.get("phh2o"), "pH", "ISRIC SoilGrids v2.0", "ESTIMATED", "250 m grid", retrieved_at=retrieved_at),
        "organic_carbon_pct": measurement(soc_pct, "%", "ISRIC SoilGrids v2.0", "ESTIMATED", "250 m grid", retrieved_at=retrieved_at),
        "total_nitrogen_g_kg": measurement(n_g_kg, "g/kg", "ISRIC SoilGrids v2.0", "ESTIMATED", "250 m grid", retrieved_at=retrieved_at, note="Total soil N (not directly interchangeable with available N kg/ha)."),
        "available_phosphorus": measurement(None, "kg/ha", "Soil Health Card / Lab", "UNAVAILABLE", "farm plot", note="SoilGrids does not provide plant-available Phosphorus (P). Enter from a Soil Health Card."),
        "available_potassium": measurement(None, "kg/ha", "Soil Health Card / Lab", "UNAVAILABLE", "farm plot", note="SoilGrids does not provide plant-available Potassium (K). Enter from a Soil Health Card."),
        "clay_pct": clay,
        "sand_pct": sand,
        "silt_pct": silt,
        "cec_cmol_kg": values_0_30.get("cec"),
        "depths": depths_raw,
        "note": "Global gridded model estimates ONLY — always verify with a local Soil Health Card laboratory test before purchasing fertilizers.",
    }


def save_soil_observation(db: Session, payload: dict) -> dict:
    """Persist a farmer/lab Soil Health Card observation into PostgreSQL/SQLite."""
    now = datetime.now(timezone.utc)
    obs_date = payload.get("observed_at") or now.isoformat(timespec="seconds")
    dedup_raw = f"manual|{payload.get('state')}|{payload.get('district')}|{round(payload['lat'],4)}|{round(payload['lon'],4)}|{obs_date}|{payload.get('nitrogen')}|{payload.get('phosphorus')}|{payload.get('potassium')}|{payload.get('ph')}"
    dedup = hashlib.sha256(dedup_raw.encode()).hexdigest()[:40]
    existing = db.scalar(select(SoilObservation).where(SoilObservation.dedup_key == dedup))
    if existing:
        return {"id": existing.id, "duplicate": True, "quality_status": existing.quality_status}

    obs_dt = None
    if payload.get("observed_at"):
        try:
            obs_dt = datetime.fromisoformat(str(payload["observed_at"]).replace("Z", "+00:00"))
        except ValueError:
            obs_dt = None

    row = SoilObservation(
        dedup_key=dedup,
        state_name=payload.get("state"),
        district_name=payload.get("district"),
        mandal_name=payload.get("mandal"),
        village_name=payload.get("village"),
        lat=payload["lat"],
        lon=payload["lon"],
        lat_round=round(payload["lat"], 3),
        lon_round=round(payload["lon"], 3),
        unit_system=payload.get("unit_system", "lab_kg_ha"),
        soil_type=payload.get("soil_type"),
        nitrogen=payload.get("nitrogen"),
        nitrogen_unit="kg/ha" if payload.get("unit_system", "lab_kg_ha") == "lab_kg_ha" else "dataset scale",
        phosphorus=payload.get("phosphorus"),
        phosphorus_unit="kg/ha" if payload.get("unit_system", "lab_kg_ha") == "lab_kg_ha" else "dataset scale",
        potassium=payload.get("potassium"),
        potassium_unit="kg/ha" if payload.get("unit_system", "lab_kg_ha") == "lab_kg_ha" else "dataset scale",
        ph=payload.get("ph"),
        organic_carbon=payload.get("organic_carbon"),
        organic_carbon_unit="%",
        ec_ds_m=payload.get("ec_ds_m"),
        moisture_30cm_pct=payload.get("moisture_30cm_pct"),
        moisture_60cm_pct=payload.get("moisture_60cm_pct"),
        moisture_100cm_pct=payload.get("moisture_100cm_pct"),
        source=payload.get("source") or "Farmer Soil Health Card Lab Report",
        geo_resolution="farm_plot",
        quality_status=payload.get("quality_status") or "HISTORICAL",
        observed_at=obs_dt or now,
        retrieved_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "duplicate": False, "quality_status": row.quality_status}


def get_latest_soil_observation(
    db: Session,
    state: str | None = None,
    district: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> dict | None:
    q = select(SoilObservation).order_by(desc(SoilObservation.observed_at), desc(SoilObservation.retrieved_at))
    if district and state:
        q = q.where(SoilObservation.state_name == state, SoilObservation.district_name == district)
    elif lat is not None and lon is not None:
        q = q.where(
            SoilObservation.lat_round.between(round(lat, 3) - 0.05, round(lat, 3) + 0.05),
            SoilObservation.lon_round.between(round(lon, 3) - 0.05, round(lon, 3) + 0.05),
        )
    row = db.scalars(q.limit(1)).first()
    if not row:
        return None
    return {
        "id": row.id,
        "state": row.state_name,
        "district": row.district_name,
        "mandal": row.mandal_name,
        "village": row.village_name,
        "lat": row.lat,
        "lon": row.lon,
        "unit_system": row.unit_system,
        "soil_type": row.soil_type,
        "nitrogen": row.nitrogen,
        "nitrogen_unit": row.nitrogen_unit,
        "phosphorus": row.phosphorus,
        "phosphorus_unit": row.phosphorus_unit,
        "potassium": row.potassium,
        "potassium_unit": row.potassium_unit,
        "ph": row.ph,
        "organic_carbon_pct": row.organic_carbon,
        "ec_ds_m": row.ec_ds_m,
        "moisture_30cm_pct": row.moisture_30cm_pct,
        "moisture_60cm_pct": row.moisture_60cm_pct,
        "moisture_100cm_pct": row.moisture_100cm_pct,
        "clay_pct": row.clay_pct,
        "sand_pct": row.sand_pct,
        "silt_pct": row.silt_pct,
        "cec_cmol_kg": row.cec_cmol_kg,
        "source": row.source,
        "geo_resolution": row.geo_resolution,
        "quality_status": row.quality_status,
        "observed_at": row.observed_at.isoformat() if row.observed_at else None,
        "retrieved_at": row.retrieved_at.isoformat() if row.retrieved_at else None,
    }


def assess_soil_health_icar(
    n_kg_ha: float | None = None,
    p_kg_ha: float | None = None,
    k_kg_ha: float | None = None,
    ph: float | None = None,
    oc_pct: float | None = None,
    ec_ds_m: float | None = None,
    moisture_pct: float | None = None,
    soil_type: str | None = None,
) -> dict:
    """Assess soil health using verified ICAR / Soil Health Card India standard bands.

    NEVER invents missing values; explicitly labels missing measurements as UNAVAILABLE.
    """
    parameters = []
    deficiencies = []
    improvements = []

    def _rate(key: str, label: str, val: float | None, unit: str, low_max: float, high_min: float, basis: str):
        if val is None:
            parameters.append({"key": key, "label": label, "value": None, "unit": unit, "status": "unavailable", "status_label": "Unavailable", "basis": basis})
            return None
        if val < low_max:
            status, slabel = "low", "Low"
            deficiencies.append({"parameter": key, "label": label, "value": val, "unit": unit, "message": f"{label} ({val} {unit}) is LOW (< {low_max} {unit})."})
        elif val > high_min:
            status, slabel = "high", "High"
        else:
            status, slabel = "medium", "Medium / Adequate"
        parameters.append({"key": key, "label": label, "value": val, "unit": unit, "status": status, "status_label": slabel, "band": {"low_below": low_max, "high_above": high_min}, "basis": basis})
        return status

    n_st = _rate("N", "Available Nitrogen (N)", n_kg_ha, "kg/ha", 280, 560, "ICAR / Soil Health Card: Low <280, Medium 280–560, High >560 kg/ha")
    p_st = _rate("P", "Available Phosphorus (P)", p_kg_ha, "kg/ha", 10, 25, "ICAR / Soil Health Card: Low <10, Medium 10–25, High >25 kg/ha")
    k_st = _rate("K", "Available Potassium (K)", k_kg_ha, "kg/ha", 108, 280, "ICAR / Soil Health Card: Low <108, Medium 108–280, High >280 kg/ha")
    oc_st = _rate("OC", "Organic Carbon (OC)", oc_pct, "%", 0.5, 0.75, "ICAR / Soil Health Card: Low <0.5%, Medium 0.5–0.75%, High >0.75%")

    if ph is None:
        parameters.append({"key": "ph", "label": "Soil pH", "value": None, "unit": "pH", "status": "unavailable", "status_label": "Unavailable", "basis": "Normal 6.0–7.5 (ICAR)"})
    elif ph < 6.0:
        parameters.append({"key": "ph", "label": "Soil pH", "value": ph, "unit": "pH", "status": "acidic", "status_label": "Acidic", "band": {"low_below": 6.0, "high_above": 8.0}, "basis": "ICAR / TNAU soil-test bands"})
        improvements.append("Apply agricultural lime as recommended by local KVK after verifying soil buffering capacity to raise acidic pH.")
    elif ph > 8.0:
        parameters.append({"key": "ph", "label": "Soil pH", "value": ph, "unit": "pH", "status": "alkaline", "status_label": "Alkaline", "band": {"low_below": 6.0, "high_above": 8.0}, "basis": "ICAR / TNAU soil-test bands"})
        improvements.append("Apply agricultural gypsum + organic manure (FYM) and ensure drainage to reclaim alkaline/sodic soil.")
    else:
        parameters.append({"key": "ph", "label": "Soil pH", "value": ph, "unit": "pH", "status": "normal", "status_label": "Normal", "band": {"low_below": 6.0, "high_above": 8.0}, "basis": "ICAR / TNAU soil-test bands"})

    if ec_ds_m is None:
        parameters.append({"key": "EC", "label": "Electrical Conductivity (EC)", "value": None, "unit": "dS/m", "status": "unavailable", "status_label": "Unavailable", "basis": "ICAR salinity band: <1.0 Normal, 1–2 Medium, >2 Saline"})
    elif ec_ds_m > 2.0:
        parameters.append({"key": "EC", "label": "Electrical Conductivity (EC)", "value": ec_ds_m, "unit": "dS/m", "status": "high", "status_label": "Saline (High)", "basis": "ICAR salinity band"})
        improvements.append("High salinity (>2.0 dS/m) restricts water uptake. Leach soluble salts with good-quality irrigation and improve subsurface drainage.")
    elif ec_ds_m > 1.0:
        parameters.append({"key": "EC", "label": "Electrical Conductivity (EC)", "value": ec_ds_m, "unit": "dS/m", "status": "medium", "status_label": "Slightly Saline", "basis": "ICAR salinity band"})
    else:
        parameters.append({"key": "EC", "label": "Electrical Conductivity (EC)", "value": ec_ds_m, "unit": "dS/m", "status": "normal", "status_label": "Non-saline (Good)", "basis": "ICAR salinity band"})

    if n_st == "low":
        improvements.append("Low N: Incorporate green manure (Dhaincha/Sunhemp), Rhizobium/Azospirillum biofertilizers, and split neem-coated urea.")
    if p_st == "low":
        improvements.append("Low P: Apply phosphorus basally with PSB (Phosphate Solubilizing Bacteria) and rich organic compost.")
    if k_st == "low":
        improvements.append("Low K: Add potash (MOP) based on Soil Health Card test and recycle crop residues.")
    if oc_st == "low":
        improvements.append("Low Organic Carbon (<0.5%): Add 4–5 t/acre FYM, vermicompost, or mulched crop residues to boost soil moisture retention and microbes.")
    if moisture_pct is not None and moisture_pct < 18:
        improvements.append(f"Low soil moisture ({moisture_pct}%): Consider organic mulching and light irrigation before sowing.")

    available_count = sum(1 for p in parameters if p["status"] != "unavailable")
    npk_available = all(
        p["status"] != "unavailable" for p in parameters if p["key"] in ("N", "P", "K")
    )
    overall = (
        "Insufficient Data"
        if available_count < 2
        else "Needs Attention"
        if len(deficiencies) >= 2 or (ph is not None and (ph < 5.5 or ph > 8.5)) or (ec_ds_m is not None and ec_ds_m > 2.0)
        else "Moderate"
        if deficiencies or (ph is not None and (ph < 6.0 or ph > 8.0))
        else "Partial (Lab NPK Needed)"
        if not npk_available
        else "Healthy"
    )
    return {
        "overall_health": overall,
        "soil_type": soil_type or "Not specified",
        "available_parameter_count": available_count,
        "total_parameters": len(parameters),
        "parameters": parameters,
        "deficiencies": deficiencies,
        "improvements": improvements,
        "basis": "ICAR / Soil Health Card India standard laboratory bands (kg/ha, %, dS/m).",
        "data_completeness_warning": (
            None
            if available_count == len(parameters)
            else f"{len(parameters) - available_count} soil parameter(s) are UNAVAILABLE. Missing values are never fabricated — obtain a Soil Health Card lab report."
        ),
    }
