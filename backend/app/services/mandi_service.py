"""Nationwide Agricultural Mandi Price Intelligence Service.

Primary Government Source:
  AGMARKNET Variety-wise Daily Market Prices (data.gov.in)
  Resource ID: 35985678-0d79-46b4-9ed6-6f13308a1d24
  Endpoint:    https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24

Guarantees:
- Never fabricates market prices or village mappings.
- Preserves original government commodity, variety, and grade names.
- Never interpolates missing daily observations in historical charts.
- Distinguishes market arrival date from fetch timestamp and freshness status.
"""
import csv
from datetime import date, datetime, timedelta, timezone
import io
import math
import time
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config, districts as districts_mod
from app.db.models import MarketCommodity, MarketLocation, MarketPrice, MarketSyncLog

IST = ZoneInfo("Asia/Kolkata")
SOURCE_LABEL = "AGMARKNET (data.gov.in)"

# Canonical crop normalization rules (government name -> normalized name + aliases + category)
COMMODITY_RULES: list[tuple[str, str, list[str], str]] = [
    ("paddy", "Rice / Paddy", ["rice", "paddy", "dhan", "basmati", "sona masuri"], "cereal"),
    ("rice", "Rice / Paddy", ["rice", "paddy", "dhan"], "cereal"),
    ("wheat", "Wheat", ["wheat", "gehun"], "cereal"),
    ("maize", "Maize", ["maize", "corn", "makka"], "cereal"),
    ("tomato", "Tomato", ["tomato", "tamatar"], "vegetable"),
    ("onion", "Onion", ["onion", "pyaz", "ullipaya"], "vegetable"),
    ("potato", "Potato", ["potato", "aloo"], "vegetable"),
    ("cotton", "Cotton", ["cotton", "kapas"], "fiber"),
    ("chilli", "Chilli", ["chilli", "chillies", "mirchi", "dry chillies", "green chilli"], "spice"),
    ("groundnut", "Groundnut", ["groundnut", "peanut", "moongfali", "verusenaga"], "oilseed"),
    ("turmeric", "Turmeric", ["turmeric", "haldi", "pasupu"], "spice"),
    ("soyabean", "Soybean", ["soybean", "soyabean", "soya"], "oilseed"),
    ("soybean", "Soybean", ["soybean", "soyabean", "soya"], "oilseed"),
    ("bengal gram", "Bengal Gram", ["bengal gram", "chana", "chickpea", "gram"], "pulse"),
    ("arhar", "Red Gram", ["red gram", "arhar", "tur", "pigeonpea", "kandi"], "pulse"),
    ("tur", "Red Gram", ["red gram", "arhar", "tur"], "pulse"),
    ("red gram", "Red Gram", ["red gram", "arhar", "tur"], "pulse"),
    ("green gram", "Green Gram", ["green gram", "moong", "mungbean", "pesalu"], "pulse"),
    ("moong", "Green Gram", ["green gram", "moong", "mungbean"], "pulse"),
    ("black gram", "Black Gram", ["black gram", "urad", "minumulu"], "pulse"),
    ("sunflower", "Sunflower", ["sunflower"], "oilseed"),
    ("sesamum", "Sesame", ["sesame", "sesamum", "til", "gingelly"], "oilseed"),
]


def normalize_commodity(raw: str) -> tuple[str, list[str], str]:
    cleaned = (raw or "").strip()
    low = cleaned.lower()
    for token, norm, aliases, cat in COMMODITY_RULES:
        if token in low:
            return norm, aliases, cat
    return cleaned, [low] if low else [], "other"


def parse_arrival_date(raw: str | None) -> tuple[date | None, str | None]:
    """Parse AGMARKNET DD/MM/YYYY, YYYY-MM-DD, or DD-MM-YYYY into (date, ISO YYYY-MM-DD)."""
    if not raw:
        return None, None
    s = raw.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            d = datetime.strptime(s, fmt).date()
            return d, d.isoformat()
        except ValueError:
            continue
    return None, None


def _to_float(val) -> float | None:
    if val is None or val == "":
        return None
    try:
        num = float(str(val).replace(",", "").strip())
        if not math.isfinite(num) or num < 0:
            return None
        return round(num, 2)
    except (TypeError, ValueError):
        return None


def classify_freshness(latest_arrival: date | None, last_sync_status: str | None) -> str:
    if latest_arrival is None:
        return "Synchronization failed" if last_sync_status in ("failed", "auth_required") else "Awaiting new market data"
    today_ist = datetime.now(IST).date()
    age_days = (today_ist - latest_arrival).days
    if age_days <= 1:
        return "Latest available"
    if age_days <= 3:
        return "Awaiting new market data"
    return "Delayed market data"


_STATE_ALIASES: dict[str, str] = {
    "nct of delhi": "Delhi",
    "chattisgarh": "Chhattisgarh",
    "andaman and nicobar": "Andaman and Nicobar Islands",
    "pondicherry": "Puducherry",
    "orissa": "Odisha",
    "uttrakhand": "Uttarakhand",
    "jammu & kashmir": "Jammu and Kashmir",
    "dadra & nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
}


def normalize_state_name(state: str) -> str:
    s = state.strip()
    return _STATE_ALIASES.get(s.lower(), s)


_DISTRICT_ALIASES: dict[str, str] = {
    "chittor": "Chittoor",
    "anantapur": "Ananthapuramu",
}


def normalize_district_name(district: str | None) -> str | None:
    if not district:
        return None
    d = district.strip()
    return _DISTRICT_ALIASES.get(d.lower(), d)


