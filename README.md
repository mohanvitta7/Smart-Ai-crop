# SMART CROP

**Smart Farming Starts With Smart Decisions.**

SMART CROP is an academic crop-recommendation and soil-screening prototype with nationwide Indian state/UT and district selection. It combines supplied soil and weather inputs with a Random Forest trained on the public Kaggle Crop Recommendation dataset. Nationwide location and weather support does **not** mean the generic model has been validated for every region. This is a decision-support demonstration, not agronomic advice or a substitute for a local soil test or agricultural expert.

## Problem statement

Choosing a crop without considering soil and weather conditions can increase production risk. This project demonstrates how a classifier, simple nutrient rules, and weather information can be brought together in a web application. The supplied benchmark data is generic; it does not establish that the predictions are accurate for farms in either target state.

## Objectives and features

- Rank the three most likely dataset crop classes for seven supplied inputs.
- Explain each result using crop-specific training-data ranges and show out-of-training-range warnings.
- Summarize N, P, K and pH using the documented reference bands.
- Suggest fertilizer types for low N/P/K; never calculate quantities or application rates.
- Support all 28 Indian states and 8 Union Territories, with official district codes and names.
- Offer Open-Meteo weather lookup, optional WeatherAPI.com/OpenWeather providers, browser geolocation, locality search and manual temperature/humidity entry. Rainfall is always entered manually because the dataset's rainfall period is undocumented.
- Show model evaluation details and limitations on the About page.

## Architecture

```text
Browser (React / TypeScript)
  -> Vite development proxy (/api -> localhost:8000), or same-origin production API
  -> FastAPI request validation, official LGD geography and location search
  -> Random Forest top-three prediction + dataset profiles
  -> Soil percentile/pH rules -> fertilizer type suggestions
  -> JSON response -> results, soil and fertilizer pages

FastAPI weather endpoint -> official LGD district directory
                         -> Open-Meteo geocoding and forecast APIs
                         -> optional WeatherAPI.com or OpenWeather
```

### Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React 18, TypeScript, Tailwind CSS, Recharts, Vite |
| Backend | Python, FastAPI, Pydantic, Pandas, NumPy |
| Model | scikit-learn `RandomForestClassifier`, Joblib |
| Weather | WeatherAPI.com (optional key, current conditions and up to 7 forecast days); Open-Meteo (default); optional OpenWeather current conditions |
| Tests | pytest / FastAPI TestClient; frontend regression tests use Node's built-in test runner |

### Project layout

- `backend/app/main.py`: FastAPI endpoints, CORS and optional built-SPA serving.
- `backend/app/schemas.py`: request validation.
- `backend/app/ml/train.py`: dataset validation, training and evaluation.
- `backend/app/ml/predictor.py`: compatible model loading and top-three inference.
- `backend/app/soil.py`, `fertilizer.py`, `weather.py`, `districts.py`: domain modules.
- `backend/app/location_search.py`, `lgd_directory.py`: cached Open-Meteo place search and on-demand official LGD subdistrict lookups.
- `backend/data/`: crop recommendation CSV.
- `backend/data/india_geography.json`: refreshable official LGD state/UT and district names/codes.
- `backend/data/agricultural_sources.json`: candidate source catalog; no regional agricultural or soil records are imported.
- `backend/models/`: bundled model, profiles, soil reference ranges and evaluation metadata.
- `backend/tests/`: backend unit and API tests.
- `frontend/src/pages/`: Home, Crop Recommendation, Results, Soil Analysis, Fertilizer Recommendations and About.
- `frontend/src/lib/api.ts`: frontend-to-backend API client.
- `frontend/tests/`: frontend weather-state regression tests.

## Dataset and preprocessing

`backend/data/Crop_recommendation.csv` contains 2,200 rows, seven numeric features (`N`, `P`, `K`, temperature, humidity, pH and rainfall), and 22 crop labels (100 rows per class in the supplied copy).

Training validates the required columns, converts feature columns to numeric values, rejects missing/invalid or non-finite required values, removes duplicate feature/label rows, and requires at least two rows per class before a stratified split. The current checked-in dataset has no missing values or duplicates.

N/P/K in this benchmark are not documented as laboratory kg/ha values. The app reports them relative to dataset quartiles. The dataset does not document the rainfall aggregation period, so weather API precipitation is reference-only and is not supplied to the model.

## Machine-learning methodology and current evaluation

The training script uses a stratified 80:20 train/test split (`random_state=42`) and a 100-tree Random Forest. Inference calls `predict_proba()` and returns the top three vote shares. These are not probabilities of crop success.

The existing model was evaluated on the same deterministic held-out split; it was **not retrained** during this work. The results match the stored accuracy metadata:

