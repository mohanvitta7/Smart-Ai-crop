from app.fertilizer import recommend_fertilizers
from app.soil import analyze_soil, classify_ph

REF = {
    "N": {"min": 0, "max": 140, "low_below": 21, "high_above": 84.25},
    "P": {"min": 5, "max": 145, "low_below": 28, "high_above": 68},
    "K": {"min": 5, "max": 205, "low_below": 20, "high_above": 49},
}


def test_ph_bands():
    assert classify_ph(5.9) == "acidic"
    assert classify_ph(6.0) == "normal"
    assert classify_ph(8.0) == "normal"
    assert classify_ph(8.1) == "alkaline"


def test_low_nutrients_flagged_and_mapped_to_fertilizers():
    soil = analyze_soil(10, 10, 10, 7.0, REF)
    assert {d["nutrient"] for d in soil["deficiencies"]} == {"N", "P", "K"}
    fert = recommend_fertilizers(soil)
    names = {s["nutrient"]: s["fertilizer"] for s in fert["suggestions"]}
    assert names["N"].startswith("Urea") and names["P"].startswith("DAP") and names["K"].startswith("MOP")


def test_no_deficiency_means_no_fertilizer():
    soil = analyze_soil(50, 50, 30, 6.5, REF)
    assert soil["deficiencies"] == []
    assert recommend_fertilizers(soil)["suggestions"] == []


def test_no_quantities_in_output():
    text = str(recommend_fertilizers(analyze_soil(1, 1, 1, 7, REF))).lower()
    assert "kg/ha" not in text and "per acre" not in text
    assert "no application rates" in text
