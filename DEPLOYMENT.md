# SmartCrop AI — Production Deployment Guide (Andhra Pradesh & Telangana)

## 1. Architecture Summary

- **Frontend**: React 18 + TypeScript + Tailwind CSS + Recharts (Vite production build served by Nginx)
- **Backend**: FastAPI + SQLAlchemy 2.x + Pydantic v2 + Scikit-learn + XGBoost
- **Database**:
  - **Production**: PostgreSQL 16 + PostGIS 3.4 (`backend/migrations/001_postgis_schema.sql` with `GIST` spatial indexes and auto-sync geometry triggers)
  - **Local Dev / Test**: Zero-dependency SQLite (`backend/data/smartcrop.db`) when `DATABASE_URL` is omitted
- **Background Collector**: Periodic AP & Telangana ingestion thread enabled via `ENABLE_SCHEDULER=true`

## 2. Environment Variables (`backend/.env`)

Copy `backend/.env.example` to `backend/.env` and configure securely (never commit `.env`):

| Variable | Purpose | Status |
|---|---|---|
| `DATABASE_URL` | PostgreSQL+PostGIS connection URI (leave blank for SQLite) | Optional in dev, required in prod |
| `WEATHERAPI_KEY` | WeatherAPI.com live weather & alerts | **Action needed**: current key returned HTTP 401 (`code 2006`) |
| `DATA_GOV_IN_API_KEY` | Official Agmarknet daily mandi prices (`9ef84268-d588-465a-a308-a864a43d0070`) | Optional (CSV import works without it) |
| `OPENWEATHER_API_KEY` | Optional weather fallback | Optional |
| `IMD_API_TOKEN` | IMD API JWT token (requires static IP whitelisting at `api.imd.gov.in`) | Optional |
| `ENABLE_SCHEDULER` | `true` to enable periodic AP/TS weather & soil moisture ingestion | Default `false` |
| `CORS_ORIGINS` | Allowed frontend origins | Comma-separated |
| `RATE_LIMIT_PER_MINUTE` | Per-IP API rate limit | Default `120` |

## 3. Production Deployment (Docker Compose + PostGIS)

```bash
export POSTGRES_PASSWORD="replace-with-strong-password"
docker compose up --build -d
```

Services started:
- PostGIS DB: `localhost:5432`
- FastAPI Backend: `http://localhost:8000` (health check: `/api/v2/health`, OpenAPI: `/docs`)
- React Frontend (Nginx): `http://localhost:8080`

Seed the PostgreSQL database (also runs idempotently on FastAPI startup):
```bash
docker compose exec backend python -m app.db.seed
```

## 4. Backup & Restore Strategy (PostgreSQL + PostGIS)

Daily backup:
```bash
docker compose exec -T db pg_dump -U smartcrop -Fc smartcrop > backups/smartcrop_$(date +%Y%m%d).dump
```

Restore:
```bash
docker compose exec -T db pg_restore -U smartcrop -d smartcrop --clean --if-exists < backups/smartcrop_YYYYMMDD.dump
```

## 5. Honest External Data Source Status (Verified 2026-12-25)

| Source | Status | Verified Details |
|---|---|---|
| Open-Meteo Forecast & Soil Moisture | **ESTIMATED / LIVE** | HTTP 200 JSON; current weather, wind direction, pressure, 7-day forecast, soil moisture (0–81 cm), FAO ET₀ |
| Open-Meteo Archive | **HISTORICAL** | HTTP 200 JSON; ERA5 historical reanalysis |
| NASA POWER Agroclimatology | **HISTORICAL** | HTTP 200 JSON; 2019–2024 monthly climatology used for 4-month seasonal planning |
| ISRIC SoilGrids v2.0 | **ESTIMATED** | HTTP 200 JSON; 250m soil texture, pH, SOC, Total N, CEC (null in urban cores; no P/K) |
| LGD Directory (`lgdirectory.gov.in`) | **LIVE** | 28 AP + 33 TS districts verified; live mandal sync verified (Guntur: 18, Nalgonda: 33) |
| WeatherAPI.com | **AUTH REQUIRED** | Configured key returned HTTP 401 `code 2006`; fallback to Open-Meteo active |
| Agmarknet (`data.gov.in`) | **AUTH REQUIRED** | Requires free `DATA_GOV_IN_API_KEY`; CSV import endpoint live |
| IMD (`api.imd.gov.in`) | **AUTH REQUIRED** | HTTP 401 `"IP needs to be whitelisted"` |
| APSDMA Weather Watch | **AUTH REQUIRED** | `live_observations.geojson` returns HTTP 401; ArcGIS REST HTTP 500 |
| AP DES Soil Moisture | **UNAVAILABLE** | Self-signed TLS certificate; no documented public JSON API |
| Telangana TGDPS / TSDPS | **UNAVAILABLE** | TLS hostname mismatch; institutional access required |
| Soil Health Card Portal | **UNAVAILABLE** | SPA web portal; no public coordinate-based REST API |
| NRSC / Bhuvan WMS | **UNAVAILABLE** | Timed out on `GetCapabilities` |
| Krishi DSS | **AUTH REQUIRED** | TLS hostname mismatch; institutional access required |

## 6. Local Development Commands

### Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m app.db.seed
.\.venv\Scripts\python.exe -m app.ml.evaluate_models
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### Frontend (requires Node.js 18+)
```powershell
cd frontend
npm ci
npm test
npm run build
```
