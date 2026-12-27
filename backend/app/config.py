"""Central configuration. Secrets come from environment variables only."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_PATH = Path(os.getenv("DATASET_PATH", BASE_DIR / "data" / "Crop_recommendation.csv"))
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", BASE_DIR / "data" / "smartcrop.db"))

_raw_db_url = os.getenv("DATABASE_URL", "").strip()
if _raw_db_url.startswith("postgres://"):
    _raw_db_url = "postgresql+psycopg://" + _raw_db_url[len("postgres://"):]
elif _raw_db_url.startswith("postgresql://") and "+psycopg" not in _raw_db_url:
    _raw_db_url = "postgresql+psycopg://" + _raw_db_url[len("postgresql://"):]

DATABASE_URL = _raw_db_url or f"sqlite:///{DATABASE_PATH.as_posix()}"
IS_RENDER = os.getenv("RENDER", "").strip().lower() in ("1", "true", "yes")

MODEL_DIR = BASE_DIR / "models"
MODEL_PATH = MODEL_DIR / "crop_rf_model.joblib"
XGB_MODEL_PATH = MODEL_DIR / "crop_xgb_model.joblib"
MODEL_COMPARISON_PATH = MODEL_DIR / "model_comparison.json"
METRICS_PATH = MODEL_DIR / "metrics.json"
PROFILES_PATH = MODEL_DIR / "crop_profiles.json"
SOIL_REF_PATH = MODEL_DIR / "soil_reference.json"
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"

CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,https://smartcrop-web-beige.vercel.app",
    ).split(",")
    if o.strip()
]

ENABLE_SCHEDULER = os.getenv("ENABLE_SCHEDULER", "true").strip().lower() in ("1", "true", "yes")
SCHEDULER_INTERVAL_MINUTES = int(os.getenv("SCHEDULER_INTERVAL_MINUTES", "15"))
DAILY_SYNC_HOUR_IST = int(os.getenv("DAILY_SYNC_HOUR_IST", "5"))
DAILY_SYNC_MINUTE_IST = int(os.getenv("DAILY_SYNC_MINUTE_IST", "0"))
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
HTTP_TIMEOUT_SECONDS = float(os.getenv("HTTP_TIMEOUT_SECONDS", "12.0"))


def openweather_key() -> str | None:
    """Return the OpenWeather key from the environment, or None. Never log or return it."""
    return os.getenv("OPENWEATHER_API_KEY", "").strip() or None


def weatherapi_key() -> str | None:
    """Return the WeatherAPI.com key from the environment, or None. Never log or return it."""
    return os.getenv("WEATHERAPI_KEY", "").strip() or None


def data_gov_in_key() -> str | None:
    """Return the data.gov.in API key (for Agmarknet mandi prices), or None."""
    return os.getenv("DATA_GOV_IN_API_KEY", "").strip() or None


def agmarknet_resource_id() -> str:
    """Return the configured data.gov.in AGMARKNET resource ID."""
    return os.getenv("AGMARKNET_RESOURCE_ID", "35985678-0d79-46b4-9ed6-6f13308a1d24").strip() or "35985678-0d79-46b4-9ed6-6f13308a1d24"


def imd_api_token() -> str | None:
    """Return the IMD API bearer token if configured (requires IP whitelisting)."""
    return os.getenv("IMD_API_TOKEN", "").strip() or None


def admin_api_key() -> str | None:
    """Return the server-side Admin API key for protected sync/admin endpoints."""
    return os.getenv("ADMIN_API_KEY", "").strip() or None


def is_postgres() -> bool:
    return DATABASE_URL.startswith("postgresql") or DATABASE_URL.startswith("postgres")

