"""Refresh state, union-territory and district codes from the public LGD directory."""

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx


LGD_BASE_URL = "https://lgdirectory.gov.in"
LGD_PAGE = "/downloadDirectory.do"
OUTPUT_PATH = Path(__file__).resolve().parent / "data" / "india_geography.json"

STATE_NAMES = (
    "Andaman and Nicobar Islands",
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chandigarh",
    "Chhattisgarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu and Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Ladakh",
    "Lakshadweep",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Puducherry",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
)

UNION_TERRITORIES = {
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
}


def _normalize(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()
    return normalized.removeprefix("the ")


def _records(response_text: str, code_field: str, name_field: str) -> list[dict]:
    pattern = re.compile(
        rf'{code_field}:(\d+),{name_field}:"((?:\\.|[^"\\])*)"'
    )
    return [
        {"code": int(code), "name": json.loads(f'"{name}"')}
        for code, name in pattern.findall(response_text)
    ]


def _call_dwr(
    client: httpx.Client,
    service: str,
    method: str,
    params: list[str],
    batch_id: int,
) -> str:
    fields = {
        "callCount": "1",
        "page": LGD_PAGE,
        "httpSessionId": "",
        "scriptSessionId": "smart-crop-geography-refresh",
        "c0-scriptName": service,
        "c0-methodName": method,
        "c0-id": "0",
        "batchId": str(batch_id),
        "instanceId": "0",
    }
    fields.update(
        {f"c0-param{index}": value for index, value in enumerate(params)}
    )
    response = client.post(
        f"{LGD_BASE_URL}/dwr/call/plaincall/{service}.{method}.dwr",
        content=urlencode(fields),
        headers={
            "Content-Type": "text/plain;charset=UTF-8",
            "Referer": f"{LGD_BASE_URL}{LGD_PAGE}",
        },
    )
    if response.status_code != 200 or "//#DWR-REPLY" not in response.text:
        raise RuntimeError(
            f"LGD lookup {service}.{method} failed (HTTP {response.status_code})."
        )
    return response.text


def fetch_geography() -> dict:
    state_by_normalized_name = {
        _normalize(name): name for name in STATE_NAMES
    }
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        page = client.get(f"{LGD_BASE_URL}{LGD_PAGE}")
        page.raise_for_status()
        state_response = _call_dwr(
            client, "lgdDwrStateService", "getAllStates", [], 0
        )
        states = _records(state_response, "stateCode", "stateNameEnglish")
        if len(states) != len(STATE_NAMES):
            raise RuntimeError(
                f"Expected {len(STATE_NAMES)} LGD states/UTs; received {len(states)}."
            )

        result = []
        for index, source_state in enumerate(states, start=1):
            canonical_name = state_by_normalized_name.get(
                _normalize(source_state["name"])
            )
            if canonical_name is None:
                raise RuntimeError(
                    f"LGD returned an unrecognized state/UT name for code {source_state['code']}."
                )
            response_text = _call_dwr(
                client,
                "lgdDwrDistrictService",
                "getDistrictList",
                [f"number:{source_state['code']}"],
                index,
            )
            districts = _records(
                response_text, "districtCode", "districtNameEnglish"
            )
            if not districts:
                raise RuntimeError(
                    f"LGD returned no districts for {canonical_name}."
                )
            result.append(
                {
                    "code": source_state["code"],
                    "name": canonical_name,
                    "type": (
                        "union_territory"
                        if canonical_name in UNION_TERRITORIES
                        else "state"
                    ),
                    "districts": districts,
                }
            )
            if index < len(states):
                time.sleep(0.25)

    return {
        "metadata": {
            "source": "Local Government Directory, Ministry of Panchayati Raj, Government of India",
            "source_url": "https://lgdirectory.gov.in/",
            "lookup_page": f"{LGD_BASE_URL}{LGD_PAGE}",
            "retrieved_on": datetime.now(timezone.utc).date().isoformat(),
            "state_and_union_territory_count": len(result),
            "district_count": sum(len(state["districts"]) for state in result),
            "notes": "Names and LGD codes from the public directory dropdown service. This file does not contain coordinates, subdistricts, or villages.",
        },
        "states": sorted(result, key=lambda state: state["name"].casefold()),
    }


def main() -> None:
    data = fetch_geography()
    temporary_path = OUTPUT_PATH.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(OUTPUT_PATH)
    metadata = data["metadata"]
    print(
        "Saved current LGD geography: "
        f"{metadata['state_and_union_territory_count']} states/UTs, "
        f"{metadata['district_count']} districts."
    )


if __name__ == "__main__":
    main()