def _upsert_price_record(db: Session, rec: dict, source: str, quality_status: str, now_utc: datetime) -> str:
    """Validate and upsert one market price record + MarketLocation + MarketCommodity.

    Returns 'inserted', 'updated', 'duplicate', or 'invalid'.
    """
    state = normalize_state_name(rec.get("State") or rec.get("state") or rec.get("state_name") or "")
    district = normalize_district_name(rec.get("District") or rec.get("district") or rec.get("district_name"))
    city = (rec.get("City") or rec.get("city") or "").strip() or None
    village = (rec.get("Village") or rec.get("village") or "").strip() or None
    market = (rec.get("Market") or rec.get("market") or rec.get("market_name") or "").strip()
    commodity = (rec.get("Commodity") or rec.get("commodity") or "").strip()
    variety = (rec.get("Variety") or rec.get("variety") or "FAQ").strip() or "FAQ"
    grade = (rec.get("Grade") or rec.get("grade") or "FAQ").strip() or "FAQ"
    raw_date = rec.get("Arrival_Date") or rec.get("arrival_date") or rec.get("price_date") or rec.get("Price Date")
    arr_date, iso_date = parse_arrival_date(str(raw_date) if raw_date is not None else None)

    min_p = _to_float(rec.get("Min_Price") if "Min_Price" in rec else (rec.get("min_price") or rec.get("Min Price")))
    max_p = _to_float(rec.get("Max_Price") if "Max_Price" in rec else (rec.get("max_price") or rec.get("Max Price")))
    mod_p = _to_float(rec.get("Modal_Price") if "Modal_Price" in rec else (rec.get("modal_price") or rec.get("Modal Price")))

    if not (state and market and commodity and arr_date and iso_date):
        return "invalid"
    if mod_p is None and min_p is None and max_p is None:
        return "invalid"

    norm_name, aliases, cat = normalize_commodity(commodity)

    # Upsert MarketCommodity
    comm_row = db.scalar(select(MarketCommodity).where(MarketCommodity.commodity == commodity))
    if comm_row is None:
        db.add(MarketCommodity(commodity=commodity, normalized_name=norm_name, aliases_json=aliases, category=cat))
        db.flush()

    # Upsert MarketLocation (never invent village if absent)
    loc_row = db.scalar(
        select(MarketLocation).where(
            MarketLocation.state == state,
            MarketLocation.district == district,
            MarketLocation.market == market,
        )
    )
    if loc_row is None:
        lat, lon = (None, None)
        if district:
            d_info = districts_mod.find_district(state, district)
            if d_info:
                lat, lon = d_info.get("lat"), d_info.get("lon")
        db.add(MarketLocation(state=state, district=district, city=city, village=village, market=market, lat=lat, lon=lon, source=source))
        db.flush()

    # Upsert MarketPrice preserving exact variety & grade
    existing = db.scalar(
        select(MarketPrice).where(
            MarketPrice.state_name == state,
            MarketPrice.market_name == market,
            MarketPrice.commodity == commodity,
            MarketPrice.variety == variety,
            MarketPrice.grade == grade,
            MarketPrice.price_date == iso_date,
            MarketPrice.source == source,
        )
    )
    if existing is None:
        try:
            with db.begin_nested():
                db.add(
                    MarketPrice(
                        state_name=state,
                        district_name=district,
                        city=city,
                        village=village,
                        market_name=market,
                        commodity=commodity,
                        normalized_commodity=norm_name,
                        variety=variety,
                        grade=grade,
                        min_price_inr=min_p,
                        max_price_inr=max_p,
                        modal_price_inr=mod_p,
                        unit="INR/quintal",
                        price_date=iso_date,
                        arrival_date=arr_date,
                        source=source,
                        geo_resolution="mandi",
                        quality_status=quality_status,
                        source_published_at=datetime.combine(arr_date, datetime.min.time(), tzinfo=timezone.utc),
                        retrieved_at=now_utc,
                    )
                )
                db.flush()
            return "inserted"
        except IntegrityError:
            return "duplicate"

    if (
        existing.min_price_inr != min_p
        or existing.max_price_inr != max_p
        or existing.modal_price_inr != mod_p
    ):
        existing.min_price_inr = min_p
        existing.max_price_inr = max_p
        existing.modal_price_inr = mod_p
        existing.retrieved_at = now_utc
        existing.quality_status = quality_status
        return "updated"

    return "duplicate"


