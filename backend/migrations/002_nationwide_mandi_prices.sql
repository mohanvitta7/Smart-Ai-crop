-- SmartCrop AI — Nationwide Mandi Price Intelligence Migration (PostgreSQL / Neon)
-- Safe, idempotent ALTER + CREATE statements; preserves existing market_prices rows.

ALTER TABLE market_prices ADD COLUMN IF NOT EXISTS city VARCHAR(120);
ALTER TABLE market_prices ADD COLUMN IF NOT EXISTS village VARCHAR(160);
ALTER TABLE market_prices ADD COLUMN IF NOT EXISTS normalized_commodity VARCHAR(100);
ALTER TABLE market_prices ADD COLUMN IF NOT EXISTS grade VARCHAR(60) DEFAULT 'FAQ';
ALTER TABLE market_prices ADD COLUMN IF NOT EXISTS arrival_date DATE;
ALTER TABLE market_prices ADD COLUMN IF NOT EXISTS source_published_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS ix_market_prices_norm_date ON market_prices (normalized_commodity, arrival_date);
CREATE INDEX IF NOT EXISTS ix_market_prices_state_dist_mkt ON market_prices (state_name, district_name, market_name);

CREATE TABLE IF NOT EXISTS market_locations (
    id SERIAL PRIMARY KEY,
    state VARCHAR(100) NOT NULL,
    district VARCHAR(120),
    city VARCHAR(120),
    village VARCHAR(160),
    market VARCHAR(160) NOT NULL,
    lat DOUBLE PRECISION,
    lon DOUBLE PRECISION,
    source VARCHAR(120) DEFAULT 'AGMARKNET',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (state, district, market)
);
CREATE INDEX IF NOT EXISTS ix_market_locations_hierarchy ON market_locations (state, district, city);

CREATE TABLE IF NOT EXISTS market_commodities (
    id SERIAL PRIMARY KEY,
    commodity VARCHAR(120) UNIQUE NOT NULL,
    normalized_name VARCHAR(100) NOT NULL,
    aliases_json JSONB DEFAULT '[]'::jsonb,
    category VARCHAR(40) DEFAULT 'other',
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_market_commodities_norm ON market_commodities (normalized_name);

CREATE TABLE IF NOT EXISTS market_sync_logs (
    id SERIAL PRIMARY KEY,
    state_name VARCHAR(100) NOT NULL,
    resource_id VARCHAR(80) NOT NULL,
    status VARCHAR(30) NOT NULL,
    records_fetched INTEGER DEFAULT 0,
    records_inserted INTEGER DEFAULT 0,
    records_updated INTEGER DEFAULT 0,
    duplicates_skipped INTEGER DEFAULT 0,
    latest_arrival_date VARCHAR(20),
    http_status INTEGER,
    error_message TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_market_sync_logs_state ON market_sync_logs (state_name, started_at DESC);
