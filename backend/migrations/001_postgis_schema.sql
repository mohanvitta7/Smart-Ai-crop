-- SmartCrop AI — Production PostgreSQL + PostGIS Schema
-- Run against PostgreSQL 15+ with PostGIS 3.3+ enabled.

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
CREATE INDEX IF NOT EXISTS idx_stations_geom ON monitoring_stations USING GIST (geom);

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