def sync_agmarknet_prices(
    db: Session,
    state: str | None = None,
    page_size: int = 2000,
    max_pages: int = 10,
    arrival_dates: list[date] | None = None,
) -> dict:
    """Sync AGMARKNET variety-wise daily prices from data.gov.in with pagination & backoff.

    By default, queries today and yesterday (IST) via filters[Arrival_Date] so the
    83.9M-row dataset returns latest nationwide prices rather than 2006 archive rows.
    """
    resource_id = config.agmarknet_resource_id()
    key = config.data_gov_in_key()
    started = datetime.now(timezone.utc)
    state_label = state or "ALL_INDIA"

    if not key:
        msg = (
            f"DATA_GOV_IN_API_KEY is not configured. Official resource {resource_id} requires a free data.gov.in API key. "
            "Fake market prices are never generated."
        )
        db.add(
            MarketSyncLog(
                state_name=state_label,
                resource_id=resource_id,
                status="auth_required",
                error_message=msg,
                started_at=started,
                finished_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        return {"status": "auth_required", "resource_id": resource_id, "state": state_label, "message": msg}

    url = f"https://api.data.gov.in/resource/{resource_id}"
    fetched = 0
    inserted = 0
    updated = 0
    dups = 0
    latest_date: date | None = None
    last_http: int | None = None
    err_msg: str | None = None

    today_ist = datetime.now(IST).date()
    target_dates = arrival_dates if arrival_dates is not None else [today_ist, today_ist - timedelta(days=1)]

    for arr_d in target_dates:
        d_str = arr_d.strftime("%d/%m/%Y")
        for page in range(max_pages):
            offset = page * page_size
            params: dict = {
                "api-key": key,
                "format": "json",
                "limit": page_size,
                "offset": offset,
                "filters[Arrival_Date]": d_str,
            }
            if state:
                params["filters[State]"] = state

            resp = None
            for attempt in range(3):
                try:
                    r = httpx.get(
                        url,
                        params=params,
                        headers={"User-Agent": "SmartCropAI/2.0", "Accept": "application/json"},
                        timeout=35.0,
                    )
                    last_http = r.status_code
                    if r.status_code == 429:
                        time.sleep(1.5 * (2 ** attempt))
                        continue
                    resp = r
                    break
                except httpx.HTTPError as exc:
                    err_msg = type(exc).__name__
                    if attempt < 2:
                        time.sleep(0.5 * (2 ** attempt))

            if resp is None:
                err_msg = err_msg or "Upstream connection failed"
                break
            if resp.status_code in (401, 403):
                err_msg = f"data.gov.in rejected credentials (HTTP {resp.status_code})."
                break
            if resp.status_code != 200:
                err_msg = f"data.gov.in returned HTTP {resp.status_code}."
                break

            body = resp.json()
            records = body.get("records") or []
            if not records:
                break
            fetched += len(records)

            now_utc = datetime.now(timezone.utc)
            for rec in records:
                outcome = _upsert_price_record(db, rec, SOURCE_LABEL, "HISTORICAL", now_utc)
                if outcome == "inserted":
                    inserted += 1
                elif outcome == "updated":
                    updated += 1
                elif outcome == "duplicate":
                    dups += 1
                _, iso_d = parse_arrival_date(str(rec.get("Arrival_Date") or rec.get("arrival_date") or ""))
                if iso_d:
                    d_obj = date.fromisoformat(iso_d)
                    if latest_date is None or d_obj > latest_date:
                        latest_date = d_obj

            db.commit()
            if len(records) < page_size:
                break

    finished = datetime.now(timezone.utc)
    if err_msg and fetched == 0:
        status = "auth_required" if last_http in (401, 403) else "failed"
    elif err_msg:
        status = "partial"
    else:
        status = "success"

    db.add(
        MarketSyncLog(
            state_name=state_label,
            resource_id=resource_id,
            status=status,
            records_fetched=fetched,
            records_inserted=inserted,
            records_updated=updated,
            duplicates_skipped=dups,
            latest_arrival_date=latest_date.isoformat() if latest_date else None,
            http_status=last_http,
            error_message=err_msg,
            started_at=started,
            finished_at=finished,
        )
    )
    db.commit()

    return {
        "status": status,
        "resource_id": resource_id,
        "state": state_label,
        "records_fetched": fetched,
        "records_inserted": inserted,
        "records_updated": updated,
        "duplicates_skipped": dups,
        "latest_arrival_date": latest_date.isoformat() if latest_date else None,
        "http_status": last_http,
        "error_message": err_msg,
    }


# ---------------------------------------------------------------------------
# Geographical & Commodity Selectors
# ---------------------------------------------------------------------------
def get_geo_states(db: Session) -> list[dict]:
    all_states = districts_mod.list_states()
    counts = dict(
        db.execute(
            select(MarketPrice.state_name, func.count(MarketPrice.id)).group_by(MarketPrice.state_name)
        ).all()
    )
    return [
        {
            "code": s["code"],
            "name": s["name"],
            "type": s["type"],
            "price_record_count": int(counts.get(s["name"], 0)),
        }
        for s in all_states
    ]


def get_geo_districts(db: Session, state: str) -> list[dict]:
    official = districts_mod.list_districts_for_state(state) or []
    counts = dict(
        db.execute(
            select(MarketPrice.district_name, func.count(MarketPrice.id))
            .where(func.lower(MarketPrice.state_name) == state.lower())
            .group_by(MarketPrice.district_name)
        ).all()
    )
    seen = set()
    out = []
    for d in official:
        seen.add(d["name"].lower())
        out.append({"code": d["code"], "name": d["name"], "lat": d["lat"], "lon": d["lon"], "price_record_count": int(counts.get(d["name"], 0))})
    for d_name, cnt in counts.items():
        if d_name and d_name.lower() not in seen:
            out.append({"code": None, "name": d_name, "lat": None, "lon": None, "price_record_count": int(cnt)})
    out.sort(key=lambda x: x["name"])
    return out


def get_geo_cities(db: Session, state: str | None = None, district: str | None = None) -> list[str]:
    q = select(MarketPrice.city).where(MarketPrice.city.is_not(None))
    if state:
        q = q.where(func.lower(MarketPrice.state_name) == state.lower())
    if district:
        d_low = district.strip().lower()
        d_variants = {d_low}
        for k_alias, v_norm in _DISTRICT_ALIASES.items():
            if d_low == v_norm.lower() or d_low == k_alias:
                d_variants.add(k_alias)
                d_variants.add(v_norm.lower())
        q = q.where(func.lower(MarketPrice.district_name).in_(list(d_variants)))
    rows = db.scalars(q.distinct().order_by(MarketPrice.city)).all()
    return [r for r in rows if r]


def get_geo_markets(db: Session, state: str | None = None, district: str | None = None, city: str | None = None) -> list[dict]:
    q = select(MarketPrice.market_name, MarketPrice.district_name, MarketPrice.state_name, MarketPrice.city).distinct()
    if state:
        q = q.where(func.lower(MarketPrice.state_name) == state.lower())
    if district:
        d_low = district.strip().lower()
        d_variants = {d_low}
        for k_alias, v_norm in _DISTRICT_ALIASES.items():
            if d_low == v_norm.lower() or d_low == k_alias:
                d_variants.add(k_alias)
                d_variants.add(v_norm.lower())
        q = q.where(func.lower(MarketPrice.district_name).in_(list(d_variants)))
    if city:
        q = q.where(func.lower(MarketPrice.city) == city.lower())
    rows = db.execute(q.order_by(MarketPrice.market_name)).all()
    return [{"market": m, "district": d, "state": s, "city": c} for m, d, s, c in rows]


def get_commodities(db: Session, search: str | None = None) -> dict:
    q = select(
        MarketPrice.commodity,
        MarketPrice.normalized_commodity,
        MarketPrice.variety,
        MarketPrice.grade,
        func.count(MarketPrice.id),
    ).group_by(MarketPrice.commodity, MarketPrice.normalized_commodity, MarketPrice.variety, MarketPrice.grade)

    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(or_(MarketPrice.commodity.ilike(like), MarketPrice.normalized_commodity.ilike(like), MarketPrice.variety.ilike(like)))

    rows = db.execute(q.order_by(MarketPrice.commodity, MarketPrice.variety)).all()

    by_comm: dict[str, dict] = {}
    for comm, norm, var, grade, cnt in rows:
        norm_disp = norm or normalize_commodity(comm)[0]
        entry = by_comm.setdefault(
            comm,
            {"commodity": comm, "normalized_name": norm_disp, "varieties": set(), "grades": set(), "record_count": 0},
        )
        entry["varieties"].add(var)
        entry["grades"].add(grade)
        entry["record_count"] += int(cnt)

    # Also include registered MarketCommodity metadata (e.g. aliases)
    meta = {m.commodity: m for m in db.scalars(select(MarketCommodity)).all()}
    items = []
    for comm, info in by_comm.items():
        m = meta.get(comm)
        items.append({
            "commodity": comm,
            "normalized_name": info["normalized_name"],
            "aliases": m.aliases_json if m else [],
            "category": m.category if m else "other",
            "varieties": sorted(info["varieties"]),
            "grades": sorted(info["grades"]),
            "record_count": info["record_count"],
        })
    return {"count": len(items), "commodities": items}


# ---------------------------------------------------------------------------
# Price Table, Two Top-5 Rankings, History, Comparison & Nearby
# ---------------------------------------------------------------------------
# Canonical crop filter groups so searching a crop matches its true AGMARKNET variants
# without accidentally mixing distinct crops (e.g. Bengal Gram vs Green/Black/Red Gram).
COMMODITY_FILTER_ALIASES: dict[str, tuple[str, list[str]]] = {
    "chilli": ("Chilli", ["chilli", "chillies"]),
    "chillies": ("Chilli", ["chilli", "chillies"]),
    "dry chillies": ("Chilli", ["dry chillies"]),
    "green chilli": ("Chilli", ["green chilli"]),
    "paddy": ("Rice / Paddy", ["paddy"]),
    "dhan": ("Rice / Paddy", ["paddy", "dhan"]),
    "rice": ("Rice / Paddy", ["rice", "paddy"]),
    "rice / paddy": ("Rice / Paddy", ["rice", "paddy"]),
    "bengal gram": ("Bengal Gram", ["bengal gram", "gram raw"]),
    "gram": ("Bengal Gram", ["bengal gram", "gram raw"]),
    "chickpea": ("Bengal Gram", ["bengal gram", "gram raw"]),
    "chana": ("Bengal Gram", ["bengal gram", "chana"]),
    "groundnut": ("Groundnut", ["groundnut"]),
    "groundnut pods": ("Groundnut", ["groundnut"]),
    "peanut": ("Groundnut", ["groundnut"]),
    "red gram": ("Red Gram", ["red gram", "arhar", "tur"]),
    "pigeonpeas": ("Red Gram", ["red gram", "arhar", "tur"]),
    "green gram": ("Green Gram", ["green gram", "moong"]),
    "mungbean": ("Green Gram", ["green gram", "moong"]),
    "black gram": ("Black Gram", ["black gram", "urad"]),
    "blackgram": ("Black Gram", ["black gram", "urad"]),
    "soyabean": ("Soybean", ["soybean", "soyabean"]),
    "soybean": ("Soybean", ["soybean", "soyabean"]),
}


def _apply_filters(
    q,
    state=None,
    district=None,
    city=None,
    village=None,
    market=None,
    commodity=None,
    variety=None,
    grade=None,
    search=None,
    date_range: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    latest_anchor: date | None = None,
):
    if state:
        q = q.where(func.lower(MarketPrice.state_name) == state.lower())
    if district:
        d_low = district.strip().lower()
        d_variants = {d_low}
        for k_alias, v_norm in _DISTRICT_ALIASES.items():
            if d_low == v_norm.lower() or d_low == k_alias:
                d_variants.add(k_alias)
                d_variants.add(v_norm.lower())
        q = q.where(func.lower(MarketPrice.district_name).in_(list(d_variants)))
    if city:
        q = q.where(func.lower(MarketPrice.city) == city.lower())
    if village:
        q = q.where(func.lower(MarketPrice.village) == village.lower())
    if market:
        q = q.where(func.lower(MarketPrice.market_name) == market.lower())
    if commodity:
        c_low = commodity.strip().lower()
        alias_entry = COMMODITY_FILTER_ALIASES.get(c_low)
        if alias_entry:
            norm_target, tokens = alias_entry
            clauses = [func.lower(MarketPrice.commodity) == c_low]
            for tok in tokens:
                clauses.append(MarketPrice.commodity.ilike(f"%{tok}%"))
            if c_low in ("rice / paddy", "chilli", "groundnut", "bengal gram", "red gram", "green gram", "black gram", "soybean"):
                clauses.append(func.lower(MarketPrice.normalized_commodity) == norm_target.lower())
            q = q.where(or_(*clauses))
        else:
            q = q.where(
                or_(
                    func.lower(MarketPrice.commodity) == c_low,
                    func.lower(MarketPrice.normalized_commodity) == c_low,
                    MarketPrice.commodity.ilike(f"%{commodity.strip()}%"),
                )
            )
    if variety:
        q = q.where(func.lower(MarketPrice.variety) == variety.lower())
    if grade:
        q = q.where(func.lower(MarketPrice.grade) == grade.lower())
    if search and search.strip():
        lk = f"%{search.strip()}%"
        q = q.where(or_(MarketPrice.market_name.ilike(lk), MarketPrice.commodity.ilike(lk), MarketPrice.variety.ilike(lk), MarketPrice.district_name.ilike(lk)))
    if date_range == "latest" and latest_anchor is not None:
        q = q.where(MarketPrice.arrival_date == latest_anchor)
    elif date_range in ("7d", "30d", "90d") and latest_anchor is not None:
        span = int(date_range[:-1])
        q = q.where(MarketPrice.arrival_date >= (latest_anchor - timedelta(days=span - 1)))
    if start_date is not None:
        q = q.where(MarketPrice.arrival_date >= start_date)
    if end_date is not None:
        q = q.where(MarketPrice.arrival_date <= end_date)
    return q


# Official CACP / Govt of India Minimum Support Price (MSP) reference rates (INR/quintal, 2024-25/2025-26)
MSP_INR_PER_QTL: dict[str, float] = {
    "Rice / Paddy": 2300.0,
    "Wheat": 2425.0,
    "Maize": 2225.0,
    "Cotton": 7121.0,
    "Groundnut": 6783.0,
    "Red Gram": 7550.0,
    "Green Gram": 8682.0,
    "Bengal Gram": 5650.0,
    "Soybean": 4892.0,
    "Jowar": 3371.0,
    "Bajra": 2625.0,
}


def _serialize_price(p: MarketPrice, latest_global: date | None = None) -> dict:
    arr = p.arrival_date or parse_arrival_date(p.price_date)[0]
    stale = bool(latest_global and arr and (latest_global - arr).days > 3)
    norm_comm = p.normalized_commodity or normalize_commodity(p.commodity)[0]
    msp = MSP_INR_PER_QTL.get(norm_comm)
    msp_diff = round(p.modal_price_inr - msp, 2) if (msp is not None and p.modal_price_inr is not None) else None
    return {
        "id": p.id,
        "state": p.state_name,
        "district": p.district_name,
        "city": p.city,
        "village": p.village,
        "market": p.market_name,
        "commodity": p.commodity,
        "normalized_commodity": norm_comm,
        "variety": p.variety,
        "grade": p.grade,
        "min_price_inr": p.min_price_inr,
        "max_price_inr": p.max_price_inr,
        "modal_price_inr": p.modal_price_inr,
        "msp_inr": msp,
        "msp_diff_inr": msp_diff,
        "price_unit": p.unit,
        "arrival_date": p.price_date,
        "fetched_at": p.retrieved_at.isoformat() if p.retrieved_at else None,
        "source": p.source,
        "is_stale": stale,
    }


def list_market_prices(
    db: Session,
    *,
    state: str | None = None,
    district: str | None = None,
    city: str | None = None,
    village: str | None = None,
    market: str | None = None,
    commodity: str | None = None,
    variety: str | None = None,
    grade: str | None = None,
    search: str | None = None,
    date_range: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    sort_by: str = "date_desc",
    page: int = 1,
    page_size: int = 25,
) -> dict:
    latest_arr = db.scalar(select(func.max(MarketPrice.arrival_date)))
    q = _apply_filters(
        select(MarketPrice),
        state, district, city, village, market, commodity, variety, grade, search,
        date_range=date_range, start_date=start_date, end_date=end_date, latest_anchor=latest_arr,
    )
    total = int(db.scalar(select(func.count()).select_from(q.subquery())) or 0)

    # Backend-computed summary across the filtered dataset (not just the current page)
    valid_subq = q.where(MarketPrice.modal_price_inr.is_not(None), MarketPrice.modal_price_inr > 0).subquery()
    stats_row = db.execute(
        select(
            func.max(valid_subq.c.modal_price_inr),
            func.min(valid_subq.c.modal_price_inr),
            func.avg(valid_subq.c.modal_price_inr),
        )
    ).first()
    highest_modal = round(float(stats_row[0]), 2) if stats_row and stats_row[0] is not None else None
    lowest_modal = round(float(stats_row[1]), 2) if stats_row and stats_row[1] is not None else None
    avg_modal = round(float(stats_row[2]), 2) if stats_row and stats_row[2] is not None else None

    local_price = None
    if district:
        local_q = _apply_filters(
            select(MarketPrice),
            state, district, None, None, None, commodity, variety, grade, None,
            date_range=date_range, start_date=start_date, end_date=end_date, latest_anchor=latest_arr,
        ).where(MarketPrice.modal_price_inr.is_not(None), MarketPrice.modal_price_inr > 0).order_by(desc(MarketPrice.arrival_date)).limit(1)
        loc_row = db.scalars(local_q).first()
        if loc_row and loc_row.modal_price_inr is not None:
            local_price = round(float(loc_row.modal_price_inr), 2)

    order_map = {
        "modal_desc": [desc(MarketPrice.modal_price_inr), desc(MarketPrice.price_date)],
        "modal_asc": [asc(MarketPrice.modal_price_inr), desc(MarketPrice.price_date)],
        "market_asc": [asc(MarketPrice.market_name), desc(MarketPrice.price_date)],
        "date_desc": [desc(MarketPrice.price_date), desc(MarketPrice.modal_price_inr)],
    }
    q = q.order_by(*order_map.get(sort_by, order_map["date_desc"]))
    q = q.offset((page - 1) * page_size).limit(page_size)
    rows = db.scalars(q).all()

    last_log = db.scalars(select(MarketSyncLog).order_by(desc(MarketSyncLog.started_at)).limit(1)).first()
    freshness = classify_freshness(latest_arr, last_log.status if last_log else None)

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, math.ceil(total / page_size)) if total else 1,
        "freshness_status": freshness,
        "latest_arrival_date": latest_arr.isoformat() if latest_arr else None,
        "last_successful_fetch": last_log.finished_at.isoformat() if last_log and last_log.finished_at else None,
        "source": SOURCE_LABEL,
        "summary": {
            "highest_modal_price": highest_modal,
            "lowest_modal_price": lowest_modal,
            "average_modal_price": avg_modal,
            "local_district_price": local_price,
            "price_difference": round(highest_modal - local_price, 2) if (highest_modal is not None and local_price is not None) else None,
        },
        "items": [_serialize_price(r, latest_arr) for r in rows],
    }


