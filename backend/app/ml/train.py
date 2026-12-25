"""Training script: Random Forest on the Kaggle Crop Recommendation dataset.

Run from the backend folder:   python train_model.py
Follows the project workflow: load -> missing values -> duplicates -> explore ->
select 7 features + label -> 80:20 split -> RandomForestClassifier -> evaluate -> joblib.dump.
"""
import json
import sys
from datetime import datetime, timezone
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split

from app import config

FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
TARGET = "label"
RANDOM_STATE = 42
N_ESTIMATORS = 100


def prepare_dataset(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int], list[str]]:
    required = FEATURES + [TARGET]
    diagnostics = {"source_rows": int(len(df)), "missing_values": 0, "duplicate_rows": 0}
    missing_cols = [column for column in required if column not in df.columns]
    if missing_cols:
        return df, diagnostics, [f"Dataset is missing expected columns: {missing_cols}"]

    data = df.copy()
    for feature in FEATURES:
        data[feature] = pd.to_numeric(data[feature], errors="coerce")
    data[TARGET] = data[TARGET].astype("string").str.strip()
    data[TARGET] = data[TARGET].mask(data[TARGET].eq(""), pd.NA)

    diagnostics["missing_values"] = int(data[required].isna().sum().sum())
    if diagnostics["missing_values"]:
        return data, diagnostics, [
            f"Dataset contains {diagnostics['missing_values']} missing or non-numeric required values."
        ]
    data[TARGET] = data[TARGET].astype(str)

    finite_values = np.isfinite(data[FEATURES].to_numpy(dtype=float))
    if not finite_values.all():
        return data, diagnostics, ["Dataset contains non-finite numeric feature values."]

    diagnostics["duplicate_rows"] = int(data.duplicated(subset=required).sum())
    data = data.drop_duplicates(subset=required).reset_index(drop=True)
    class_counts = data[TARGET].value_counts()
    if len(class_counts) < 2 or (class_counts < 2).any():
        return data, diagnostics, [
            "Each crop class must contain at least two rows for a stratified train/test split."
        ]
    return data, diagnostics, []


def evaluate_predictions(y_test: pd.Series, y_pred: np.ndarray, classes: list[Any]) -> dict:
    class_names = [str(crop) for crop in classes]
    report = classification_report(
        y_test,
        y_pred,
        labels=classes,
        target_names=class_names,
        output_dict=True,
        zero_division=0,
    )
    return {
        "test_accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "test_precision_macro": round(report["macro avg"]["precision"], 4),
        "test_recall_macro": round(report["macro avg"]["recall"], 4),
        "test_f1_macro": round(report["macro avg"]["f1-score"], 4),
        "test_f1_weighted": round(report["weighted avg"]["f1-score"], 4),
        "per_class_metrics": {
            name: {
                "precision": round(report[name]["precision"], 4),
                "recall": round(report[name]["recall"], 4),
                "f1_score": round(report[name]["f1-score"], 4),
                "support": int(report[name]["support"]),
            }
            for name in class_names
        },
        "per_class_f1": {
            name: round(report[name]["f1-score"], 4)
            for name in class_names
        },
        "confusion_matrix_labels": class_names,
        "confusion_matrix": confusion_matrix(y_test, y_pred, labels=classes).tolist(),
    }


