# Runtime Validation Report

**Generated:** 2026-12-23  
**Target:** SMART CROP (FastAPI API + React SPA)

## Summary

| Check | Status | Exit code | Evidence |
|---|---|---:|---|
| Backend startup and health | PASS | 0 | Uvicorn started from `backend\.venv`; `/api/health` reported `status=ok` and a loaded model. |
| Backend pytest | PASS | 0 | `57 passed, 1 warning` after nationwide geography, location-search and coordinate-provenance changes. |
| Node/npm availability | PASS after isolated setup | 0 | Host PATH had neither executable. A portable Node.js v22.24.0 and npm 10.9.9 were used from session storage; no global installation or project manifest change. |
| `npm ci` and dependency audit | PASS | 0 | Clean dependency install completed; the subsequent `npm audit` reported 0 vulnerabilities. |
| Frontend tests | PASS | 0 | `npm test`: 3 passed, 0 failed. |
| TypeScript | PASS | 0 | `tsc --noEmit` completed without diagnostics after nationwide UI changes. |
| Production build | PASS | 0 | `npm run build` succeeded; main JavaScript was 192.54 kB and the Results chunk was 398.24 kB. |
| Six page URLs | PASS (HTTP fallback) | 0 | `/`, `/recommend`, `/results`, `/soil`, `/fertilizer`, `/about` each returned HTTP 200 from Vite. These are SPA-shell route probes, not browser-render assertions. |
| Frontend-to-backend integration | PASS (API and browser workflow) | 0 | Live Open-Meteo weather and actual backend recommendations succeeded for nine regions. A real browser completed Bengaluru location search, live weather, form submission, results, soil and fertilizer pages. |
| Mobile layout/navigation | PASS (390 px viewport) | 0 | Responsive menu opened and Home navigation rendered; no horizontal overflow was observed in the tested viewport. |
| Browser console/geolocation | PARTIAL | N/A | No console errors were observed during the new browser workflow. Browser geolocation permission was not requested; geolocation is covered at API/unit level, not by a permission-granting browser session. |

**Overall:** NEEDS_SIGNOFF — backend/frontend tests, TypeScript, production build, nine-region live weather-to-recommendation checks, and a real-browser Bengaluru workflow passed. WeatherAPI authentication remains blocked by the provider-rejected key; browser geolocation permission was not tested.

## Frontend test evidence

The existing Node test runner reported:

```text
# tests 3
# pass 3
# fail 0
# skipped 0
```

The standalone validation result's test-output parser did not recognize Node's TAP format (`testFramework: unknown`, `parseFailed: true`). Its process exit code was 0, and the captured raw TAP output confirms the three passing tests above.

Standalone validation summary: 9 assertions passed, 0 failed, 0 skipped. The persisted result is at `frontend\.tsupgrader\runtime-validation\standalone-result.json`; the replayable plan is `frontend\.tsupgrader\runtime-validation\eval-plan.json`. The plan's TAP parser reports unknown/parse-failed, but direct `npm test` output confirms 3 passed and 0 failed.

## API integration smoke evidence

The refreshed Local Government Directory snapshot contains 36 units (28 states and 8 UTs) and 790 districts. A live LGD subdistrict lookup for Bengaluru Urban returned 5 entries. No complete village list is bundled; locality search uses Open-Meteo geocoding. The agricultural endpoint returns a source catalog only; it contains no imported state/district crop or soil records.

Live Open-Meteo district weather requests succeeded for Bengaluru, Hyderabad, Mumbai, Delhi, Jaipur, Kolkata, Chennai, Guwahati and Srinagar. Separate live geocoding/weather/`/api/recommend` requests also succeeded for all nine; each complete request returned three recommendations and four soil-analysis parameters. The prediction workflow used live temperature/humidity and a manually supplied smoke-test rainfall value; this validates API integration only, not agricultural accuracy. Mumbai's locality geocoder result did not identify a district, and the UI explicitly marks that district uncertainty. The `/api/analyze-soil` endpoint returned a result and three fertilizer type suggestions for low test inputs.

The real-browser workflow selected Karnataka/Bengaluru Urban, chose the Bengaluru search result, fetched live weather, submitted user-entered soil values and manually entered rainfall, and rendered top-three recommendations, charts, soil analysis and fertilizer suggestions. The 390 px viewport displayed the responsive menu and Home route. Browser geolocation permission remains unverified.

## WeatherAPI.com authentication diagnosis

The secure diagnostic loaded configuration through `backend/app/config.py` and made a real HTTPS request to WeatherAPI.com using Bengaluru coordinates (`12.9716,77.5946`). It printed no API key or complete request URL.

- `python-dotenv` is installed; `config.BASE_DIR` resolves to the expected backend directory and loads `backend/.env`.
- The effective key is present and non-empty. Its source is `backend/.env`; no inherited process-environment override was active. The key has no surrounding whitespace.
- Request construction is correct: `https://api.weatherapi.com/v1/forecast.json`, `key` authentication parameter, `q=latitude,longitude`, and HTTP query-parameter encoding.
- Actual provider response: **HTTP 401**, provider error code **2006**, message **“API key is invalid.”**
- The browser-coordinate `/api/weather` route was also exercised for Bengaluru and returned the expected safe HTTP 502 error derived from the upstream 401. No current temperature, humidity, weather description or forecast can be verified from WeatherAPI.com until the provider accepts the key.
- No application code change can repair a provider-rejected credential. Regenerate or reactivate the key in the WeatherAPI.com account, replace `WEATHERAPI_KEY` in `backend/.env`, then restart the backend. Do not send the key in chat or commit it.

The nationwide UI now defaults to Open-Meteo rather than automatically selecting a configured-but-rejected WeatherAPI key. WeatherAPI.com remains an explicit provider option when configured.

## Environment and remaining checks

- The portable Node runtime is stored outside the project under this session's files so the eval plan can replay with the selected Node executable.
- The app servers started for smoke checks were stopped after testing.
- OpenWeather is not configured; Open-Meteo remains available as the live fallback.
- Backend tests currently pass (57 passed); one existing Starlette/httpx deprecation warning remains.
- Geographic data is LGD-sourced names/codes only. Coordinates for the original Andhra Pradesh/Telangana districts are approximate legacy values; other district and locality coordinates require geocoding or browser location. Subdistrict service coverage depends on LGD availability; village search depends on Open-Meteo coverage.
- No nationwide soil measurements, seasonal crop calendars, agro-climatic zones or regional crop profiles were imported. The generic crop model has not been validated for nationwide use.
- Still required for complete UI sign-off: browser geolocation permission verification and testing location search/subdistrict selection across more states in the rendered form.
- No model or dependency manifest/lockfile was changed for the nationwide expansion. Geography snapshot, backend services/API/tests, frontend location/results/about pages, README and this report were updated.