def _is_valid_price_row(r: MarketPrice) -> bool:
    if r.modal_price_inr is None or r.modal_price_inr <= 0:
        return False
    if r.min_price_inr is not None and r.min_price_inr > r.modal_price_inr:
        return False
    if r.max_price_inr is not None and r.modal_price_inr > r.max_price_inr:
        return False
    return True


def _top_ranked_markets(
    db: Session,
    *,
    state: str | None,
    commodity: str | None,
    variety: str | None,
    grade: str | None,
    limit: int = 5,
) -> dict:
    """Rank Top 5 highest-paying distinct districts using latest valid comparable observations."""
    q = _apply_filters(select(MarketPrice), state=state, commodity=commodity, variety=variety, grade=grade)
    q = q.where(MarketPrice.modal_price_inr.is_not(None), MarketPrice.modal_price_inr > 0).order_by(
        desc(MarketPrice.arrival_date), desc(MarketPrice.modal_price_inr)
    )
    rows = [r for r in db.scalars(q.limit(5000)).all() if _is_valid_price_row(r)]

    latest_global = max(
        (r.arrival_date or parse_arrival_date(r.price_date)[0] for r in rows if (r.arrival_date or parse_arrival_date(r.price_date)[0])),
        default=None,
    )

    # Prefer recent comparable window (within 7 days of latest_global); expand only if < limit districts
    recent_rows = rows
    if latest_global is not None:
        cutoff = latest_global - timedelta(days=7)
        within_7d = [r for r in rows if (r.arrival_date or parse_arrival_date(r.price_date)[0] or cutoff) >= cutoff]
        distinct_7d = {(r.state_name, (r.district_name or r.market_name).lower()) for r in within_7d}
        if len(distinct_7d) >= limit or len(distinct_7d) == len({(r.state_name, (r.district_name or r.market_name).lower()) for r in rows}):
            recent_rows = within_7d

    # Deduplicate to the highest-paying valid market per distinct District (preferring latest reporting date)
    best_per_district: dict[tuple[str, str], MarketPrice] = {}
    for r in recent_rows:
        d_key = (r.state_name, (r.district_name or r.market_name).strip().lower())
        existing = best_per_district.get(d_key)
        if existing is None:
            best_per_district[d_key] = r
        else:
            r_date = r.arrival_date or date.min
            e_date = existing.arrival_date or date.min
            if (r_date, r.modal_price_inr or 0.0) > (e_date, existing.modal_price_inr or 0.0):
                best_per_district[d_key] = r

    ranked = sorted(
        best_per_district.values(),
        key=lambda x: (x.modal_price_inr or 0.0, x.arrival_date or date.min),
        reverse=True,
    )[:limit]

    items = []
    dates_seen = set()
    varieties_seen = set()
    commodities_seen = set()
    for idx, r in enumerate(ranked, start=1):
        d = _serialize_price(r, latest_global)
        d["rank"] = idx
        d["arrival_quantity"] = None
        items.append(d)
        if r.price_date:
            dates_seen.add(r.price_date)
        if r.variety:
            varieties_seen.add(r.variety)
        if r.commodity:
            commodities_seen.add(r.commodity)

    mixed_varieties = len(varieties_seen) > 1 or len(commodities_seen) > 1
    aggregation_note = None
    if mixed_varieties:
        aggregation_note = (
            f"Combines {len(commodities_seen)} commodity label(s) ({', '.join(sorted(commodities_seen))}) "
            f"and {len(varieties_seen)} variety/ies ({', '.join(sorted(varieties_seen)[:4])}). "
            "Filter by variety for exact grade-level parity."
        )

    return {
        "scope": state or "All India",
        "commodity": commodity,
        "variety": variety,
        "latest_comparable_date": latest_global.isoformat() if latest_global else None,
        "mixed_dates": len(dates_seen) > 1,
        "mixed_varieties": mixed_varieties,
        "varieties_included": sorted(varieties_seen),
        "aggregation_note": aggregation_note,
        "arrival_quantity_note": "Arrival tonnage is not published in this AGMARKNET API resource.",
        "markets": items,
    }


