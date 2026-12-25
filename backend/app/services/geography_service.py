"""Geographical database service: State -> District -> Mandal -> Village + nearest station."""
import csv
from datetime import datetime, timezone
import io
import math

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models import District, Mandal, MonitoringStation, State, Village
from app.lgd_directory import LGDDirectoryError, list_subdistricts

PRIORITY_STATES = ("Andhra Pradesh", "Telangana")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def list_priority_states(db: Session) -> list[dict]:
    rows = db.scalars(
        select(State).where(State.is_priority_region.is_(True)).order_by(State.name)
    ).all()
    out = []
    for s in rows:
        d_count = db.scalar(select(func.count(District.id)).where(District.state_id == s.id)) or 0
        m_count = db.scalar(
            select(func.count(Mandal.id)).join(District).where(District.state_id == s.id)
        ) or 0
        v_count = db.scalar(
            select(func.count(Village.id)).where(Village.state_name == s.name)
        ) or 0
        out.append({
            "code": s.lgd_code,
            "name": s.name,
            "type": s.state_type,
            "district_count": int(d_count),
            "cached_mandal_count": int(m_count),
            "imported_village_count": int(v_count),
            "source": s.source,
        })
    return out


def list_districts_db(db: Session, state_name: str) -> list[dict]:
    rows = db.scalars(
        select(District)
        .join(State)
        .where(func.lower(State.name) == state_name.strip().lower())
        .order_by(District.name)
    ).all()
    return [
        {
            "code": d.lgd_code,
            "name": d.name,
            "lat": d.lat,
            "lon": d.lon,
            "coord_source": d.coord_source,
            "coord_quality": d.coord_quality,
        }
        for d in rows
    ]


def get_or_sync_mandals(db: Session, district_code: int, force_refresh: bool = False) -> dict:
    """Return cached mandals from DB, syncing live from official LGD when empty or forced."""
    district = db.scalar(select(District).where(District.lgd_code == district_code))
    if district is None:
        raise LookupError(f"Unknown LGD district code {district_code}.")

    existing = db.scalars(
        select(Mandal).where(Mandal.district_id == district.id).order_by(Mandal.name)
    ).all()
    if existing and not force_refresh:
        return {
            "district_code": district.lgd_code,
            "district": district.name,
            "source": "LGD (cached in database)",
            "quality_status": "HISTORICAL",
            "mandals": [{"code": m.lgd_code, "name": m.name, "lat": m.lat, "lon": m.lon} for m in existing],
        }

    try:
        live = list_subdistricts(district_code)
    except (LGDDirectoryError, ValueError) as exc:
        if existing:
            return {
                "district_code": district.lgd_code,
                "district": district.name,
                "source": "LGD (stale DB cache — upstream unavailable)",
                "quality_status": "DELAYED",
                "mandals": [{"code": m.lgd_code, "name": m.name, "lat": m.lat, "lon": m.lon} for m in existing],
                "note": str(exc),
            }
        raise

    now = datetime.now(timezone.utc)
    seen = set()
    for item in live:
        code = int(item["code"])
        if code in seen:
            continue
        seen.add(code)
        row = db.scalar(
            select(Mandal).where(Mandal.district_id == district.id, Mandal.lgd_code == code)
        )
        if row is None:
            db.add(
                Mandal(
                    lgd_code=code,
                    district_id=district.id,
                    name=item["name"].strip(),
                    source="LGD (lgdirectory.gov.in)",
                    retrieved_at=now,
                )
            )
        else:
            row.name = item["name"].strip()
            row.retrieved_at = now
    db.commit()

    refreshed = db.scalars(
        select(Mandal).where(Mandal.district_id == district.id).order_by(Mandal.name)
    ).all()
    return {
        "district_code": district.lgd_code,
        "district": district.name,
        "source": "LGD (lgdirectory.gov.in — live sync)",
        "quality_status": "LIVE",
        "mandals": [{"code": m.lgd_code, "name": m.name, "lat": m.lat, "lon": m.lon} for m in refreshed],
    }


def list_villages_db(db: Session, district_code: int, mandal_name: str | None = None) -> list[dict]:
    district = db.scalar(select(District).where(District.lgd_code == district_code))
    if not district:
        return []
    q = select(Village).where(Village.district_id == district.id)
    if mandal_name:
        q = q.where(func.lower(Village.mandal_name) == mandal_name.strip().lower())
    rows = db.scalars(q.order_by(Village.name)).all()
    return [
        {
            "code": v.lgd_code,
            "name": v.name,
            "mandal": v.mandal_name,
            "district": v.district_name,
            "state": v.state_name,
            "lat": v.lat,
            "lon": v.lon,
            "source": v.source,
            "quality_status": v.quality_status,
        }
        for v in rows
    ]


