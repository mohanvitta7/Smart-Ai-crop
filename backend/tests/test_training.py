import numpy as np
import pandas as pd
import pytest

from app.ml.train import evaluate_predictions, prepare_dataset


def sample_dataset():
    return pd.DataFrame({
        "N": [1, 2, 3, 4],
        "P": [5, 6, 7, 8],
        "K": [9, 10, 11, 12],
        "temperature": [20, 21, 22, 23],
        "humidity": [50, 51, 52, 53],
        "ph": [6.0, 6.1, 6.2, 6.3],
        "rainfall": [100, 101, 102, 103],
        "label": ["rice", "rice", "maize", "maize"],
    })


def test_prepare_dataset_converts_numeric_values_and_removes_duplicates():
    source = pd.concat([sample_dataset(), sample_dataset().iloc[[0]]], ignore_index=True)
    source["N"] = source["N"].astype(str)

    data, diagnostics, errors = prepare_dataset(source)

    assert errors == []
    assert len(data) == 4
    assert diagnostics == {"source_rows": 5, "missing_values": 0, "duplicate_rows": 1}
    assert pd.api.types.is_numeric_dtype(data["N"])


@pytest.mark.parametrize("bad_value", [None, "not-a-number"])
def test_prepare_dataset_rejects_missing_or_non_numeric_values(bad_value):
    source = sample_dataset()
    source["N"] = source["N"].astype(object)
    source.loc[0, "N"] = bad_value

    _, diagnostics, errors = prepare_dataset(source)

    assert diagnostics["missing_values"] == 1
    assert errors and "missing or non-numeric" in errors[0]


def test_prepare_dataset_rejects_non_finite_values_and_missing_columns():
    source = sample_dataset()
    source["N"] = source["N"].astype(object)
    source.loc[0, "N"] = np.inf
    _, _, errors = prepare_dataset(source)
    assert errors == ["Dataset contains non-finite numeric feature values."]

    _, _, errors = prepare_dataset(sample_dataset().drop(columns=["rainfall"]))
    assert errors and "rainfall" in errors[0]


def test_evaluate_predictions_reports_metrics_and_confusion_matrix():
    y_test = pd.Series(["maize", "maize", "rice", "rice"])
    y_pred = np.array(["maize", "rice", "rice", "rice"])

    metrics = evaluate_predictions(y_test, y_pred, ["maize", "rice"])

    assert metrics["test_accuracy"] == 0.75
    assert metrics["test_precision_macro"] == 0.8333
    assert metrics["test_recall_macro"] == 0.75
    assert metrics["confusion_matrix_labels"] == ["maize", "rice"]
    assert metrics["confusion_matrix"] == [[1, 1], [0, 2]]
    assert set(metrics["per_class_metrics"]) == {"maize", "rice"}