def get_top_state_markets(db: Session, state: str, commodity: str | None = None, variety: str | None = None, grade: str | None = None, limit: int = 5) -> dict:
    return _top_ranked_markets(db, state=state, commodity=commodity, variety=variety, grade=grade, limit=limit)


def get_top_india_markets(db: Session, commodity: str | None = None, variety: str | None = None, grade: str | None = None, limit: int = 5) -> dict:
    return _top_ranked_markets(db, state=None, commodity=commodity, variety=variety, grade=grade, limit=limit)


def get_price_history(
    db: Session,
    *,
    days: int = 30,
    state: str | None = None,
    district: str | None = None,
    city: str | None = None,
    market: str | None = None,
    markets: list[str] | None = None,
    commodity: str | None = None,
    variety: str | None = None,
    grade: str | None = None,
) -> dict:
    """Return daily historical observations without artificial points or interpolation.

    Strictly scoped to the provided state/district/market/commodity filters; never substitutes
    other districts or national averages when district data is missing.
    """
    base_q = _apply_filters(
        select(MarketPrice),
        state=state,
        district=district,
        city=city,
        market=market,
        commodity=commodity,
        variety=variety,
        grade=grade,
    )
    if markets:
        base_q = base_q.where(MarketPrice.market_name.in_(markets))

    scoped_latest = db.scalar(select(func.max(base_q.subquery().c.arrival_date)))
    global_latest = db.scalar(select(func.max(MarketPrice.arrival_date)))
    anchor = scoped_latest or global_latest or datetime.now(IST).date()
    start_d = anchor - timedelta(days=days - 1)
    q = base_q.where(MarketPrice.arrival_date >= start_d).order_by(asc(MarketPrice.arrival_date), asc(MarketPrice.market_name))
    raw_rows = db.scalars(q).all()

    # Validate & deduplicate by (price_date, market_name, commodity, variety, grade)
    deduped: dict[tuple, MarketPrice] = {}
    for r in raw_rows:
        if not _is_valid_price_row(r):
            continue
        k = (r.price_date, r.market_name, r.commodity, r.variety, r.grade)
        if k not in deduped:
            deduped[k] = r
    rows = list(deduped.values())

    # Aggregate daily points cleanly (preserving daily granularity, never interpolating missing days)
    by_date: dict[str, list[MarketPrice]] = {}
    by_market: dict[str, list[dict]] = {}
    for r in rows:
        by_date.setdefault(r.price_date, []).append(r)
        by_market.setdefault(r.market_name, []).append({
            "date": r.price_date,
            "min_price": r.min_price_inr if (r.min_price_inr is not None and r.min_price_inr > 0) else None,
            "max_price": r.max_price_inr if (r.max_price_inr is not None and r.max_price_inr > 0) else None,
            "modal_price": r.modal_price_inr,
        })

    def _median(vals: list[float]) -> float:
        s = sorted(vals)
        mid = len(s) // 2
        if len(s) % 2 == 1:
            return round(s[mid], 2)
        return round((s[mid - 1] + s[mid]) / 2.0, 2)

    series = []
    for d_str in sorted(by_date.keys()):
        grp = by_date[d_str]
        mins = [x.min_price_inr for x in grp if x.min_price_inr is not None and x.min_price_inr > 0]
        maxs = [x.max_price_inr for x in grp if x.max_price_inr is not None and x.max_price_inr > 0]
        mods = [x.modal_price_inr for x in grp if x.modal_price_inr is not None]
        mkts_today = sorted({x.market_name for x in grp if x.market_name})
        point: dict = {
            "date": d_str,
            "min_price": round(min(mins), 2) if mins else None,
            "max_price": round(max(maxs), 2) if maxs else None,
            "modal_price": _median(mods) if mods else None,
            "market_names": mkts_today,
            "arrival_quantity": None,
            "observation_count": len(grp),
        }
        for x in grp:
            if x.modal_price_inr is not None:
                point[x.market_name] = x.modal_price_inr
        series.append(point)

    valid_pts = [pt for pt in series if pt["modal_price"] is not None]
    latest_pt = valid_pts[-1] if valid_pts else None
    prev_pt = valid_pts[-2] if len(valid_pts) >= 2 else None
    highest_pt = max(valid_pts, key=lambda p: p["modal_price"]) if valid_pts else None
    lowest_pt = min(valid_pts, key=lambda p: p["modal_price"]) if valid_pts else None

    change_inr = None
    pct_change = None
    if latest_pt and prev_pt and prev_pt["modal_price"] > 0:
        change_inr = round(latest_pt["modal_price"] - prev_pt["modal_price"], 2)
        pct_change = round((change_inr / prev_pt["modal_price"]) * 100.0, 2)

    agg_method = (
        f"Single mandi observation ({market})"
        if market
        else "Median of deduplicated daily mandi modal prices across district markets"
    )
    missing_days = max(0, days - len(series))
    return {
        "days": days,
        "scope": {
            "state": state,
            "district": district,
            "market": market,
            "commodity": commodity,
        },
        "window_start": start_d.isoformat(),
        "window_end": anchor.isoformat(),
        "observed_days": len(series),
        "missing_days": missing_days,
        "price_change_inr": change_inr,
        "price_change_pct": pct_change,
        "aggregation_method": agg_method,
        "arrival_quantity_note": "Arrival tonnage is not published in this AGMARKNET API resource.",
        "summary": {
            "latest_modal_price": latest_pt["modal_price"] if latest_pt else None,
            "latest_date": latest_pt["date"] if latest_pt else None,
            "previous_modal_price": prev_pt["modal_price"] if prev_pt else None,
            "previous_date": prev_pt["date"] if prev_pt else None,
            "price_change_inr": change_inr,
            "price_change_pct": pct_change,
            "highest_modal_price": highest_pt["modal_price"] if highest_pt else None,
            "highest_date": highest_pt["date"] if highest_pt else None,
            "lowest_modal_price": lowest_pt["modal_price"] if lowest_pt else None,
            "lowest_date": lowest_pt["date"] if lowest_pt else None,
            "reporting_days": len(series),
        },
        "granularity": "daily_observations_only",
        "interpolation_applied": False,
        "series": series,
        "markets_included": sorted(by_market.keys()),
    }


