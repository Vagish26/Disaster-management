import pytest
from src.ml.spatial_split import spatial_train_test_split
from src.ml.flood_susceptibility_model import FloodSusceptibilityModel

def test_spatial_split_no_leakage():
    data = [
        {"id": 1, "lat": 13.08, "lon": 80.20},
        {"id": 2, "lat": 13.06, "lon": 80.22},
        {"id": 3, "lat": 13.02, "lon": 80.21},
        {"id": 4, "lat": 12.98, "lon": 80.19},
        {"id": 5, "lat": 12.92, "lon": 80.12}
    ]
    boundary = 13.01
    train, test = spatial_train_test_split(data, split_boundary_lat=boundary)

    assert len(train) > 0
    assert len(test) > 0
    for t in train:
        assert t["lat"] >= boundary
    for s in test:
        assert s["lat"] < boundary

def test_flood_susceptibility_model_evaluation():
    model = FloodSusceptibilityModel(n_estimators=30, random_state=42)
    res = model.train_and_evaluate()

    assert res["is_trained"] is True
    metrics = res["metrics"]
    assert "precision" in metrics
    assert "recall" in metrics
    assert "f1_score" in metrics
    assert "roc_auc" in metrics
    assert 0.0 <= metrics["f1_score"] <= 1.0

    # ML Honesty requirements
    assert "honesty_disclaimer" in res
    assert res["honesty_disclaimer"]["is_illustrative"] is True
    assert "illustrative empirical benchmarks" in res["honesty_disclaimer"]["statement"]

    # Feature importances
    assert len(res["feature_importance"]) == len(FloodSusceptibilityModel.FEATURE_NAMES)