| Held-out benchmark metric | Value |
|---|---:|
| Accuracy | 99.55% |
| Macro precision | 99.57% |
| Macro recall | 99.55% |
| Macro F1 | 99.55% |
| Weighted F1 | 99.55% |

The full per-class precision/recall/F1/support and the 22 x 22 confusion matrix are saved in `backend/models/metrics.json`; the About page also presents the metrics and a collapsible confusion matrix. These scores are from a random split of the generic benchmark only. They are **not regional validation** and should not be used to claim field-level performance.

The bundled Joblib model was trained with scikit-learn 1.10.0. `backend/requirements.txt` pins that version and the loader rejects incompatible metadata before deserializing. The training command refuses to overwrite an existing model unless `--force` is explicitly supplied.

## Nationwide geography and agriculture data

The local geography snapshot contains **36 administrative units (28 states and 8 Union Territories) and 790 districts**, retrieved from the Local Government Directory (LGD), Ministry of Panchayati Raj, Government of India. See `backend/data/india_geography.json` for the source URL and retrieval date. Refresh it from the public directory with:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe .\sync_india_geography.py
```

Districts load dynamically after state/UT selection. Subdistrict/taluk records are requested from LGD on demand and cached for 24 hours; the app does not bundle them. A complete local village directory is not available. Village/town search uses Open-Meteo's geocoding service and reports the returned administrative labels. If the geocoder cannot verify a district for a locality, the UI labels that uncertainty rather than inventing a match. Browser geolocation can be used independently of the selected agricultural location.

The agriculture catalog (`backend/data/agricultural_sources.json`) records the Soil Health Card portal, ICAR resources and data.gov.in as possible sources only. It imports **no** state/district crop profiles, seasonal crop calendars, agro-climatic zones or soil measurements. Dataset selection, data coverage, licensing and update dates must be verified before importing any future records. Soil source fields are user-declared provenance labels, not verified evidence or a location-based soil lookup.

## Backend API

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs` while the backend is running.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Readiness, model/version information and evaluation metrics; never returns API keys. |
| GET | `/api/locations/states` | Official Indian state and UT list, codes and source metadata. |
| GET | `/api/districts?state=` | Official district names/codes for one state/UT; without `state`, returns the full directory. |
| GET | `/api/locations/subdistricts?district_code=` | On-demand official LGD subdistrict list for a district. |
| GET | `/api/locations/search?query=&state=&district=&subdistrict=` | Open-Meteo village/town candidates and coordinates. |
| GET | `/api/agriculture/sources` | Candidate agriculture/soil source catalog and limitations. |
| GET | `/api/crops` | Crop classes loaded from the model. |
| GET | `/api/weather?state=&district=&subdistrict=&village=&provider=&latitude=&longitude=` | Weather lookup using a verified directory location, selected geocoder result or browser coordinates. |
| POST | `/api/analyze-soil` | N/P/K and pH screening plus fertilizer types. |
| POST | `/api/recommend` | Top-three predictions, explanations, soil analysis and fertilizer types. |

`POST /api/recommend` requires finite N, P, K, pH, temperature, humidity and rainfall values within the schema bounds. The state/district and weather-source fields are optional for manual entries. Invalid request bodies return 422; unknown weather districts return 404; unavailable providers return 400; upstream weather failures return 502; missing model/reference data returns 503.

## Frontend

The responsive React app has routes for Home, Crop Recommendation, Results, Soil Analysis, Fertilizer Recommendations and About. The recommendation form supports India as the country, searchable state/UT and dynamic district lists, optional subdistricts, locality search, independent browser geolocation, sample data, automatic or manual weather, range checks, loading feedback and user-visible errors. Results show crop scores, explanations, soil charts, fertilizer suggestions, declared soil provenance and weather provenance.

Manual and automatic temperature/humidity values are kept separate. Location, provider or mode changes invalidate pending weather request IDs; late responses cannot update the form. A manual submission is always marked `manual`, and automatic submissions use the currently fetched weather values.

## Security and operational notes

