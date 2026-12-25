"""Rule-based soil analysis.

N, P and K: the Kaggle dataset records these as dataset-scale values, NOT as kg/ha lab results.
Soil Health Card / ICAR-style kg/ha thresholds (e.g. N < 280, P < 10, K < 108 kg/ha) therefore
cannot be applied to them directly. We classify N, P, K RELATIVE TO THE TRAINING DATASET
(below the 25th percentile = low, above the 75th = high). These bands are computed from the data
by train_model.py and stored in models/soil_reference.json.

pH: bands follow the commonly used soil-test standard (acidic < 6.0, normal 6.0–8.0, alkaline > 8.0),
as listed by TNAU Agritech Portal and India Agronet's "Standards followed in soil testing".
"""

PH_ACIDIC_BELOW = 6.0
PH_ALKALINE_ABOVE = 8.0

NPK_INFO = {
    "N": ("Nitrogen (N)", "supports leafy, green growth"),
    "P": ("Phosphorus (P)", "supports root and flower development"),
    "K": ("Potassium (K)", "supports water regulation and crop quality"),
}

BASIS_NPK = ("Compared with the training dataset (25th–75th percentile band). "
             "Not a kg/ha soil-test rating.")
BASIS_PH = "Standard soil-test bands: acidic below 6.0, normal 6.0–8.0, alkaline above 8.0."


def classify_ph(ph: float) -> str:
    if ph < PH_ACIDIC_BELOW:
        return "acidic"
    if ph <= PH_ALKALINE_ABOVE:
        return "normal"
    return "alkaline"


def classify_npk(value: float, low_below: float, high_above: float) -> str:
    if value < low_below:
        return "low"
    if value > high_above:
        return "high"
    return "medium"


def _percent(value: float, lo: float, hi: float) -> float:
    if hi <= lo:
        return 0.0
    return round(max(0.0, min(100.0, (value - lo) / (hi - lo) * 100)), 1)


def analyze_soil(n: float, p: float, k: float, ph: float, reference: dict) -> dict:
    """reference: the 'ranges' dict from soil_reference.json."""
    parameters = []
    deficiencies = []
    for key, value in (("N", n), ("P", p), ("K", k)):
        r = reference[key]
        status = classify_npk(value, r["low_below"], r["high_above"])
        label, role = NPK_INFO[key]
        if status == "low":
            text = (f"{label} is low compared with the dataset. {label.split(' ')[0]} {role}, "
                    f"so a shortage may limit crops that need it.")
            deficiencies.append({"nutrient": key, "label": label, "message": text})
        elif status == "high":
            text = f"{label} is high compared with the dataset. Extra fertilizer for it is unlikely to be needed."
        else:
            text = f"{label} is in the middle band of the dataset, so no shortage is flagged."
        parameters.append({
            "key": key, "label": label, "value": value, "unit": "", "status": status,
            "status_label": {"low": "Low", "medium": "Adequate", "high": "High"}[status],
            "percent": _percent(value, r["min"], r["max"]),
            "explanation": text, "basis": BASIS_NPK,
            "band": {"low_below": r["low_below"], "high_above": r["high_above"]},
        })

    ph_status = classify_ph(ph)
    ph_text = {
        "acidic": "The soil is acidic. Some nutrients become less available and some crops struggle; a local soil test can say whether liming is needed.",
        "normal": "The soil pH is in the normal range for most crops.",
        "alkaline": "The soil is alkaline. Some nutrients (such as phosphorus and iron) become harder for plants to take up.",
    }[ph_status]
    parameters.append({
        "key": "ph", "label": "Soil pH", "value": ph, "unit": "", "status": ph_status,
        "status_label": {"acidic": "Acidic", "normal": "Normal", "alkaline": "Alkaline"}[ph_status],
        "percent": _percent(ph, 0, 14), "explanation": ph_text, "basis": BASIS_PH,
        "band": {"low_below": PH_ACIDIC_BELOW, "high_above": PH_ALKALINE_ABOVE},
    })
    return {
        "parameters": parameters,
        "deficiencies": deficiencies,
        "ph_concern": ph_status != "normal",
        "disclaimer": "Indicative screening only. Confirm with a laboratory soil test (for example a Soil Health Card) before acting.",
    }
