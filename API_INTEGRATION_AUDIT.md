# SmartCrop AI — External API & Data Integration Audit

**Audit Date:** 2026-12-28 (IST)  
**Repository:** `https://github.com/mohanvitta7/Smart-Ai-crop` (`main`)  
**Production Backend:** `https://smartcrop-api-x8po.onrender.com`  
**Production Frontend:** `https://smartcrop-web-beige.vercel.app`  
**Database:** Neon PostgreSQL + PostGIS 3.6 (`28,262` AGMARKNET records migrated)

---

## 1. Complete API Inventory & Classification

### A. Fully Working APIs (Verified `HTTP 200`)
| Source ID | Provider | Auth / Env Var | Free Tier | Live Probe Result | Status Label |
|---|---|---|---|---|---|
| `open-meteo-forecast` | Open-Meteo Forecast & Soil Moisture | No key required | Free (non-commercial / shared IP limits) | `HTTP 200` (local), intermittent `HTTP 429` from Render shared IP | `LIVE` / `DELAYED` on 429 |
| `met-no` | MET Norway Locationforecast 2.0 | No key (descriptive `User-Agent` required) | Free | `HTTP 200` (`air_temperature`, `relative_humidity`, `wind_speed`) | `LIVE` (429 fallback) |
| `open-meteo-archive` | Open-Meteo Historical Archive (ERA5) | No key required | Free | `HTTP 200` (~5-day lag) | `HISTORICAL` |
| `nasa-power` | NASA POWER Agroclimatology | No key required | Free | `HTTP 200` (`T2M`, `PRECTOTCORR`, `RH2M`) | `HISTORICAL` |
| `isric-soilgrids` | ISRIC SoilGrids v2.0 | No key required | Free | `HTTP 200` (250 m ML soil map; urban centers return null) | `ESTIMATED` |
| `lgd-directory` | Local Government Directory (LGD) | No key required | Free | Bundled snapshot + cached mandals | `LIVE` |
| `agmarknet-data-gov-in` | AGMARKNET via Data.gov.in (`35985678-0d79-46b4-9ed6-6f13308a1d24`) | `DATA_GOV_IN_API_KEY` (**Configured & Valid**) | Free OGD developer key | `HTTP 200` (`28,262` records, `29` states/UTs, latest `2026-12-27`) | `DELAYED` (daily) |
| `nrsc-bhuvan` | NRSC / ISRO Bhuvan WMS (`bhuvan-vec1.nrsc.gov.in`) | No key required | Free | `HTTP 200` (WMS GetCapabilities; intermittent) | `DELAYED` |

### B. APIs Requiring New / Valid Credentials (Optional or Institutional)
| Source ID | Provider | Env Var | Official Registration Link | Current Status | Action Required |
|---|---|---|---|---|---|
| `weatherapi` | WeatherAPI.com | `WEATHERAPI_KEY` | https://www.weatherapi.com/signup.aspx | Configured key rejected (`HTTP 401`) | Optional: register free key & set `WEATHERAPI_KEY` in Render & `backend/.env` |
| `openweather` | OpenWeatherMap | `OPENWEATHER_API_KEY` | https://home.openweathermap.org/users/sign_up | Not configured | Optional: register free key & set `OPENWEATHER_API_KEY` |
| `imd` | India Meteorological Dept | `IMD_API_TOKEN` | https://api.imd.gov.in/public/index.php | `AUTH_REQUIRED` (`HTTP 401`, IP whitelist) | Requires portal registration + static server IP whitelisting (not available on Render Free dynamic IPs) |
| `apsdma` | APSDMA Weather Watch (AP) | — | https://apsdmagis.ap.gov.in/weather-watch/index.html | `AUTH_REQUIRED` (`HTTP 401` CMS) | Institutional government authorization required |
| `krishi-dss` | Krishi DSS (DA&FW & ISRO) | — | https://krishidss.da.gov.in/ | `AUTH_REQUIRED` (TLS hostname mismatch + gated) | Institutional approval from DA&FW / NCFC |

### C. Unavailable / Non-API Portals (Preserved Honest Statuses)
| Source ID | Provider | Reason Unavailable | Fallback Used |
|---|---|---|---|
| `ap-des-soil` | AP DES Real-Time Soil Moisture | Self-signed TLS certificate (`CERTIFICATE_VERIFY_FAILED`); TLS checks never disabled | Open-Meteo gridded soil moisture (`ESTIMATED`) |
| `tgdps` | Telangana TGDPS / TSDPS AWS | TLS hostname mismatch (`CERTIFICATE_VERIFY_FAILED`); no documented public REST API | Open-Meteo + MET Norway + Neon cache |
| `soil-health-card` | Soil Health Card Portal (DA&FW) | Interactive portal without public coordinate-based REST API | Manual SHC entry + SoilGrids (`ESTIMATED`) |
| `enam` | e-NAM (`enam.gov.in`) | Portal UI; open datasets are published via Data.gov.in | AGMARKNET `35985678-0d79-46b4-9ed6-6f13308a1d24` |

---

## 2. Weather Fallback Architecture
1. **Primary**: `Open-Meteo` (`api.open-meteo.com/v1/forecast`, 10s timeout, 5-min in-memory cache + 15-min DB cache).
2. **Secondary (on HTTP 429 / error)**: `MET Norway Locationforecast 2.0` (`api.met.no`, no key required, labeled `DELAYED` / `fallback_used: true`).
3. **Tertiary (offline / total upstream outage)**: Latest stored `WeatherObservation` in Neon PostgreSQL (labeled `DELAYED` / `open-meteo-cached`, never `LIVE`).

---

## 3. Minimal Credential Checklist (User Action Only When Desired)
1. **Required for Production (Already Configured)**:
   - `DATABASE_URL` (Neon PostgreSQL) — configured locally & on Render.
   - `DATA_GOV_IN_API_KEY` (AGMARKNET) — configured locally & on Render.
   - `ADMIN_API_KEY` — configured locally & on Render.
2. **Optional Enhancements (Require Your Personal Email Signup)**:
   - **WeatherAPI.com** (free tier): Sign up at https://www.weatherapi.com/signup.aspx and replace `WEATHERAPI_KEY` in Render & `backend/.env`.
   - **OpenWeather** (free tier): Sign up at https://home.openweathermap.org/users/sign_up and add `OPENWEATHER_API_KEY` in Render & `backend/.env`.
   - **IMD API**: Requires organizational/static-IP registration at https://api.imd.gov.in/public/index.php (incompatible with Render Free dynamic outbound IPs).
