"""Model loading and top-3 prediction using the real Random Forest predict_proba()."""
import json

import joblib
import numpy as np
import pandas as pd
import sklearn

from app import config

FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
LABELS = {
    "N": ("Nitrogen (N)", ""),
    "P": ("Phosphorus (P)", ""),
    "K": ("Potassium (K)", ""),
    "temperature": ("Temperature", "°C"),
    "humidity": ("Humidity", "%"),
    "ph": ("Soil pH", ""),
    "rainfall": ("Rainfall", "mm"),
}


class ModelNotReady(RuntimeError):
    pass


class ModelCompatibilityError(RuntimeError):
    pass


class CropPredictor:
    def __init__(self) -> None:
        self.model = None
        self.profiles: dict = {}
        self.ranges: dict = {}
        self.metrics: dict = {}
        self.load()

    @property
    def ready(self) -> bool:
        return self.model is not None

    def load(self) -> None:
        if not config.MODEL_PATH.exists():
            return
        if config.METRICS_PATH.exists():
            self.metrics = json.loads(config.METRICS_PATH.read_text())
        trained_version = self.metrics.get("scikit_learn_version")
        if trained_version and trained_version != sklearn.__version__:
            raise ModelCompatibilityError(
                f"Model was trained with scikit-learn {trained_version}, but "
                f"{sklearn.__version__} is installed. Install the pinned backend requirements "
                "or retrain the model in this environment."
            )

        model = joblib.load(config.MODEL_PATH)
        model_features = getattr(model, "feature_names_in_", None)
        if model_features is not None and list(model_features) != FEATURES:
            raise ModelCompatibilityError(
                "Model feature order does not match the API input schema. Retrain the model."
            )
        self.model = model
        if config.PROFILES_PATH.exists():
            self.profiles = json.loads(config.PROFILES_PATH.read_text())
        if config.SOIL_REF_PATH.exists():
            self.ranges = json.loads(config.SOIL_REF_PATH.read_text())["ranges"]

    @property
    def classes(self) -> list[str]:
        if not self.ready:
            raise ModelNotReady("Model not trained yet. Run: python train_model.py")
        return [str(c) for c in self.model.classes_]

    def predict_all(self, values: dict) -> list[dict]:
        if not self.ready:
            raise ModelNotReady("Model not trained yet. Run: python train_model.py")
        X = pd.DataFrame([[values[f] for f in FEATURES]], columns=FEATURES)
        probs = self.model.predict_proba(X)[0]
        order = np.argsort(probs)[::-1]
        crops = self.model.classes_[order]
        results = []
        for rank, (crop, idx) in enumerate(zip(crops, order), start=1):
            score = float(probs[idx])
            results.append({
                "rank": rank,
                "crop": str(crop),
                "score": round(score, 4),
                "score_percent": round(score * 100, 1),
                "explanation": self.explain(str(crop), values),
            })
        return results

    def predict_top3(self, values: dict) -> list[dict]:
        return self.predict_all(values)[:3]

    def explain(self, crop: str, values: dict) -> dict:
        """Compare inputs with the crop's typical (10th–90th percentile) range in the dataset."""
        profile = self.profiles.get(crop)
        if not profile:
            return {"summary": "No dataset profile available for this crop.", "fit": []}
        fit = []
        for f in FEATURES:
            p = profile[f]
            v = values[f]
            status = "within" if p["p10"] <= v <= p["p90"] else ("below" if v < p["p10"] else "above")
            label, unit = LABELS[f]
            fit.append({
                "feature": f, "label": label, "unit": unit, "value": v, "status": status,
                "typical_low": p["p10"], "typical_high": p["p90"], "median": p["median"],
            })
        n_within = sum(1 for x in fit if x["status"] == "within")
        outside = [x["label"] for x in fit if x["status"] != "within"]
        summary = (f"{n_within} of 7 inputs fall inside the typical range (10th–90th percentile) "
                   f"that {crop} rows show in the training dataset.")
        if outside:
            summary += " Outside that range: " + ", ".join(outside) + "."
        return {"summary": summary, "fit": fit}

    def out_of_range_warnings(self, values: dict) -> list[str]:
        warnings = []
        for f in FEATURES:
            r = self.ranges.get(f)
            if r and not (r["min"] <= values[f] <= r["max"]):
                label, unit = LABELS[f]
                warnings.append(
                    f"{label} = {values[f]} is outside the range of the training data "
                    f"({r['min']}–{r['max']}{(' ' + unit) if unit else ''}); the model is extrapolating, so treat the result with extra caution."
                )
        return warnings