def main(force: bool = False) -> int:
    if not config.DATA_PATH.exists():
        print(f"ERROR: dataset not found at {config.DATA_PATH}.\n"
              "Download Crop_recommendation.csv from Kaggle (atharvaingle/crop-recommendation-dataset) "
              "and place it in backend/data/. No model was trained.")
        return 1

    # 1. Load
    raw_df = pd.read_csv(config.DATA_PATH)
    print(f"Loaded {config.DATA_PATH.name}: {raw_df.shape[0]} rows x {raw_df.shape[1]} columns")
    df, quality, errors = prepare_dataset(raw_df)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    # 2-3. Quality checks and duplicate removal
    print(
        f"Missing or invalid required values: {quality['missing_values']}\n"
        f"Duplicate rows removed: {quality['duplicate_rows']}"
    )

    # 4. Explore
    print("\nFeature summary:\n", df[FEATURES].describe().T.round(2))
    counts = df[TARGET].value_counts()
    print(f"\nClasses: {df[TARGET].nunique()}\n", counts.to_string())

    if config.MODEL_PATH.exists() and not force:
        print("ERROR: an existing model is present. Use --force only when you intend to replace it.")
        return 1

    # 5-6. Features/target and 80:20 split (fixed random_state; stratified by crop)
    X, y = df[FEATURES], df[TARGET]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=RANDOM_STATE, stratify=y
    )
    print(f"\nTrain rows: {len(X_train)}  Test rows: {len(X_test)}")

    # 7. Train Random Forest (no scaling needed)
    model = RandomForestClassifier(n_estimators=N_ESTIMATORS, random_state=RANDOM_STATE, n_jobs=-1)
    model.fit(X_train, y_train)

    # 8. Evaluate on the held-out 20%
    y_pred = model.predict(X_test)
    evaluation = evaluate_predictions(y_test, y_pred, list(model.classes_))
    print(f"\nHold-out test accuracy: {evaluation['test_accuracy']:.4f}")
    print(classification_report(y_test, y_pred, zero_division=0))

    # 9. Save model + supporting files computed from the real data
    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, config.MODEL_PATH)

    importances = dict(zip(FEATURES, (round(float(v), 4) for v in model.feature_importances_)))
    metrics = {
        "algorithm": "RandomForestClassifier",
        "n_estimators": N_ESTIMATORS,
        "random_state": RANDOM_STATE,
        "scikit_learn_version": sklearn.__version__,
        "dataset_file": config.DATA_PATH.name,
        "source_rows": quality["source_rows"],
        "n_rows": int(df.shape[0]),
        "n_features": len(FEATURES),
        "n_classes": int(df[TARGET].nunique()),
        "classes": sorted(df[TARGET].unique().tolist()),
        "missing_values": quality["missing_values"],
        "duplicate_rows": quality["duplicate_rows"],
        "split": "80:20 train/test (stratified by crop, random_state=42)",
        "n_train": int(len(X_train)),
        "n_test": int(len(X_test)),
        **evaluation,
        "feature_importances": importances,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": "Accuracy is measured on a random hold-out of the Kaggle benchmark dataset. "
                "It is NOT evidence of agricultural accuracy in any Indian region or field.",
    }
    config.METRICS_PATH.write_text(json.dumps(metrics, indent=2))

    # Per-crop typical ranges (descriptive stats of the dataset) used for explanations
    profiles = {}
    for crop, g in df.groupby(TARGET):
        profiles[crop] = {
            f: {
                "min": round(float(g[f].min()), 2),
                "p10": round(float(g[f].quantile(0.10)), 2),
                "median": round(float(g[f].median()), 2),
                "p90": round(float(g[f].quantile(0.90)), 2),
                "max": round(float(g[f].max()), 2),
            }
            for f in FEATURES
        }
    config.PROFILES_PATH.write_text(json.dumps(profiles, indent=2))

    # Dataset-relative bands for N, P, K (the dataset's N/P/K are NOT kg/ha lab values)
    soil_ref = {
        "basis": "25th and 75th percentile of the training dataset values",
        "ranges": {
            f: {
                "min": round(float(df[f].min()), 2),
                "max": round(float(df[f].max()), 2),
                "low_below": round(float(df[f].quantile(0.25)), 2),
                "high_above": round(float(df[f].quantile(0.75)), 2),
            }
            for f in FEATURES
        },
    }
    config.SOIL_REF_PATH.write_text(json.dumps(soil_ref, indent=2))
    print(f"\nSaved model and metadata to {config.MODEL_DIR}")
    return 0


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Train the SMART CROP Random Forest model.")
    parser.add_argument("--force", action="store_true", help="Replace an existing trained model.")
    sys.exit(main(force=parser.parse_args().force))