def compare_markets(
    db: Session,
    markets: list[str],
    commodity: str | None = None,
    variety: str | None = None,
    days: int = 30,
) -> dict:
    if not markets:
        return {"markets": [], "history": get_price_history(db, days=days)}

    snapshots = []
    for m_name in markets:
        q = _apply_filters(select(MarketPrice), market=m_name, commodity=commodity, variety=variety)
        latest = db.scalars(q.order_by(desc(MarketPrice.price_date)).limit(1)).first()
        if latest:
            snapshots.append(_serialize_price(latest))

    history = get_price_history(db, days=days, markets=markets, commodity=commodity, variety=variety)
    return {
        "commodity": commodity,
        "variety": variety,
        "days": days,
        "snapshots": snapshots,
        "history": history,
    }


def find_nearby_markets(db: Session, lat: float, lon: float, commodity: str | None = None, limit: int = 10) -> list[dict]:
    locs = db.scalars(select(MarketLocation).where(MarketLocation.lat.is_not(None), MarketLocation.lon.is_not(None))).all()
    if not locs:
        return []

    def _hav(lat1, lon1, lat2, lon2):
        r = 6371.0
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    with_dist = sorted(
        [(loc, _hav(lat, lon, loc.lat, loc.lon)) for loc in locs],
        key=lambda x: x[1],
    )[:limit]

    out = []
    for loc, dist in with_dist:
        q = _apply_filters(select(MarketPrice), state=loc.state, market=loc.market, commodity=commodity)
        latest = db.scalars(q.order_by(desc(MarketPrice.price_date)).limit(1)).first()
        out.append({
            "market": loc.market,
            "district": loc.district,
            "state": loc.state,
            "distance_km": round(dist, 2),
            "latest_price": _serialize_price(latest) if latest else None,
        })
    return out


