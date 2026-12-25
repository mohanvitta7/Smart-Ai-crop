"""Open-Meteo geocoding for village/town search and district-centre fallback."""

import re
import unicodedata
from copy import deepcopy
from threading import Lock
from time import monotonic

import httpx


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
CACHE_TTL_SECONDS = 1800
_cache: dict[str, tuple[float, list[dict]]] = {}
_cache_lock = Lock()


class LocationSearchError(Exception):
    """A safe message for geocoding failures."""


def _normalize(value: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", ascii_name.casefold()).strip()


_STATE_ALIASES = {
    "delhi": {"national capital territory of delhi", "nct of delhi"},
    "jammu and kashmir": {"jammu kashmir"},
    "odisha": {"orissa"},
    "puducherry": {"pondicherry"},
    "uttarakhand": {"uttaranchal"},
}
_ADMIN_ALIASES = {
    "kamrup metro": {"kamrup metropolitan"},
}


def _same_state_name(candidate: object, selected: str) -> bool:
    if not isinstance(candidate, str):
        return False
    candidate_name = _normalize(candidate)
    selected_name = _normalize(selected)
    return candidate_name == selected_name or candidate_name in _STATE_ALIASES.get(selected_name, set())


def _same_admin_name(candidate: object, selected: str) -> bool:
    if not isinstance(candidate, str):
        return False
    candidate_name = _normalize(candidate)
    selected_name = _normalize(selected)
    for suffix in (" district", " subdistrict", " taluk", " taluka"):
        if candidate_name.endswith(suffix):
            candidate_name = candidate_name[: -len(suffix)]
        if selected_name.endswith(suffix):
            selected_name = selected_name[: -len(suffix)]
    return (
        candidate_name == selected_name
        or candidate_name in _ADMIN_ALIASES.get(selected_name, set())
        or selected_name in _ADMIN_ALIASES.get(candidate_name, set())
    )


def geocode_results(query: str, count: int = 10) -> list[dict]:
    key = f"{query.casefold()}|{count}"
    now = monotonic()
    with _cache_lock:
        cached = _cache.get(key)
        if cached and now - cached[0] < CACHE_TTL_SECONDS:
            return deepcopy(cached[1])
    try:
        response = httpx.get(
            GEOCODING_URL,
            params={
                "name": query,
                "count": count,
                "language": "en",
                "countryCode": "IN",
                "format": "json",
            },
            timeout=10.0,
        )
    except httpx.HTTPError:
        raise LocationSearchError(
            "The location search service could not be reached. Try again or enter a district."
        )
    if response.status_code != 200:
        raise LocationSearchError(
            f"The location search service returned HTTP {response.status_code}."
        )
    try:
        body = response.json()
    except ValueError:
        raise LocationSearchError("The location search service returned unreadable data.")
    if not isinstance(body, dict) or not isinstance(body.get("results", []), list):
        raise LocationSearchError("The location search service returned unreadable data.")
    results = body.get("results") or []
    with _cache_lock:
        _cache[key] = (monotonic(), deepcopy(results))
        if len(_cache) > 512:
            _cache.pop(next(iter(_cache)))
    return results


def search_locations(
    query: str,
    state: str | None = None,
    district: str | None = None,
    subdistrict: str | None = None,
) -> list[dict]:
    results = geocode_results(query.strip(), count=100)
    selected_state = _normalize(state) if state else None
    state_matches = [
        item
        for item in results
        if item.get("admin1")
        and (selected_state is None or _same_state_name(item["admin1"], state))
    ]
    candidates = state_matches if selected_state else results
    if district:
        district_matches = [
            item
            for item in candidates
            if _same_admin_name(item.get("admin2"), district)
        ]
        if district_matches:
            candidates = district_matches
        elif not subdistrict:
            candidates = [
                item
                for item in candidates
                if not item.get("admin2") and _normalize(str(item.get("name", ""))) == _normalize(query)
            ]
    if subdistrict:
        subdistrict_matches = [
            item
            for item in candidates
            if any(
                _same_admin_name(item.get(field), subdistrict)
                for field in ("admin2", "admin3", "admin4")
            )
        ]
        if subdistrict_matches:
            candidates = subdistrict_matches

    locations = []
    seen = set()
    for item in candidates:
        name = item.get("name")
        latitude = item.get("latitude")
        longitude = item.get("longitude")
        if not isinstance(name, str) or not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
            continue
        identity = (round(latitude, 5), round(longitude, 5))
        if identity in seen:
            continue
        seen.add(identity)
        admin2 = item.get("admin2")
        admin1 = item.get("admin1")
        label = ", ".join(
            value for value in (name, admin2, admin1, "India") if isinstance(value, str) and value
        )
        locations.append(
            {
                "name": name,
                "label": label,
                "latitude": latitude,
                "longitude": longitude,
                "feature_code": item.get("feature_code"),
                "district": admin2,
                "state": admin1,
                "district_match": bool(
                    district
                    and _same_admin_name(admin2, district)
                ),
                "subdistrict_match": bool(
                    subdistrict
                    and any(
                        _same_admin_name(item.get(field), subdistrict)
                        for field in ("admin2", "admin3", "admin4")
                    )
                ),
                "source": "Open-Meteo Geocoding API",
            }
        )
    return locations