def search_geography_db(db: Session, query: str, state_name: str | None = None, limit: int = 25) -> dict:
    """Fast local geographical search across States, Districts, cached Mandals, and imported Villages."""
    like = f"%{query.strip()}%"
    dq = select(District, State.name).join(State).where(District.name.ilike(like))
    if state_name:
        dq = dq.where(func.lower(State.name) == state_name.strip().lower())
    districts = [
        {
            "level": "district",
            "code": d.lgd_code,
            "name": d.name,
            "state": s_name,
            "lat": d.lat,
            "lon": d.lon,
        }
        for d, s_name in db.execute(dq.limit(limit)).all()
    ]

    mq = (
        select(Mandal, District.name, State.name, District.lgd_code)
        .join(District, Mandal.district_id == District.id)
        .join(State, District.state_id == State.id)
        .where(Mandal.name.ilike(like))
    )
    if state_name:
        mq = mq.where(func.lower(State.name) == state_name.strip().lower())
    mandals = [
        {
            "level": "mandal",
            "code": m.lgd_code,
            "name": m.name,
            "district": d_name,
            "district_code": d_code,
            "state": s_name,
            "lat": m.lat,
            "lon": m.lon,
        }
        for m, d_name, s_name, d_code in db.execute(mq.limit(limit)).all()
    ]

    vq = select(Village).where(or_(Village.name.ilike(like), Village.mandal_name.ilike(like)))
    if state_name:
        vq = vq.where(func.lower(Village.state_name) == state_name.strip().lower())
    villages = [
        {
            "level": "village",
            "code": v.lgd_code,
            "name": v.name,
            "mandal": v.mandal_name,
            "district": v.district_name,
            "state": v.state_name,
            "lat": v.lat,
            "lon": v.lon,
        }
        for v in db.scalars(vq.limit(limit)).all()
    ]
    return {"query": query, "districts": districts, "mandals": mandals, "villages": villages}


def find_nearest_station(db: Session, lat: float, lon: float, provider: str | None = None) -> dict | None:
    """Find nearest monitoring station / grid node using Haversine distance (PostGIS-compatible fallback)."""
    q = select(MonitoringStation)
    if provider:
        q = q.where(MonitoringStation.provider == provider)
    stations = db.scalars(q).all()
    if not stations:
        return None
    best = min(stations, key=lambda s: haversine_km(lat, lon, s.lat, s.lon))
    dist = haversine_km(lat, lon, best.lat, best.lon)
    return {
        "station_code": best.station_code,
        "name": best.name,
        "provider": best.provider,
        "station_type": best.station_type,
        "state": best.state_name,
        "district": best.district_name,
        "lat": best.lat,
        "lon": best.lon,
        "distance_km": round(dist, 2),
        "quality_status": best.quality_status,
        "last_seen_at": best.last_seen_at.isoformat() if best.last_seen_at else None,
    }


def import_villages_csv(db: Session, csv_text: str, source_label: str = "Official LGD Village CSV") -> dict:
    """Import official village records from CSV without creating duplicates.

    Expected columns (case-insensitive, flexible aliases):
      state / state_name, district / district_name, mandal / subdistrict_name (optional),
      village / village_name, village_code / lgd_code (optional), latitude / lat (optional), longitude / lon (optional)
    """
    reader = csv.DictReader(io.StringIO(csv_text))
    inserted = 0
    skipped = 0
    errors: list[str] = []
    seen_batch: set[tuple[int, str, int | None]] = set()

    for idx, row in enumerate(reader, start=2):
        norm = {k.strip().lower(): (v.strip() if v is not None else "") for k, v in row.items() if k}
        st_name = norm.get("state") or norm.get("state_name") or norm.get("state name english")
        dist_name = norm.get("district") or norm.get("district_name") or norm.get("district name english")
        mandal_name = norm.get("mandal") or norm.get("subdistrict") or norm.get("subdistrict_name") or norm.get("subdistrict name english") or None
        vil_name = norm.get("village") or norm.get("village_name") or norm.get("village name english")
        code_raw = norm.get("lgd_code") or norm.get("village_code") or norm.get("village code") or ""
        lat_raw = norm.get("lat") or norm.get("latitude") or ""
        lon_raw = norm.get("lon") or norm.get("longitude") or ""

        if not (st_name and dist_name and vil_name):
            skipped += 1
            continue

        district = db.scalar(
            select(District)
            .join(State)
            .where(func.lower(State.name) == st_name.lower(), func.lower(District.name) == dist_name.lower())
        )
        if not district:
            if len(errors) < 10:
                errors.append(f"Row {idx}: District '{dist_name}' not found in '{st_name}'.")
            skipped += 1
            continue

        lgd_code = int(code_raw) if code_raw.isdigit() else None
        lat = float(lat_raw) if lat_raw else None
        lon = float(lon_raw) if lon_raw else None

        batch_key = (district.id, vil_name.lower(), lgd_code)
        if batch_key in seen_batch:
            skipped += 1
            continue
        seen_batch.add(batch_key)

        exists = db.scalar(
            select(Village).where(
                Village.district_id == district.id,
                func.lower(Village.name) == vil_name.lower(),
                Village.lgd_code == lgd_code if lgd_code is not None else Village.lgd_code.is_(None),
            )
        )
        if exists:
            skipped += 1
            continue

        mandal_id = None
        if mandal_name:
            m = db.scalar(
                select(Mandal).where(Mandal.district_id == district.id, func.lower(Mandal.name) == mandal_name.lower())
            )
            if m:
                mandal_id = m.id

        db.add(
            Village(
                lgd_code=lgd_code,
                mandal_id=mandal_id,
                district_id=district.id,
                state_name=st_name,
                district_name=district.name,
                mandal_name=mandal_name,
                name=vil_name,
                lat=lat,
                lon=lon,
                source=source_label,
                quality_status="HISTORICAL",
            )
        )
        inserted += 1

    db.commit()
    return {"inserted": inserted, "skipped": skipped, "errors": errors}
