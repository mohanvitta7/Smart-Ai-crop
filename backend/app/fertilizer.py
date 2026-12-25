"""Rule-based fertilizer TYPE suggestions. No application quantities are ever computed."""

RULES = {
    "N": {
        "fertilizer": "Urea",
        "contains": "Nitrogen source",
        "reason": "Nitrogen was flagged low, and urea is a common nitrogen fertilizer.",
    },
    "P": {
        "fertilizer": "DAP (Di-Ammonium Phosphate)",
        "contains": "Phosphorus and nitrogen source",
        "reason": "Phosphorus was flagged low, and DAP is a common phosphorus fertilizer (it also supplies some nitrogen).",
    },
    "K": {
        "fertilizer": "MOP (Muriate of Potash)",
        "contains": "Potassium source",
        "reason": "Potassium was flagged low, and MOP is a common potassium fertilizer.",
    },
}

DISCLAIMER = ("No application rates are given. Quantities must follow verified soil-test results "
              "and local, crop-specific recommendations from your agriculture officer or Krishi Vigyan Kendra.")


def recommend_fertilizers(soil_analysis: dict) -> dict:
    suggestions = []
    for d in soil_analysis["deficiencies"]:
        rule = RULES[d["nutrient"]]
        suggestions.append({"nutrient": d["nutrient"], "nutrient_label": d["label"], **rule})
    notes = []
    if not suggestions:
        notes.append("No low N, P or K was flagged, so no fertilizer type is suggested by the rules.")
    if soil_analysis["ph_concern"]:
        notes.append("Soil pH is outside the normal band. Ask for local advice on soil correction before adding fertilizer.")
    return {"suggestions": suggestions, "notes": notes, "disclaimer": DISCLAIMER}