- CORS allows the configured frontend origins and only the API's GET/POST methods and `Content-Type` header. Set `CORS_ORIGINS` to the real frontend origin when hosting separately.
- Store `WEATHERAPI_KEY` (and, optionally, `OPENWEATHER_API_KEY`) only in `backend/.env` or the server environment. Copy `backend/.env.example` to `backend/.env` and add your WeatherAPI.com key there; never put it in React or a `VITE_` variable. `.env` is ignored by Git, and `/api/health` reports only whether each key is configured.
- The weather dashboard supports WeatherAPI.com current temperature, relative humidity, current `precip_mm`, wind speed, cloud cover, condition description/icon and provider update time, plus up to seven daily high/low temperatures, humidity, total precipitation and rain probability when the account plan returns those days. A five-minute backend cache is used; Refresh weather bypasses it. Open-Meteo remains available without a key, while OpenWeather provides current conditions only.
- Current precipitation, historical accumulation and forecast precipitation are separately labelled. Forecast or current precipitation is never substituted for the model's rainfall input: the dataset's rainfall period is undocumented, so rainfall remains manually entered. Automatic weather supplies only current temperature and humidity to crop prediction; manual entry remains available.
- Weather HTTP requests have a 10-second timeout and user-safe errors. Geocoding uses exact administrative-name matching (including known state aliases) to avoid using a similarly prefixed but unrelated district. When locality or district matching is not established, use a selected geocoder result, browser location or manual weather entry rather than assuming a match.
- Joblib model files are pickle-based. Only load model artifacts from a trusted source and restrict write access to the model directory.
- This is a local demonstration app, not an authenticated public service. Add deployment-appropriate rate limiting and operations controls before exposing it broadly; no authentication infrastructure is needed for the classroom demo.

## Installation and execution

### Prerequisites

- Python 3.12 or newer (required by the pinned scikit-learn 1.10.0 model runtime).
- Node.js 18 or newer and npm.
- Internet access for automatic weather lookups; manual weather entry works without it.

### Backend (PowerShell)

```powershell
Set-Location backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

The trained model and metadata are included, so training is not required for the first run. If the model is missing, run:

```powershell
.\.venv\Scripts\python.exe train_model.py
```

To deliberately retrain and replace an existing model after reviewing the data and evaluation:

```powershell
.\.venv\Scripts\python.exe train_model.py --force
```

### Frontend development (second terminal)

```powershell
Set-Location frontend
npm ci
npm test
npm run dev
```

Open `http://localhost:5173`. Vite forwards `/api` requests to `http://127.0.0.1:8000`.

### Tests and production build

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q

Set-Location ..\frontend
npm test
npm run build
```

For a single-process demo, build the frontend, then run Uvicorn from `backend`; FastAPI serves `frontend/dist` when that directory exists:

```powershell
Set-Location frontend
npm ci
npm run build

Set-Location ..\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Open `http://127.0.0.1:8000`.

For split hosting, set `VITE_API_URL` to the backend URL when building the frontend and configure the backend's `CORS_ORIGINS` with the deployed frontend origin. The OpenWeather key, if used, belongs only in the backend environment.

## Testing status

Backend validation: `.\.venv\Scripts\python.exe -m pytest -q` completed with **57 passed** and one existing Starlette/httpx deprecation warning. The suite covers dataset validation/metrics, model loading and top-three predictions, input validation, geography endpoints and filtering, soil/fertilizer logic, CORS preflight, and weather error/success cases.

Live Open-Meteo district weather and weather-to-recommendation requests were checked for Bengaluru, Hyderabad, Mumbai, Delhi, Jaipur, Kolkata, Chennai, Guwahati and Srinagar. A real-browser Bengaluru workflow selected a locality, fetched weather, submitted the form, and rendered results, soil analysis and fertilizer suggestions. A 390 px viewport and mobile navigation were checked. Browser geolocation permission was not requested. Mumbai's geocoder result did not identify its administrative district, which the UI reports. Live upstream availability can change.

WeatherAPI.com requires a valid server-side key and may be unavailable due to provider/account restrictions; Open-Meteo is the no-key default. Do not treat API configuration as proof of provider authentication.

Frontend validation: `npm test` passed **3 tests**, `npx tsc --noEmit` passed, and `npm run build` passed. Six SPA paths were probed, and the end-to-end browser workflow exercised recommendation results and supporting charts; route status alone is not treated as proof of rendering.

## Limitations and future enhancements

- The generic Kaggle benchmark has not been validated for any state/UT-specific farming practice or field-level recommendation. Nationwide geography does not imply nationwide model accuracy.
- The 790-district LGD snapshot supplies names and codes, not coordinates. Existing AP/Telangana coordinates are approximate; other locations depend on geocoding or browser coordinates. Weather may not represent a particular field.
- The current geography snapshot has no bundled village records. Subdistrict data is an on-demand LGD lookup and village/town results depend on Open-Meteo coverage.
- No structured nationwide crop, seasonal, agro-climatic or soil-measurement dataset has been imported.
- Rainfall period, field-specific soil sampling, seasonality and regional crop practices are not established by this dataset.
- Fertilizer recommendations are simple type mappings only; there are no quantities, yield, irrigation, disease, sensor or seasonal recommendations.
- Scores are classifier vote shares, not probabilities of crop success.
- The Streamlit interface in the original proposal was replaced by React + FastAPI while retaining the project's domain modules and dataset.

Potential future work: collect consented regional agronomic data; define and validate a region-aware evaluation protocol; add season-specific recommendations only with authoritative inputs; automate browser E2E coverage including geolocation permission; and track reproducible model/data provenance.
