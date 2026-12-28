"""Relational database schema for SmartCrop AI.

Every measurement table records: value, unit, source, observed_at, retrieved_at,
geo_resolution, and quality_status (LIVE | DELAYED | HISTORICAL | ESTIMATED | UNAVAILABLE | AUTH_REQUIRED).
Designed for both PostgreSQL+PostGIS (production via migrations/001_postgis_schema.sql) and SQLite (dev/test).
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Geographical Hierarchy: State -> District -> Mandal -> Village
# ---------------------------------------------------------------------------
class State(Base):
    __tablename__ = "states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lgd_code: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    state_type: Mapped[str] = mapped_column(String(30), default="state", nullable=False)
    country: Mapped[str] = mapped_column(String(60), default="India", nullable=False)
    is_priority_region: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str] = mapped_column(String(120), default="LGD (lgdirectory.gov.in)")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    districts: Mapped[list["District"]] = relationship(back_populates="state", cascade="all, delete-orphan")


class District(Base):
    __tablename__ = "districts"
    __table_args__ = (UniqueConstraint("state_id", "name", name="uq_district_state_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lgd_code: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    state_id: Mapped[int] = mapped_column(ForeignKey("states.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    coord_source: Mapped[str | None] = mapped_column(String(120), nullable=True)
    coord_quality: Mapped[str] = mapped_column(String(30), default="UNAVAILABLE")
    source: Mapped[str] = mapped_column(String(120), default="LGD (lgdirectory.gov.in)")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    state: Mapped["State"] = relationship(back_populates="districts")
    mandals: Mapped[list["Mandal"]] = relationship(back_populates="district", cascade="all, delete-orphan")


class Mandal(Base):
    __tablename__ = "mandals"
    __table_args__ = (UniqueConstraint("district_id", "lgd_code", name="uq_mandal_district_lgd"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lgd_code: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    district_id: Mapped[int] = mapped_column(ForeignKey("districts.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(120), default="LGD (lgdirectory.gov.in)")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    district: Mapped["District"] = relationship(back_populates="mandals")
    villages: Mapped[list["Village"]] = relationship(back_populates="mandal", cascade="all, delete-orphan")


class Village(Base):
    __tablename__ = "villages"
    __table_args__ = (
        UniqueConstraint("district_id", "name", "lgd_code", name="uq_village_identity"),
        Index("ix_villages_state_district_mandal", "state_name", "district_name", "mandal_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lgd_code: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    mandal_id: Mapped[int | None] = mapped_column(ForeignKey("mandals.id", ondelete="SET NULL"), nullable=True, index=True)
    district_id: Mapped[int] = mapped_column(ForeignKey("districts.id", ondelete="CASCADE"), nullable=False, index=True)
    state_name: Mapped[str] = mapped_column(String(100), nullable=False)
    district_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mandal_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(160), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(30), default="HISTORICAL", nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    mandal: Mapped["Mandal | None"] = relationship(back_populates="villages")


class MonitoringStation(Base):
    __tablename__ = "monitoring_stations"
    __table_args__ = (UniqueConstraint("provider", "station_code", name="uq_station_provider_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    station_code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    station_type: Mapped[str] = mapped_column(String(40), default="grid_node")  # aws | grid_node | soil_station | reference
    state_name: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    district_name: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    mandal_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(30), default="ESTIMATED")
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Observations: Soil, Weather, Climate Normals
# ---------------------------------------------------------------------------
class SoilObservation(Base):
    __tablename__ = "soil_observations"
    __table_args__ = (
        UniqueConstraint("dedup_key", name="uq_soil_obs_dedup"),
        Index("ix_soil_obs_location", "state_name", "district_name", "lat_round", "lon_round"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_key: Mapped[str] = mapped_column(String(160), nullable=False)
    state_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    district_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mandal_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    village_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    lat_round: Mapped[float] = mapped_column(Float, nullable=False)
    lon_round: Mapped[float] = mapped_column(Float, nullable=False)
    unit_system: Mapped[str] = mapped_column(String(30), default="lab_kg_ha")  # lab_kg_ha | dataset_scale | soilgrids_g_kg
    soil_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    nitrogen: Mapped[float | None] = mapped_column(Float, nullable=True)
    nitrogen_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    phosphorus: Mapped[float | None] = mapped_column(Float, nullable=True)
    phosphorus_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    potassium: Mapped[float | None] = mapped_column(Float, nullable=True)
    potassium_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    ph: Mapped[float | None] = mapped_column(Float, nullable=True)
    organic_carbon: Mapped[float | None] = mapped_column(Float, nullable=True)
    organic_carbon_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    ec_ds_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    moisture_30cm_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    moisture_60cm_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    moisture_100cm_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    clay_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    sand_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    silt_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    cec_cmol_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(160), nullable=False)
    geo_resolution: Mapped[str] = mapped_column(String(60), default="point")
    quality_status: Mapped[str] = mapped_column(String(30), nullable=False, default="ESTIMATED")
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    raw_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class WeatherObservation(Base):
    __tablename__ = "weather_observations"
    __table_args__ = (
        UniqueConstraint("dedup_key", name="uq_weather_obs_dedup"),
        Index("ix_weather_obs_loc_time", "lat_round", "lon_round", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_key: Mapped[str] = mapped_column(String(180), nullable=False)
    station_id: Mapped[int | None] = mapped_column(ForeignKey("monitoring_stations.id", ondelete="SET NULL"), nullable=True)
    state_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    district_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mandal_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    village_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    lat_round: Mapped[float] = mapped_column(Float, nullable=False)
    lon_round: Mapped[float] = mapped_column(Float, nullable=False)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    humidity_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    rainfall_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    wind_speed_kph: Mapped[float | None] = mapped_column(Float, nullable=True)
    wind_direction_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    wind_direction_cardinal: Mapped[str | None] = mapped_column(String(10), nullable=True)
    pressure_hpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    cloud_cover_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    weather_description: Mapped[str | None] = mapped_column(String(160), nullable=True)
    et0_mm_day: Mapped[float | None] = mapped_column(Float, nullable=True)
    soil_moisture_surface_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    soil_moisture_root_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    soil_moisture_deep_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    soil_temp_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    provider: Mapped[str] = mapped_column(String(60), nullable=False)
    source: Mapped[str] = mapped_column(String(160), nullable=False)
    geo_resolution: Mapped[str] = mapped_column(String(60), default="grid_cell")
    quality_status: Mapped[str] = mapped_column(String(30), nullable=False, default="LIVE")
    observed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ClimateNormal(Base):
    __tablename__ = "climate_normals"
    __table_args__ = (UniqueConstraint("lat_round", "lon_round", "month", "source", name="uq_climate_normal"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lat_round: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    lon_round: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    t2m_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    t2m_max_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    t2m_min_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    rh2m_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    precip_mm_day: Mapped[float | None] = mapped_column(Float, nullable=True)
    precip_mm_month: Mapped[float | None] = mapped_column(Float, nullable=True)
    period_label: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(30), default="HISTORICAL", nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# ---------------------------------------------------------------------------
# Agricultural Knowledge Base: Crops, Varieties, Calendars, Fertilizers, Yields
# ---------------------------------------------------------------------------
class Crop(Base):
    __tablename__ = "crops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    scientific_name: Mapped[str | None] = mapped_column(String(140), nullable=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False)  # cereal | pulse | oilseed | cash | vegetable | fruit | plantation | fiber
    in_ml_model: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    duration_min_days: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_max_days: Mapped[int] = mapped_column(Integer, nullable=False)
    fits_4_month_window: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    exclusion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    seasons_json: Mapped[list] = mapped_column(JSON, default=list)  # ["Kharif", "Rabi", "Zaid"]
    ap_suitable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    ts_suitable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    preferred_soil_types_json: Mapped[list] = mapped_column(JSON, default=list)
    ph_min: Mapped[float] = mapped_column(Float, nullable=False)
    ph_max: Mapped[float] = mapped_column(Float, nullable=False)
    temp_min_c: Mapped[float] = mapped_column(Float, nullable=False)
    temp_max_c: Mapped[float] = mapped_column(Float, nullable=False)
    rainfall_min_mm_season: Mapped[float] = mapped_column(Float, nullable=False)
    rainfall_max_mm_season: Mapped[float] = mapped_column(Float, nullable=False)
    water_need_level: Mapped[str] = mapped_column(String(20), nullable=False)  # low | medium | high
    n_req_kg_acre: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_req_kg_acre: Mapped[float | None] = mapped_column(Float, nullable=True)
    k_req_kg_acre: Mapped[float | None] = mapped_column(Float, nullable=True)
    seed_rate_kg_acre: Mapped[str | None] = mapped_column(String(80), nullable=True)
    estimated_cost_inr_acre: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_yield_qtl_acre_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_yield_qtl_acre_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    agmarknet_commodity: Mapped[str | None] = mapped_column(String(100), nullable=True)
    kc_stages_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # {"1": 0.4, "2": 0.8, "3": 1.15, "4": 0.7}
    source_reference: Mapped[str] = mapped_column(String(200), nullable=False)

    varieties: Mapped[list["CropVariety"]] = relationship(back_populates="crop", cascade="all, delete-orphan")
    calendars: Mapped[list["CropCalendar"]] = relationship(back_populates="crop", cascade="all, delete-orphan")
    fertilizers: Mapped[list["FertilizerSchedule"]] = relationship(back_populates="crop", cascade="all, delete-orphan")


class CropVariety(Base):
    __tablename__ = "crop_varieties"
    __table_args__ = (UniqueConstraint("crop_id", "variety_name", name="uq_crop_variety"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crop_id: Mapped[int] = mapped_column(ForeignKey("crops.id", ondelete="CASCADE"), nullable=False, index=True)
    variety_name: Mapped[str] = mapped_column(String(120), nullable=False)
    state_scope: Mapped[str] = mapped_column(String(60), default="AP & Telangana")
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    fits_4_month_window: Mapped[bool] = mapped_column(Boolean, nullable=False)
    yield_qtl_per_acre_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    yield_qtl_per_acre_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    sowing_window: Mapped[str | None] = mapped_column(String(120), nullable=True)
    traits: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_reference: Mapped[str] = mapped_column(String(200), nullable=False)

    crop: Mapped["Crop"] = relationship(back_populates="varieties")


class CropCalendar(Base):
    __tablename__ = "crop_calendars"
    __table_args__ = (UniqueConstraint("crop_id", "month_number", name="uq_crop_calendar_month"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crop_id: Mapped[int] = mapped_column(ForeignKey("crops.id", ondelete="CASCADE"), nullable=False, index=True)
    month_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..4
    stage_name: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    tasks_json: Mapped[list] = mapped_column(JSON, nullable=False)
    irrigation_note: Mapped[str] = mapped_column(Text, nullable=False)
    nutrient_note: Mapped[str] = mapped_column(Text, nullable=False)
    monitoring_note: Mapped[str] = mapped_column(Text, nullable=False)
    source_reference: Mapped[str] = mapped_column(String(200), nullable=False)

    crop: Mapped["Crop"] = relationship(back_populates="calendars")


class FertilizerSchedule(Base):
    __tablename__ = "fertilizer_recommendations"
    __table_args__ = (UniqueConstraint("crop_id", "growth_stage", name="uq_crop_fert_stage"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crop_id: Mapped[int] = mapped_column(ForeignKey("crops.id", ondelete="CASCADE"), nullable=False, index=True)
    growth_stage: Mapped[str] = mapped_column(String(80), nullable=False)
    timing_days: Mapped[str] = mapped_column(String(60), nullable=False)
    n_share_pct: Mapped[float] = mapped_column(Float, default=0.0)
    p_share_pct: Mapped[float] = mapped_column(Float, default=0.0)
    k_share_pct: Mapped[float] = mapped_column(Float, default=0.0)
    guidance: Mapped[str] = mapped_column(Text, nullable=False)
    organic_alternatives_json: Mapped[list] = mapped_column(JSON, default=list)
    source_reference: Mapped[str] = mapped_column(String(200), nullable=False)

    crop: Mapped["Crop"] = relationship(back_populates="fertilizers")


class YieldRecord(Base):
    __tablename__ = "yield_records"
    __table_args__ = (UniqueConstraint("state_name", "district_name", "crop_slug", "season", "year", name="uq_yield_record"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    district_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    crop_slug: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    variety: Mapped[str | None] = mapped_column(String(120), nullable=True)
    season: Mapped[str] = mapped_column(String(30), nullable=False)
    year: Mapped[str] = mapped_column(String(20), nullable=False)
    yield_qtl_per_acre: Mapped[float] = mapped_column(Float, nullable=False)
    area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(200), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(30), default="HISTORICAL")


class MarketPrice(Base):
    __tablename__ = "market_prices"
    __table_args__ = (
        UniqueConstraint("state_name", "market_name", "commodity", "variety", "grade", "price_date", "source", name="uq_market_price"),
        Index("ix_market_prices_lookup", "state_name", "commodity", "price_date"),
        Index("ix_market_prices_norm_date", "normalized_commodity", "arrival_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_name: Mapped[str] = mapped_column(String(100), nullable=False)
    district_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    village: Mapped[str | None] = mapped_column(String(160), nullable=True)
    market_name: Mapped[str] = mapped_column(String(160), nullable=False)
    commodity: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_commodity: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    variety: Mapped[str] = mapped_column(String(120), default="FAQ")
    grade: Mapped[str] = mapped_column(String(60), default="FAQ")
    min_price_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_price_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    modal_price_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(30), default="INR/quintal")
    price_date: Mapped[str] = mapped_column(String(20), nullable=False)
    arrival_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(160), nullable=False)
    geo_resolution: Mapped[str] = mapped_column(String(40), default="mandi")
    quality_status: Mapped[str] = mapped_column(String(30), default="DELAYED")
    source_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class MarketLocation(Base):
    __tablename__ = "market_locations"
    __table_args__ = (
        UniqueConstraint("state", "district", "market", name="uq_market_location"),
        Index("ix_market_locations_hierarchy", "state", "district", "city"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    village: Mapped[str | None] = mapped_column(String(160), nullable=True)
    market: Mapped[str] = mapped_column(String(160), nullable=False)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(120), default="AGMARKNET")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class MarketCommodity(Base):
    __tablename__ = "market_commodities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    commodity: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    normalized_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    aliases_json: Mapped[list] = mapped_column(JSON, default=list)
    category: Mapped[str] = mapped_column(String(40), default="other")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class MarketSyncLog(Base):
    __tablename__ = "market_sync_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_id: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)  # success | partial | failed | auth_required
    records_fetched: Mapped[int] = mapped_column(Integer, default=0)
    records_inserted: Mapped[int] = mapped_column(Integer, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, default=0)
    latest_arrival_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Farmer Interactive 4-Month Cultivation Plans
# ---------------------------------------------------------------------------
class CultivationPlan(Base):
    __tablename__ = "cultivation_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crop_slug: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    crop_name: Mapped[str] = mapped_column(String(100), nullable=False)
    variety_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state_name: Mapped[str] = mapped_column(String(100), nullable=False)
    district_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mandal_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    village_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    season: Mapped[str] = mapped_column(String(30), default="Kharif")
    sowing_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_harvest_start: Mapped[date] = mapped_column(Date, nullable=False)
    expected_harvest_end: Mapped[date] = mapped_column(Date, nullable=False)
    area_acres: Mapped[float] = mapped_column(Float, default=1.0)
    status: Mapped[str] = mapped_column(String(30), default="active")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    tasks: Mapped[list["CultivationTask"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="CultivationTask.due_date"
    )


class CultivationTask(Base):
    __tablename__ = "cultivation_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("cultivation_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    month_number: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_name: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="activity")  # sowing | irrigation | fertilizer | weed | pest | harvest | storage
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    farmer_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    plan: Mapped["CultivationPlan"] = relationship(back_populates="tasks")


# ---------------------------------------------------------------------------
# Automatic Data Ingestion Logs
# ---------------------------------------------------------------------------
class DataIngestionLog(Base):
    __tablename__ = "data_ingestion_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)  # success | failed | skipped | auth_required
    records_ingested: Mapped[int] = mapped_column(Integer, default=0)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SyncJobState(Base):
    """Persistent schedule state for each automated sync job (survives app restarts)."""
    __tablename__ = "sync_job_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)  # weather | forecast | soil_moisture | soil_nutrients | soil_class | climate | crops | market | daily_full
    cadence_label: Mapped[str] = mapped_column(String(80), nullable=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    last_new_records: Mapped[int] = mapped_column(Integer, default=0)
    last_duplicates_skipped: Mapped[int] = mapped_column(Integer, default=0)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class SyncRunReport(Base):
    """Audit trail of automated & 5:00 AM IST daily synchronisation cycles."""
    __tablename__ = "sync_run_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    trigger_type: Mapped[str] = mapped_column(String(30), default="scheduled")  # scheduled | daily_5am_ist | manual | startup
    status: Mapped[str] = mapped_column(String(30), nullable=False)  # success | partial | failed
    working_sources_json: Mapped[list] = mapped_column(JSON, default=list)
    failed_sources_json: Mapped[list] = mapped_column(JSON, default=list)
    new_records: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, default=0)
    quality_warnings_json: Mapped[list] = mapped_column(JSON, default=list)
    summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecommendationLog(Base):
    """Persisted crop recommendation requests and selected farm conditions."""
    __tablename__ = "recommendation_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_name: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    district_name: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    subdistrict_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    village_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    soil_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    water_sources_json: Mapped[list] = mapped_column(JSON, default=list)
    growing_season: Mapped[str | None] = mapped_column(String(60), nullable=True)
    n_val: Mapped[float] = mapped_column(Float, nullable=False)
    p_val: Mapped[float] = mapped_column(Float, nullable=False)
    k_val: Mapped[float] = mapped_column(Float, nullable=False)
    ph_val: Mapped[float] = mapped_column(Float, nullable=False)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    humidity_pct: Mapped[float] = mapped_column(Float, nullable=False)
    rainfall_mm: Mapped[float] = mapped_column(Float, nullable=False)
    top_crop: Mapped[str | None] = mapped_column(String(80), nullable=True)
    recommendations_json: Mapped[list] = mapped_column(JSON, default=list)
    is_sample_data: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)

