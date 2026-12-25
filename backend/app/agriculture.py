"""Source catalog for future verified Indian agricultural datasets."""

import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path


_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "agricultural_sources.json"


@lru_cache(maxsize=1)
def _catalog() -> dict:
    with _CATALOG_PATH.open(encoding="utf-8") as catalog_file:
        return json.load(catalog_file)


def agricultural_source_catalog() -> dict:
    return deepcopy(_catalog())