def get_sync_status(db: Session) -> dict:
    total_records = int(db.scalar(select(func.count(MarketPrice.id))) or 0)
    states_covered = int(db.scalar(select(func.count(func.distinct(MarketPrice.state_name)))) or 0)
    markets_covered = int(db.scalar(select(func.count(func.distinct(MarketPrice.market_name)))) or 0)
    commodities_covered = int(db.scalar(select(func.count(func.distinct(MarketPrice.commodity)))) or 0)
    latest_arr = db.scalar(select(func.max(MarketPrice.arrival_date)))

    logs = db.scalars(select(MarketSyncLog).order_by(desc(MarketSyncLog.started_at)).limit(20)).all()
    latest_log = logs[0] if logs else None
    freshness = classify_freshness(latest_arr, latest_log.status if latest_log else None)

    return {
        "resource_id": config.agmarknet_resource_id(),
        "api_key_configured": config.data_gov_in_key() is not None,
        "freshness_status": freshness,
        "total_price_records": total_records,
        "states_covered": states_covered,
        "markets_covered": markets_covered,
        "commodities_covered": commodities_covered,
        "latest_arrival_date": latest_arr.isoformat() if latest_arr else None,
        "last_sync_at": latest_log.finished_at.isoformat() if latest_log and latest_log.finished_at else None,
        "schedule_ist": ["06:00 AM", "09:00 AM", "12:00 PM", "03:00 PM", "06:00 PM"],
        "recent_logs": [
            {
                "id": l.id,
                "state": l.state_name,
                "status": l.status,
                "records_fetched": l.records_fetched,
                "records_inserted": l.records_inserted,
                "records_updated": l.records_updated,
                "duplicates_skipped": l.duplicates_skipped,
                "latest_arrival_date": l.latest_arrival_date,
                "http_status": l.http_status,
                "error_message": l.error_message,
                "started_at": l.started_at.isoformat() if l.started_at else None,
            }
            for l in logs
        ],
    }
