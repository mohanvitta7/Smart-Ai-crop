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


def import_agmarknet_csv(db: Session, csv_text: str, source_label: str = "AGMARKNET Official CSV") -> dict:
    reader = csv.DictReader(io.StringIO(csv_text))
    now_utc = datetime.now(timezone.utc)
    inserted = 0
    updated = 0
    skipped = 0
    invalid = 0
    latest_date: date | None = None

    for row in reader:
        outcome = _upsert_price_record(db, row, source_label, "HISTORICAL", now_utc)
        if outcome == "inserted":
            inserted += 1
        elif outcome == "updated":
            updated += 1
        elif outcome == "duplicate":
            skipped += 1
        else:
            invalid += 1
        raw_d = row.get("Arrival_Date") or row.get("arrival_date") or row.get("Price Date") or row.get("price_date")
        d_obj, _ = parse_arrival_date(raw_d)
        if d_obj and (latest_date is None or d_obj > latest_date):
            latest_date = d_obj

    db.add(
        MarketSyncLog(
            state_name="CSV_IMPORT",
            resource_id=config.agmarknet_resource_id(),
            status="success",
            records_fetched=inserted + updated + skipped + invalid,
            records_inserted=inserted,
            records_updated=updated,
            duplicates_skipped=skipped,
            latest_arrival_date=latest_date.isoformat() if latest_date else None,
            started_at=now_utc,
            finished_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return {"inserted": inserted, "updated": updated, "skipped": skipped, "invalid": invalid}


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
        q = q.where(func.lower(MarketPrice.district_name) == district.lower())
    rows = db.scalars(q.distinct().order_by(MarketPrice.city)).all()
    return [r for r in rows if r]


def get_geo_markets(db: Session, state: str | None = None, district: str | None = None, city: str | None = None) -> list[dict]:
    q = select(MarketPrice.market_name, MarketPrice.district_name, MarketPrice.state_name, MarketPrice.city).distinct()
    if state:
        q = q.where(func.lower(MarketPrice.state_name) == state.lower())
    if district:
        q = q.where(func.lower(MarketPrice.district_name) == district.lower())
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
def _apply_filters(q, state=None, district=None, city=None, village=None, market=None, commodity=None, variety=None, grade=None, search=None):
    if state:
        q = q.where(func.lower(MarketPrice.state_name) == state.lower())
    if district:
        q = q.where(func.lower(MarketPrice.district_name) == district.lower())
    if city:
        q = q.where(func.lower(MarketPrice.city) == city.lower())
    if village:
        q = q.where(func.lower(MarketPrice.village) == village.lower())
    if market:
        q = q.where(func.lower(MarketPrice.market_name) == market.lower())
    if commodity:
        c_low = commodity.strip().lower()
        q = q.where(or_(func.lower(MarketPrice.commodity) == c_low, func.lower(MarketPrice.normalized_commodity) == c_low, MarketPrice.commodity.ilike(f"%{commodity.strip()}%")))
    if variety:
        q = q.where(func.lower(MarketPrice.variety) == variety.lower())
    if grade:
        q = q.where(func.lower(MarketPrice.grade) == grade.lower())
    if search and search.strip():
        lk = f"%{search.strip()}%"
        q = q.where(or_(MarketPrice.market_name.ilike(lk), MarketPrice.commodity.ilike(lk), MarketPrice.variety.ilike(lk), MarketPrice.district_name.ilike(lk)))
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
    sort_by: str = "date_desc",
    page: int = 1,
    page_size: int = 25,
) -> dict:
    q = _apply_filters(select(MarketPrice), state, district, city, village, market, commodity, variety, grade, search)
    total = int(db.scalar(select(func.count()).select_from(q.subquery())) or 0)

    order_map = {
        "modal_desc": [desc(MarketPrice.modal_price_inr), desc(MarketPrice.price_date)],
        "modal_asc": [asc(MarketPrice.modal_price_inr), desc(MarketPrice.price_date)],
        "market_asc": [asc(MarketPrice.market_name), desc(MarketPrice.price_date)],
        "date_desc": [desc(MarketPrice.price_date), desc(MarketPrice.modal_price_inr)],
    }
    q = q.order_by(*order_map.get(sort_by, order_map["date_desc"]))
    q = q.offset((page - 1) * page_size).limit(page_size)
    rows = db.scalars(q).all()

    latest_arr = db.scalar(select(func.max(MarketPrice.arrival_date)))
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
        "items": [_serialize_price(r, latest_arr) for r in rows],
    }


