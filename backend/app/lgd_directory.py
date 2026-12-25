"""On-demand subdistrict lookup from the public Local Government Directory."""

import json
import re
import time
import uuid
from threading import Lock
from urllib.parse import urlencode

import httpx

from app.districts import find_district_by_code


LGD_BASE_URL = "https://lgdirectory.gov.in"
LGD_PAGE = "/downloadDirectory.do"
CACHE_TTL_SECONDS = 86400
_cache: dict[int, tuple[float, list[dict]]] = {}
_cache_lock = Lock()


class LGDDirectoryError(Exception):
    """A safe message for LGD directory failures."""


def _records(response_text: str) -> list[dict]:
    pattern = re.compile(
        r'subdistrictCode:(\d+),subdistrictNameEnglish:"((?:\\.|[^"\\])*)"'
    )
    return [
        {"code": int(code), "name": json.loads(f'"{name}"')}
        for code, name in pattern.findall(response_text)
    ]


def _fetch_subdistricts(district_code: int) -> list[dict]:
    client_script_id = uuid.uuid4().hex
    fields = {
        "callCount": "1",
        "page": LGD_PAGE,
        "httpSessionId": "",
        "scriptSessionId": client_script_id,
        "c0-scriptName": "lgdDwrSubDistrictService",
        "c0-methodName": "getSubDistrictList",
        "c0-id": "0",
        "c0-param0": f"number:{district_code}",
        "batchId": "0",
        "instanceId": "0",
    }
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            page = client.get(f"{LGD_BASE_URL}{LGD_PAGE}")
            page.raise_for_status()
            response = client.post(
                f"{LGD_BASE_URL}/dwr/call/plaincall/lgdDwrSubDistrictService.getSubDistrictList.dwr",
                content=urlencode(fields),
                headers={
                    "Content-Type": "text/plain;charset=UTF-8",
                    "Referer": f"{LGD_BASE_URL}{LGD_PAGE}",
                },
            )
    except httpx.HTTPError:
        raise LGDDirectoryError(
            "The official subdistrict directory could not be reached. Try again later."
        )
    if response.status_code != 200 or "//#DWR-REPLY" not in response.text:
        raise LGDDirectoryError(
            f"The official subdistrict directory returned HTTP {response.status_code}."
        )
    return _records(response.text)


def list_subdistricts(district_code: int) -> list[dict]:
    if find_district_by_code(district_code) is None:
        raise ValueError("Unknown LGD district code.")
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(district_code)
        if cached and now - cached[0] < CACHE_TTL_SECONDS:
            return [dict(item) for item in cached[1]]
    result = _fetch_subdistricts(district_code)
    with _cache_lock:
        _cache[district_code] = (time.monotonic(), result)
        if len(_cache) > 256:
            _cache.pop(next(iter(_cache)))
    return [dict(item) for item in result]
