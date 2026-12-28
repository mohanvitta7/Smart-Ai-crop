"""Idempotent database seeder for geography, monitoring stations, crops, calendars, and yields."""
from datetime import datetime, timezone
import json
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import districts as districts_mod
from app.db.crop_knowledge import CROP_CATALOG, HISTORICAL_YIELDS
from app.db.models import (
    Crop,
    CropCalendar,
    CropVariety,
    District,
    FertilizerSchedule,
    MonitoringStation,
    State,
    YieldRecord,
)
from app.db.session import SessionLocal, init_db

logger = logging.getLogger(__name__)
PRIORITY_STATES = {"Andhra Pradesh", "Telangana"}


def seed_geography(db: Session) -> dict:
    geo = districts_mod._geography()
    state_count = 0
    district_count = 0
    station_count = 0

    for s in geo["states"]:
        existing_state = db.scalar(select(State).where(State.lgd_code == s["code"]))
        if existing_state is None:
            existing_state = State(
                lgd_code=s["code"],
                name=s["name"],
                state_type=s["type"],
                country="India",
                is_priority_region=s["name"] in PRIORITY_STATES,
                source="LGD (lgdirectory.gov.in)",
            )
            db.add(existing_state)
            db.flush()
            state_count += 1
        else:
            existing_state.is_priority_region = s["name"] in PRIORITY_STATES

        for d in s["districts"]:
            lat, lon = districts_mod._coordinates(s["name"], d["name"])
            existing_dist = db.scalar(select(District).where(District.lgd_code == d["code"]))
            if existing_dist is None:
                existing_dist = District(
                    lgd_code=d["code"],
                    state_id=existing_state.id,
                    name=d["name"],
                    lat=lat,
                    lon=lon,
                    coord_source="District HQ (verified)" if lat is not None else None,
                    coord_quality="HISTORICAL" if lat is not None else "UNAVAILABLE",
                    source="LGD (lgdirectory.gov.in)",
                )
                db.add(existing_dist)
                db.flush()
                district_count += 1
            elif lat is not None and (existing_dist.lat is None or existing_dist.lon is None):
                existing_dist.lat = lat
                existing_dist.lon = lon
                existing_dist.coord_source = "District HQ (verified)"
                existing_dist.coord_quality = "HISTORICAL"

            # Register a virtual Open-Meteo grid reference node for every AP/TS district
            if s["name"] in PRIORITY_STATES and lat is not None and lon is not None:
                code = f"OM-{d['code']}"
                st_exists = db.scalar(
                    select(MonitoringStation).where(
                        MonitoringStation.provider == "open-meteo",
                        MonitoringStation.station_code == code,
                    )
                )
                if st_exists is None:
                    db.add(
                        MonitoringStation(
                            station_code=code,
                            name=f"{d['name']} Open-Meteo Grid Node",
                            provider="open-meteo",
                            station_type="grid_node",
                            state_name=s["name"],
                            district_name=d["name"],
                            lat=lat,
                            lon=lon,
                            quality_status="ESTIMATED",
                            metadata_json={"note": "Model-based gridded weather & soil-moisture reference point (not a physical ground AWS)."},
                            last_seen_at=datetime.now(timezone.utc),
                        )
                    )
                    station_count += 1

    db.commit()
    return {"states_added": state_count, "districts_added": district_count, "stations_added": station_count}


