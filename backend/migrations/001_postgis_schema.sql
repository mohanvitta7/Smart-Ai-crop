-- SmartCrop AI — Complete Production PostgreSQL 16 + PostGIS 3.4 Schema
-- Covers all 17 tables with PostGIS geometry(Point, 4326), GIST spatial indexes, and triggers.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS states (
    id SERIAL PRIMARY KEY,
    lgd_code INTEGER UNIQUE NOT NULL,
    name VARCHAR(100) UNIQUE NOT NULL,
    state_type VARCHAR(30) NOT NULL DEFAULT 'state',
    country VARCHAR(60) NOT NULL DEFAULT 'India',
    is_priority_region BOOLEAN NOT NULL DEFAULT FALSE,
    source VARCHAR(120) DEFAULT 'LGD (lgdirectory.gov.in)',
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS districts (
    id SERIAL PRIMARY KEY,
    lgd_code INTEGER UNIQUE NOT NULL,
    state_id INTEGER NOT NULL REFERENCES states(id) ON DELETE CASCADE,
    name VARCHAR(120) NOT NULL,
    lat DOUBLE PRECISION,
    lon DOUBLE PRECISION,
    geom geometry(Point, 4326),
    coord_source VARCHAR(120),
    coord_quality VARCHAR(30) DEFAULT 'UNAVAILABLE',
    source VARCHAR(120) DEFAULT 'LGD (lgdirectory.gov.in)',
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (state_id, name)
);
ALTER TABLE districts ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
CREATE INDEX IF NOT EXISTS idx_districts_geom ON districts USING GIST (geom);

CREATE TABLE IF NOT EXISTS mandals (
    id SERIAL PRIMARY KEY,
    lgd_code INTEGER NOT NULL,
    district_id INTEGER NOT NULL REFERENCES districts(id) ON DELETE CASCADE,
    name VARCHAR(120) NOT NULL,
    lat DOUBLE PRECISION,
    lon DOUBLE PRECISION,
    geom geometry(Point, 4326),
    source VARCHAR(120) DEFAULT 'LGD (lgdirectory.gov.in)',
    retrieved_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (district_id, lgd_code)
);
ALTER TABLE mandals ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
CREATE INDEX IF NOT EXISTS idx_mandals_geom ON mandals USING GIST (geom);

CREATE TABLE IF NOT EXISTS villages (
    id SERIAL PRIMARY KEY,
    lgd_code INTEGER,
    mandal_id INTEGER REFERENCES mandals(id) ON DELETE SET NULL,
    district_id INTEGER NOT NULL REFERENCES districts(id) ON DELETE CASCADE,
    state_name VARCHAR(100) NOT NULL,
    district_name VARCHAR(120) NOT NULL,
    mandal_name VARCHAR(120),
    name VARCHAR(160) NOT NULL,
    lat DOUBLE PRECISION,
    lon DOUBLE PRECISION,
    geom geometry(Point, 4326),
    source VARCHAR(160) NOT NULL,
    quality_status VARCHAR(30) NOT NULL DEFAULT 'HISTORICAL',
    retrieved_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (district_id, name, lgd_code)
);
ALTER TABLE villages ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
CREATE INDEX IF NOT EXISTS idx_villages_geom ON villages USING GIST (geom);

CREATE TABLE IF NOT EXISTS monitoring_stations (
    id SERIAL PRIMARY KEY,
    station_code VARCHAR(80) NOT NULL,
    name VARCHAR(160) NOT NULL,
    provider VARCHAR(80) NOT NULL,
    station_type VARCHAR(40) DEFAULT 'grid_node',
    state_name VARCHAR(100),
    district_name VARCHAR(120),
    mandal_name VARCHAR(120),
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    geom geometry(Point, 4326),
    quality_status VARCHAR(30) DEFAULT 'ESTIMATED',
    metadata_json JSONB,
    last_seen_at TIMESTAMPTZ,
    UNIQUE (provider, station_code)
);
ALTER TABLE monitoring_stations ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
CREATE INDEX IF NOT EXISTS idx_stations_geom ON monitoring_stations USING GIST (geom);

CREATE TABLE IF NOT EXISTS soil_observations (
    id SERIAL PRIMARY KEY,
    dedup_key VARCHAR(160) UNIQUE NOT NULL,
    state_name VARCHAR(100),
    district_name VARCHAR(120),
    mandal_name VARCHAR(120),
    village_name VARCHAR(160),
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    lat_round DOUBLE PRECISION NOT NULL,
    lon_round DOUBLE PRECISION NOT NULL,
    geom geometry(Point, 4326),
    unit_system VARCHAR(30) DEFAULT 'lab_kg_ha',
    soil_type VARCHAR(80),
    nitrogen DOUBLE PRECISION,
    nitrogen_unit VARCHAR(30),
    phosphorus DOUBLE PRECISION,
    phosphorus_unit VARCHAR(30),
    potassium DOUBLE PRECISION,
    potassium_unit VARCHAR(30),
    ph DOUBLE PRECISION,
    organic_carbon DOUBLE PRECISION,
    organic_carbon_unit VARCHAR(30),
    ec_ds_m DOUBLE PRECISION,
    moisture_30cm_pct DOUBLE PRECISION,
    moisture_60cm_pct DOUBLE PRECISION,
    moisture_100cm_pct DOUBLE PRECISION,
    clay_pct DOUBLE PRECISION,
    sand_pct DOUBLE PRECISION,
    silt_pct DOUBLE PRECISION,
    cec_cmol_kg DOUBLE PRECISION,
    source VARCHAR(160) NOT NULL,
    geo_resolution VARCHAR(60) DEFAULT 'point',
    quality_status VARCHAR(30) NOT NULL DEFAULT 'ESTIMATED',
    observed_at TIMESTAMPTZ,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    raw_metadata JSONB
);
ALTER TABLE soil_observations ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
CREATE INDEX IF NOT EXISTS idx_soil_obs_geom ON soil_observations USING GIST (geom);
CREATE INDEX IF NOT EXISTS ix_soil_obs_location ON soil_observations (state_name, district_name, lat_round, lon_round);

CREATE TABLE IF NOT EXISTS weather_observations (
    id SERIAL PRIMARY KEY,
    dedup_key VARCHAR(180) UNIQUE NOT NULL,
    station_id INTEGER REFERENCES monitoring_stations(id) ON DELETE SET NULL,
    state_name VARCHAR(100),
    district_name VARCHAR(120),
    mandal_name VARCHAR(120),
    village_name VARCHAR(160),
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    lat_round DOUBLE PRECISION NOT NULL,
    lon_round DOUBLE PRECISION NOT NULL,
    geom geometry(Point, 4326),
    temperature_c DOUBLE PRECISION,
    humidity_pct DOUBLE PRECISION,
    rainfall_mm DOUBLE PRECISION,
    wind_speed_kph DOUBLE PRECISION,
    wind_direction_deg DOUBLE PRECISION,
    wind_direction_cardinal VARCHAR(10),
    pressure_hpa DOUBLE PRECISION,
    cloud_cover_pct DOUBLE PRECISION,
    weather_description VARCHAR(160),
    et0_mm_day DOUBLE PRECISION,
    soil_moisture_surface_pct DOUBLE PRECISION,
    soil_moisture_root_pct DOUBLE PRECISION,
    soil_moisture_deep_pct DOUBLE PRECISION,
    soil_temp_c DOUBLE PRECISION,
    provider VARCHAR(60) NOT NULL,
    source VARCHAR(160) NOT NULL,
    geo_resolution VARCHAR(60) DEFAULT 'grid_cell',
    quality_status VARCHAR(30) NOT NULL DEFAULT 'LIVE',
    observed_at VARCHAR(64),
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE weather_observations ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
CREATE INDEX IF NOT EXISTS idx_weather_obs_geom ON weather_observations USING GIST (geom);
CREATE INDEX IF NOT EXISTS ix_weather_obs_loc_time ON weather_observations (lat_round, lon_round, observed_at);

CREATE TABLE IF NOT EXISTS climate_normals (
    id SERIAL PRIMARY KEY,
    lat_round DOUBLE PRECISION NOT NULL,
    lon_round DOUBLE PRECISION NOT NULL,
    month INTEGER NOT NULL,
    t2m_c DOUBLE PRECISION,
    t2m_max_c DOUBLE PRECISION,
    t2m_min_c DOUBLE PRECISION,
    rh2m_pct DOUBLE PRECISION,
    precip_mm_day DOUBLE PRECISION,
    precip_mm_month DOUBLE PRECISION,
    period_label VARCHAR(40) NOT NULL,
    source VARCHAR(120) NOT NULL,
    quality_status VARCHAR(30) NOT NULL DEFAULT 'HISTORICAL',
    retrieved_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (lat_round, lon_round, month, source)
);

CREATE TABLE IF NOT EXISTS crops (
    id SERIAL PRIMARY KEY,
    slug VARCHAR(60) UNIQUE NOT NULL,
    display_name VARCHAR(100) NOT NULL,
    scientific_name VARCHAR(140),
    category VARCHAR(40) NOT NULL,
    in_ml_model BOOLEAN NOT NULL DEFAULT FALSE,
    duration_min_days INTEGER NOT NULL,
    duration_max_days INTEGER NOT NULL,
    fits_4_month_window BOOLEAN NOT NULL,
    exclusion_reason TEXT,
    seasons_json JSONB DEFAULT '[]'::jsonb,
    ap_suitable BOOLEAN NOT NULL DEFAULT TRUE,
    ts_suitable BOOLEAN NOT NULL DEFAULT TRUE,
    preferred_soil_types_json JSONB DEFAULT '[]'::jsonb,
    ph_min DOUBLE PRECISION NOT NULL,
    ph_max DOUBLE PRECISION NOT NULL,
    temp_min_c DOUBLE PRECISION NOT NULL,
    temp_max_c DOUBLE PRECISION NOT NULL,
    rainfall_min_mm_season DOUBLE PRECISION NOT NULL,
    rainfall_max_mm_season DOUBLE PRECISION NOT NULL,
    water_need_level VARCHAR(20) NOT NULL,
    n_req_kg_acre DOUBLE PRECISION,
    p_req_kg_acre DOUBLE PRECISION,
    k_req_kg_acre DOUBLE PRECISION,
    seed_rate_kg_acre VARCHAR(80),
    estimated_cost_inr_acre DOUBLE PRECISION,
    base_yield_qtl_acre_min DOUBLE PRECISION,
    base_yield_qtl_acre_max DOUBLE PRECISION,
    agmarknet_commodity VARCHAR(100),
    kc_stages_json JSONB,
    source_reference VARCHAR(200) NOT NULL
);

CREATE TABLE IF NOT EXISTS crop_varieties (
    id SERIAL PRIMARY KEY,
    crop_id INTEGER NOT NULL REFERENCES crops(id) ON DELETE CASCADE,
    variety_name VARCHAR(120) NOT NULL,
    state_scope VARCHAR(60) DEFAULT 'AP & Telangana',
    duration_days INTEGER NOT NULL,
    fits_4_month_window BOOLEAN NOT NULL,
    yield_qtl_per_acre_min DOUBLE PRECISION,
    yield_qtl_per_acre_max DOUBLE PRECISION,
    sowing_window VARCHAR(120),
    traits TEXT,
    source_reference VARCHAR(200) NOT NULL,
    UNIQUE (crop_id, variety_name)
);

CREATE TABLE IF NOT EXISTS crop_calendars (
    id SERIAL PRIMARY KEY,
    crop_id INTEGER NOT NULL REFERENCES crops(id) ON DELETE CASCADE,
    month_number INTEGER NOT NULL,
    stage_name VARCHAR(80) NOT NULL,
    title VARCHAR(160) NOT NULL,
    tasks_json JSONB NOT NULL,
    irrigation_note TEXT NOT NULL,
    nutrient_note TEXT NOT NULL,
    monitoring_note TEXT NOT NULL,
    source_reference VARCHAR(200) NOT NULL,
    UNIQUE (crop_id, month_number)
);

CREATE TABLE IF NOT EXISTS fertilizer_recommendations (
    id SERIAL PRIMARY KEY,
    crop_id INTEGER NOT NULL REFERENCES crops(id) ON DELETE CASCADE,
    growth_stage VARCHAR(80) NOT NULL,
    timing_days VARCHAR(60) NOT NULL,
    n_share_pct DOUBLE PRECISION DEFAULT 0.0,
    p_share_pct DOUBLE PRECISION DEFAULT 0.0,
    k_share_pct DOUBLE PRECISION DEFAULT 0.0,
    guidance TEXT NOT NULL,
    organic_alternatives_json JSONB DEFAULT '[]'::jsonb,
    source_reference VARCHAR(200) NOT NULL,
    UNIQUE (crop_id, growth_stage)
);

CREATE TABLE IF NOT EXISTS yield_records (
    id SERIAL PRIMARY KEY,
    state_name VARCHAR(100) NOT NULL,
    district_name VARCHAR(120),
    crop_slug VARCHAR(60) NOT NULL,
    variety VARCHAR(120),
    season VARCHAR(30) NOT NULL,
    year VARCHAR(20) NOT NULL,
    yield_qtl_per_acre DOUBLE PRECISION NOT NULL,
    area_ha DOUBLE PRECISION,
    source VARCHAR(200) NOT NULL,
    quality_status VARCHAR(30) DEFAULT 'HISTORICAL',
    UNIQUE (state_name, district_name, crop_slug, season, year)
);

CREATE TABLE IF NOT EXISTS market_prices (
    id SERIAL PRIMARY KEY,
    state_name VARCHAR(100) NOT NULL,
    district_name VARCHAR(120),
    market_name VARCHAR(160) NOT NULL,
    commodity VARCHAR(120) NOT NULL,
    variety VARCHAR(120) DEFAULT 'FAQ',
    min_price_inr DOUBLE PRECISION,
    max_price_inr DOUBLE PRECISION,
    modal_price_inr DOUBLE PRECISION,
    unit VARCHAR(30) DEFAULT 'INR/quintal',
    price_date VARCHAR(20) NOT NULL,
    source VARCHAR(160) NOT NULL,
    geo_resolution VARCHAR(40) DEFAULT 'mandi',
    quality_status VARCHAR(30) DEFAULT 'DELAYED',
    retrieved_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (state_name, market_name, commodity, variety, price_date, source)
);

CREATE TABLE IF NOT EXISTS cultivation_plans (
    id SERIAL PRIMARY KEY,
    crop_slug VARCHAR(60) NOT NULL,
    crop_name VARCHAR(100) NOT NULL,
    variety_name VARCHAR(120),
    state_name VARCHAR(100) NOT NULL,
    district_name VARCHAR(120),
    mandal_name VARCHAR(120),
    village_name VARCHAR(160),
    season VARCHAR(30) DEFAULT 'Kharif',
    sowing_date DATE NOT NULL,
    expected_harvest_start DATE NOT NULL,
    expected_harvest_end DATE NOT NULL,
    area_acres DOUBLE PRECISION DEFAULT 1.0,
    status VARCHAR(30) DEFAULT 'active',
    notes TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cultivation_tasks (
    id SERIAL PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES cultivation_plans(id) ON DELETE CASCADE,
    month_number INTEGER NOT NULL,
    stage_name VARCHAR(80) NOT NULL,
    title VARCHAR(200) NOT NULL,
    category VARCHAR(40) DEFAULT 'activity',
    due_date DATE NOT NULL,
    completed BOOLEAN NOT NULL DEFAULT FALSE,
    completed_at TIMESTAMPTZ,
    farmer_note TEXT
);

CREATE TABLE IF NOT EXISTS data_ingestion_logs (
    id SERIAL PRIMARY KEY,
    source_id VARCHAR(80) NOT NULL,
    status VARCHAR(30) NOT NULL,
    records_ingested INTEGER DEFAULT 0,
    http_status INTEGER,
    latency_ms INTEGER,
    error_message TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS sync_job_states (
    id SERIAL PRIMARY KEY,
    job_id VARCHAR(80) UNIQUE NOT NULL,
    label VARCHAR(160) NOT NULL,
    category VARCHAR(40) NOT NULL,
    cadence_label VARCHAR(80) NOT NULL,
    interval_minutes INTEGER NOT NULL,
    last_run_at TIMESTAMPTZ,
    last_success_at TIMESTAMPTZ,
    next_run_at TIMESTAMPTZ,
    last_status VARCHAR(30) NOT NULL DEFAULT 'pending',
    last_new_records INTEGER DEFAULT 0,
    last_duplicates_skipped INTEGER DEFAULT 0,
    consecutive_failures INTEGER DEFAULT 0,
    last_error TEXT,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sync_run_reports (
    id SERIAL PRIMARY KEY,
    job_id VARCHAR(80) NOT NULL,
    trigger_type VARCHAR(30) DEFAULT 'scheduled',
    status VARCHAR(30) NOT NULL,
    working_sources_json JSONB DEFAULT '[]'::jsonb,
    failed_sources_json JSONB DEFAULT '[]'::jsonb,
    new_records INTEGER DEFAULT 0,
    duplicates_skipped INTEGER DEFAULT 0,
    quality_warnings_json JSONB DEFAULT '[]'::jsonb,
    summary_text TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

-- Trigger to keep PostGIS geom columns synchronized with lat/lon
CREATE OR REPLACE FUNCTION sync_geom_from_lat_lon() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.lat IS NOT NULL AND NEW.lon IS NOT NULL THEN
        NEW.geom := ST_SetSRID(ST_MakePoint(NEW.lon, NEW.lat), 4326);
    ELSE
        NEW.geom := NULL;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_districts_geom ON districts;
CREATE TRIGGER trg_districts_geom BEFORE INSERT OR UPDATE ON districts
    FOR EACH ROW EXECUTE FUNCTION sync_geom_from_lat_lon();

DROP TRIGGER IF EXISTS trg_mandals_geom ON mandals;
CREATE TRIGGER trg_mandals_geom BEFORE INSERT OR UPDATE ON mandals
    FOR EACH ROW EXECUTE FUNCTION sync_geom_from_lat_lon();

DROP TRIGGER IF EXISTS trg_villages_geom ON villages;
CREATE TRIGGER trg_villages_geom BEFORE INSERT OR UPDATE ON villages
    FOR EACH ROW EXECUTE FUNCTION sync_geom_from_lat_lon();

DROP TRIGGER IF EXISTS trg_stations_geom ON monitoring_stations;
CREATE TRIGGER trg_stations_geom BEFORE INSERT OR UPDATE ON monitoring_stations
    FOR EACH ROW EXECUTE FUNCTION sync_geom_from_lat_lon();

DROP TRIGGER IF EXISTS trg_soil_obs_geom ON soil_observations;
CREATE TRIGGER trg_soil_obs_geom BEFORE INSERT OR UPDATE ON soil_observations
    FOR EACH ROW EXECUTE FUNCTION sync_geom_from_lat_lon();

DROP TRIGGER IF EXISTS trg_weather_obs_geom ON weather_observations;
CREATE TRIGGER trg_weather_obs_geom BEFORE INSERT OR UPDATE ON weather_observations
    FOR EACH ROW EXECUTE FUNCTION sync_geom_from_lat_lon();
