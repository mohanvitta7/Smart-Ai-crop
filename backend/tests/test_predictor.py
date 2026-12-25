import pandas as pd
import pytest

from app import config
from app.ml import predictor as predictor_module
from app.ml.predictor import FEATURES, CropPredictor, ModelCompatibilityError

pytestmark = pytest.mark.skipif(not config.MODEL_PATH.exists(), reason="run python train_model.py first")


def test_top3_sorted_unique_valid():
    p = CropPredictor()
    row = pd.read_csv(config.DATA_PATH).iloc[0]
    res = p.predict_top3({f: float(row[f]) for f in FEATURES})
    assert len(res) == 3
    scores = [r["score"] for r in res]
    assert scores == sorted(scores, reverse=True)
    assert len({r["crop"] for r in res}) == 3
    assert all(r["crop"] in p.classes for r in res)
    assert sum(scores) <= 1.0001
    assert res[0]["crop"] == row["label"]  # a clear training row should rank its own crop first


def test_model_has_22_classes():
    assert len(CropPredictor().classes) == 22


def test_out_of_range_warning():
    p = CropPredictor()
    vals = {"N": 90, "P": 42, "K": 43, "temperature": 28, "humidity": 72, "ph": 6.5, "rainfall": 2500}
    assert any("rainfall" in w.lower() for w in p.out_of_range_warnings(vals))


def test_model_version_mismatch_is_reported_before_unpickling(monkeypatch):
    predictor = CropPredictor.__new__(CropPredictor)
    predictor.model = None
    predictor.profiles = {}
    predictor.ranges = {}
    predictor.metrics = {}
    monkeypatch.setattr(predictor_module.sklearn, "__version__", "0.0.0")
    monkeypatch.setattr(
        predictor_module.joblib,
        "load",
        lambda *_: pytest.fail("incompatible model must not be unpickled"),
    )

    with pytest.raises(ModelCompatibilityError, match="scikit-learn"):
        predictor.load()