def seed_crops(db: Session) -> dict:
    crops_added = 0
    for item in CROP_CATALOG:
        crop = db.scalar(select(Crop).where(Crop.slug == item["slug"]))
        if crop is None:
            crop = Crop(
                slug=item["slug"],
                display_name=item["display_name"],
                scientific_name=item.get("scientific_name"),
                category=item["category"],
                in_ml_model=bool(item.get("in_ml_model", False)),
                duration_min_days=item["duration_min_days"],
                duration_max_days=item["duration_max_days"],
                fits_4_month_window=bool(item["fits_4_month_window"]),
                exclusion_reason=item.get("exclusion_reason"),
                seasons_json=item.get("seasons", []),
                ap_suitable=bool(item.get("ap_suitable", True)),
                ts_suitable=bool(item.get("ts_suitable", True)),
                preferred_soil_types_json=item.get("preferred_soil_types", []),
                ph_min=item["ph_min"],
                ph_max=item["ph_max"],
                temp_min_c=item["temp_min_c"],
                temp_max_c=item["temp_max_c"],
                rainfall_min_mm_season=item["rainfall_min_mm_season"],
                rainfall_max_mm_season=item["rainfall_max_mm_season"],
                water_need_level=item["water_need_level"],
                n_req_kg_acre=item.get("n_req_kg_acre"),
                p_req_kg_acre=item.get("p_req_kg_acre"),
                k_req_kg_acre=item.get("k_req_kg_acre"),
                seed_rate_kg_acre=item.get("seed_rate_kg_acre"),
                estimated_cost_inr_acre=item.get("estimated_cost_inr_acre"),
                base_yield_qtl_acre_min=item.get("base_yield_qtl_acre_min"),
                base_yield_qtl_acre_max=item.get("base_yield_qtl_acre_max"),
                agmarknet_commodity=item.get("agmarknet_commodity"),
                kc_stages_json=item.get("kc_stages"),
                source_reference=item["source_reference"],
            )
            db.add(crop)
            db.flush()
            crops_added += 1
        elif crop.source_reference != item["source_reference"]:
            crop.source_reference = item["source_reference"]

        for v in item.get("varieties", []):
            exists = db.scalar(
                select(CropVariety).where(
                    CropVariety.crop_id == crop.id,
                    CropVariety.variety_name == v["variety_name"],
                )
            )
            if exists is None:
                db.add(CropVariety(crop_id=crop.id, **v))

        for cal in item.get("calendars", []):
            exists = db.scalar(
                select(CropCalendar).where(
                    CropCalendar.crop_id == crop.id,
                    CropCalendar.month_number == cal["month_number"],
                )
            )
            if exists is None:
                db.add(
                    CropCalendar(
                        crop_id=crop.id,
                        month_number=cal["month_number"],
                        stage_name=cal["stage_name"],
                        title=cal["title"],
                        tasks_json=cal["tasks"],
                        irrigation_note=cal["irrigation_note"],
                        nutrient_note=cal["nutrient_note"],
                        monitoring_note=cal["monitoring_note"],
                        source_reference=cal["source_reference"],
                    )
                )

        for fert in item.get("fertilizers", []):
            exists = db.scalar(
                select(FertilizerSchedule).where(
                    FertilizerSchedule.crop_id == crop.id,
                    FertilizerSchedule.growth_stage == fert["growth_stage"],
                )
            )
            if exists is None:
                db.add(
                    FertilizerSchedule(
                        crop_id=crop.id,
                        growth_stage=fert["growth_stage"],
                        timing_days=fert["timing_days"],
                        n_share_pct=fert["n_share_pct"],
                        p_share_pct=fert["p_share_pct"],
                        k_share_pct=fert["k_share_pct"],
                        guidance=fert["guidance"],
                        organic_alternatives_json=fert.get("organic_alternatives", []),
                        source_reference=item["source_reference"],
                    )
                )

    yields_added = 0
    for yr in HISTORICAL_YIELDS:
        exists = db.scalar(
            select(YieldRecord).where(
                YieldRecord.state_name == yr["state_name"],
                YieldRecord.district_name == yr["district_name"],
                YieldRecord.crop_slug == yr["crop_slug"],
                YieldRecord.season == yr["season"],
                YieldRecord.year == yr["year"],
            )
        )
        if exists is None:
            db.add(YieldRecord(**yr))
            yields_added += 1

    db.commit()
    return {"crops_added": crops_added, "yield_records_added": yields_added}


def seed_all() -> dict:
    init_db()
    with SessionLocal() as db:
        g = seed_geography(db)
        c = seed_crops(db)
    logger.info("Database seeded: %s %s", g, c)
    return {**g, **c}


def seed_if_empty() -> dict:
    """Only seed on a fresh/empty database; never overwrite or reseed an existing production DB."""
    init_db()
    with SessionLocal() as db:
        has_states = (db.scalar(select(func.count(State.id))) or 0) > 0
        has_crops = (db.scalar(select(func.count(Crop.id))) or 0) > 0
    if has_states and has_crops:
        logger.info("Existing database detected; skipping startup seed.")
        return {"skipped": True}
    return seed_all()


if __name__ == "__main__":
    print(json.dumps(seed_all(), indent=2))