def _top_ranked_markets(
    db: Session,
    *,
    state: str | None,
    commodity: str | None,
    variety: str | None,
    grade: str | None,
    limit: int = 5,
) -> dict:
    """Rank individual registered mandis using each mandi's latest comparable observation."""
    q = _apply_filters(select(MarketPrice), state=state, commodity=commodity, variety=variety, grade=grade)
    q = q.where(MarketPrice.modal_price_inr.is_not(None)).order_by(desc(MarketPrice.price_date))
    rows = db.scalars(q.limit(2000)).all()

    latest_global = max((r.arrival_date or parse_arrival_date(r.price_date)[0] for r in rows if (r.arrival_date or parse_arrival_date(r.price_date)[0])), default=None)

    # Deduplicate to the latest observation per individual registered mandi (+ variety/grade)
    latest_per_mandi: dict[tuple, MarketPrice] = {}
    for r in rows:
        m_key = (r.state_name, r.district_name, r.market_name, r.commodity, r.variety, r.grade)
        if m_key not in latest_per_mandi:
            latest_per_mandi[m_key] = r

    ranked = sorted(
        latest_per_mandi.values(),
        key=lambda x: (x.modal_price_inr or 0.0, x.price_date),
        reverse=True,
    )[:limit]

    items = []
    for idx, r in enumerate(ranked, start=1):
        d = _serialize_price(r, latest_global)
        d["rank"] = idx
        items.append(d)

    return {
        "scope": state or "All India",
        "commodity": commodity,
        "variety": variety,
        "latest_comparable_date": latest_global.isoformat() if latest_global else None,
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
    """Return daily historical observations without artificial hourly points or interpolation."""
    q = _apply_filters(select(MarketPrice), state=state, district=district, city=city, market=market, commodity=commodity, variety=variety, grade=grade)
    if markets:
        q = q.where(MarketPrice.market_name.in_(markets))

    latest_arr = db.scalar(select(func.max(MarketPrice.arrival_date)))
    anchor = latest_arr or datetime.now(IST).date()
    start_d = anchor - timedelta(days=days - 1)
    q = q.where(MarketPrice.arrival_date >= start_d).order_by(asc(MarketPrice.arrival_date), asc(MarketPrice.market_name))
    rows = db.scalars(q).all()

    # Aggregate daily points cleanly (preserving daily granularity, never interpolating missing days)
    by_date: dict[str, list[MarketPrice]] = {}
    by_market: dict[str, list[dict]] = {}
    for r in rows:
        by_date.setdefault(r.price_date, []).append(r)
        by_market.setdefault(r.market_name, []).append({
            "date": r.price_date,
            "min_price": r.min_price_inr,
            "max_price": r.max_price_inr,
            "modal_price": r.modal_price_inr,
        })

    series = []
    for d_str in sorted(by_date.keys()):
        grp = by_date[d_str]
        mins = [x.min_price_inr for x in grp if x.min_price_inr is not None]
        maxs = [x.max_price_inr for x in grp if x.max_price_inr is not None]
        mods = [x.modal_price_inr for x in grp if x.modal_price_inr is not None]
        point: dict = {
            "date": d_str,
            "min_price": round(min(mins), 2) if mins else None,
            "max_price": round(max(maxs), 2) if maxs else None,
            "modal_price": round(sum(mods) / len(mods), 2) if mods else None,
            "observation_count": len(grp),
        }
        for x in grp:
            if x.modal_price_inr is not None:
                point[x.market_name] = x.modal_price_inr
        series.append(point)

    modals = [pt["modal_price"] for pt in series if pt["modal_price"] is not None]
    pct_change = None
    if len(modals) >= 2 and modals[0] > 0:
        pct_change = round(((modals[-1] - modals[0]) / modals[0]) * 100.0, 2)

    missing_days = max(0, days - len(series))
    return {
        "days": days,
        "window_start": start_d.isoformat(),
        "window_end": anchor.isoformat(),
        "observed_days": len(series),
        "missing_days": missing_days,
        "price_change_pct": pct_change,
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
