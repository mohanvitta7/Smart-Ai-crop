"""India state and district directory backed by the locally refreshed LGD snapshot."""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path


_GEOGRAPHY_PATH = Path(__file__).resolve().parent.parent / "data" / "india_geography.json"

# Retain the application's existing approximate weather coordinates for its original districts.
_LEGACY_DISTRICT_COORDINATES: dict[str, list[tuple[str, float, float]]] = {
    "Andhra Pradesh": [
        ("Alluri Sitharama Raju", 18.08, 82.67),
        ("Anakapalli", 17.69, 83.0),
        ("Ananthapuramu", 14.68, 77.6),
        ("Annamayya", 14.05, 78.75),
        ("Bapatla", 15.9, 80.47),
        ("Chittoor", 13.22, 79.1),
        ("Dr. B.R. Ambedkar Konaseema", 16.58, 82.01),
        ("East Godavari", 17.0, 81.78),
        ("Eluru", 16.71, 81.1),
        ("Guntur", 16.31, 80.44),
        ("Kakinada", 16.99, 82.25),
        ("Krishna", 16.19, 81.14),
        ("Kurnool", 15.83, 78.04),
        ("Markapuram", 15.7353, 79.2685),
        ("Nandyal", 15.48, 78.48),
        ("NTR", 16.51, 80.65),
        ("Palnadu", 16.24, 80.05),
        ("Parvathipuram Manyam", 18.78, 83.43),
        ("Polavaram", 17.2475, 81.6437),
        ("Prakasam", 15.5, 80.05),
        ("Sri Potti Sriramulu Nellore", 14.44, 79.99),
        ("Sri Sathya Sai", 14.17, 77.81),
        ("Srikakulam", 18.3, 83.9),
        ("Tirupati", 13.63, 79.42),
        ("Visakhapatnam", 17.69, 83.22),
        ("Vizianagaram", 18.11, 83.4),
        ("West Godavari", 16.54, 81.52),
        ("Y.S.R. Kadapa", 14.48, 78.8235),
        ("YSR Kadapa", 14.48, 78.8235),
    ],
    "Telangana": [
        ("Adilabad", 19.67, 78.53),
        ("Bhadradri Kothagudem", 17.55, 80.62),
        ("Hanumakonda", 18.0, 79.58),
        ("Hyderabad", 17.38, 78.48),
        ("Jagitial", 18.7947, 78.9166),
        ("Jagtial", 18.7947, 78.9166),
        ("Jangoan", 17.726, 79.1524),
        ("Jangaon", 17.726, 79.1524),
        ("Jayashankar Bhupalapally", 18.4287, 79.8638),
        ("Jayashankar Bhupalpally", 18.4287, 79.8638),
        ("Jogulamba Gadwal", 16.23, 77.8),
        ("Kamareddy", 18.32, 78.34),
        ("Karimnagar", 18.44, 79.13),
        ("Khammam", 17.25, 80.15),
        ("Kumuram Bheem Asifabad", 19.36, 79.28),
        ("Mahabubabad", 17.6, 80.0),
        ("Mahabubnagar", 16.74, 77.99),
        ("Mancherial", 18.87, 79.46),
        ("Medak", 18.05, 78.26),
        ("Medchal-Malkajgiri", 17.63, 78.48),
        ("Mulugu", 18.19, 79.94),
        ("Nagarkurnool", 16.48, 78.32),
        ("Nalgonda", 17.06, 79.27),
        ("Narayanpet", 16.74, 77.5),
        ("Nirmal", 19.1, 78.34),
        ("Nizamabad", 18.67, 78.09),
        ("Peddapalli", 18.62, 79.37),
        ("Rajanna Sircilla", 18.39, 78.83),
        ("Ranga Reddy", 17.2519, 78.4184),
        ("Rangareddy", 17.2519, 78.4184),
        ("Sangareddy", 17.62, 78.09),
        ("Siddipet", 18.1, 78.85),
        ("Suryapet", 17.14, 79.62),
        ("Vikarabad", 17.34, 77.9),
        ("Wanaparthy", 16.36, 78.06),
        ("Warangal", 17.97, 79.6),
        ("Yadadri Bhuvanagiri", 17.51, 78.89),
    ],
}


def _normalize(value: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    normalized = re.sub(r"[^a-z0-9]+", " ", ascii_name.casefold()).strip()
    return normalized.removeprefix("the ")


@lru_cache(maxsize=1)
def _geography() -> dict:
    with _GEOGRAPHY_PATH.open(encoding="utf-8") as data_file:
        return json.load(data_file)


def geography_metadata() -> dict:
    return dict(_geography()["metadata"])


def list_states() -> list[dict]:
    return [
        {"code": state["code"], "name": state["name"], "type": state["type"]}
        for state in _geography()["states"]
    ]


def find_state(state_name: str) -> dict | None:
    normalized = _normalize(state_name)
    for state in _geography()["states"]:
        if _normalize(state["name"]) == normalized:
            return state
    return None


def find_state_by_code(state_code: int) -> dict | None:
    return next(
        (state for state in _geography()["states"] if state["code"] == state_code),
        None,
    )


def _coordinates(state_name: str, district_name: str) -> tuple[float | None, float | None]:
    state_key = next(
        (
            key
            for key in _LEGACY_DISTRICT_COORDINATES
            if _normalize(key) == _normalize(state_name)
        ),
        None,
    )
    if state_key is None:
        return None, None
    for name, latitude, longitude in _LEGACY_DISTRICT_COORDINATES[state_key]:
        if _normalize(name) == _normalize(district_name):
            return latitude, longitude
    return None, None


def _district_record(state: dict, district: dict) -> dict:
    latitude, longitude = _coordinates(state["name"], district["name"])
    return {
        "code": district["code"],
        "name": district["name"],
        "lat": latitude,
        "lon": longitude,
    }


def list_districts() -> dict[str, list[dict]]:
    return {
        state["name"]: [
            _district_record(state, district) for district in state["districts"]
        ]
        for state in _geography()["states"]
    }


def list_districts_for_state(state_name: str) -> list[dict] | None:
    state = find_state(state_name)
    if state is None:
        return None
    return [
        _district_record(state, district) for district in state["districts"]
    ]


def find_district(state_name: str, district_name: str) -> dict | None:
    state = find_state(state_name)
    if state is None:
        return None
    normalized_district = _normalize(district_name)
    district = next(
        (
            item
            for item in state["districts"]
            if _normalize(item["name"]) == normalized_district
        ),
        None,
    )
    return _district_record(state, district) if district else None


def find_district_by_code(district_code: int) -> dict | None:
    for state in _geography()["states"]:
        district = next(
            (
                item
                for item in state["districts"]
                if item["code"] == district_code
            ),
            None,
        )
        if district:
            return {
                **_district_record(state, district),
                "state_code": state["code"],
                "state": state["name"],
            }
    return None
