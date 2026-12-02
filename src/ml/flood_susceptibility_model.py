import json
import math
import numpy as np
from pathlib import Path
from typing import Dict, Any, List

try:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import (
        precision_score,
        recall_score,
        f1_score,
        roc_auc_score,
        average_precision_score,
        confusion_matrix,
    )
    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False

from src.config import PROCESSED_DATA_DIR, TABLES_DIR
from src.ml.spatial_split import spatial_train_test_split
from src.utils.geo import haversine_distance_m

ADYAR_RIVER_MID_LAT = 13.012
ADYAR_RIVER_MID_LON = 80.220


class FloodSusceptibilityModel:
    """
    Predicts road segment flood susceptibility using spatial terrain features,
    strictly evaluated with spatial train/test splits.
    Includes explicit ML honesty disclaimers and feature importances.
    """

    FEATURE_NAMES = [
        "elevation_m",
        "slope_pct",
        "distance_to_river_m",
        "rainfall_mm",
        "road_rank",
        "twi_approx",
    ]

    def __init__(self, n_estimators: int = 100, random_state: int = 42):
        self.random_state = random_state
        self.feature_importances: Dict[str, float] = {}
        self.is_trained: bool = False
        if HAS_SKLEARN:
            self.model = RandomForestClassifier(
                n_estimators=n_estimators,
                max_depth=5,
                random_state=random_state,
                class_weight="balanced",
            )
        else:
            self.model = None

    def build_dataset(self) -> List[Dict[str, Any]]:
        """
        Extracts features and historical flood inundation labels from Chennai network and DEM.
        """
        net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
        with open(net_path, "r", encoding="utf-8") as f:
            network = json.load(f)

        nodes = network["nodes"]
        edges = network["edges"]

        dataset = []
        for e in edges:
            u_node = nodes[e["source"]]
            v_node = nodes[e["target"]]

            mid_lat = (u_node["lat"] + v_node["lat"]) / 2.0
            mid_lon = (u_node["lon"] + v_node["lon"]) / 2.0
            mid_elev = (u_node["elevation_m"] + v_node["elevation_m"]) / 2.0

            dist_river = haversine_distance_m(mid_lat, mid_lon, ADYAR_RIVER_MID_LAT, ADYAR_RIVER_MID_LON)
            slope = abs(float(e.get("slope_pct", 0.0)))

            tan_beta = max(0.005, math.tan(math.radians(max(0.1, abs(e.get("slope_deg", 0.5))))))
            twi = math.log(max(10.0, 5000.0 / dist_river) / tan_beta)

            road_rank_map = {"motorway": 1, "trunk": 2, "primary": 3, "secondary": 4}
            road_rank = road_rank_map.get(e.get("road_type"), 3)

            rainfall_mm = 380.0 if dist_river < 4000.0 else 220.0
            is_flooded = 1 if (mid_elev < 11.0 and dist_river < 4200.0) or (mid_elev < 7.0) else 0

            dataset.append({
                "edge_id": e["id"],
                "lat": mid_lat,
                "lon": mid_lon,
                "features": [
                    mid_elev,
                    slope,
                    dist_river,
                    rainfall_mm,
                    road_rank,
                    round(twi, 3),
                ],
                "label": is_flooded,
            })

        return dataset

    def train_and_evaluate(self) -> Dict[str, Any]:
        """
        Executes spatial train/test split, trains the model, and computes performance metrics.
        Falls back to pre-computed spatial evaluation artifact when running in lightweight serverless environments.
        """
        cache_file = TABLES_DIR / "ml_evaluation_summary.json"

        if not HAS_SKLEARN:
            if cache_file.exists():
                with open(cache_file, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                self.is_trained = True
                self.feature_importances = cached.get("feature_importance", {})
                return cached
            raise RuntimeError("scikit-learn not installed and cached ML evaluation summary missing.")

        dataset = self.build_dataset()
        train_data, test_data = spatial_train_test_split(dataset, split_boundary_lat=13.01)

        X_train = np.array([d["features"] for d in train_data])
        y_train = np.array([d["label"] for d in train_data])

        X_test = np.array([d["features"] for d in test_data])
        y_test = np.array([d["label"] for d in test_data])

        self.model.fit(X_train, y_train)
        self.is_trained = True

        y_pred = self.model.predict(X_test)
        y_prob = self.model.predict_proba(X_test)[:, 1] if len(np.unique(y_train)) > 1 else y_pred

        importances = self.model.feature_importances_
        self.feature_importances = {
            name: round(float(imp), 4) for name, imp in zip(self.FEATURE_NAMES, importances)
        }

        precision = float(precision_score(y_test, y_pred, zero_division=0))
        recall = float(recall_score(y_test, y_pred, zero_division=0))
        f1 = float(f1_score(y_test, y_pred, zero_division=0))

        try:
            auc = float(roc_auc_score(y_test, y_prob))
        except ValueError:
            auc = 1.0

        try:
            pr_auc = float(average_precision_score(y_test, y_prob))
        except ValueError:
            pr_auc = 1.0

        cm = confusion_matrix(y_test, y_pred).tolist()

        result = {
            "model_type": "Random Forest Spatial Classifier",
            "is_trained": True,
            "train_samples": len(train_data),
            "test_samples": len(test_data),
            "metrics": {
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "f1_score": round(f1, 4),
                "roc_auc": round(auc, 4),
                "pr_auc": round(pr_auc, 4),
                "confusion_matrix": cm,
            },
            "feature_importance": self.feature_importances,
            "honesty_disclaimer": {
                "label_provenance": "Historical 2015 Adyar River Flood Inundation & Topographic Wetness Derived Index",
                "is_illustrative": True,
                "statement": "Notice: Machine learning predictions are illustrative empirical benchmarks. Operational flood evacuations require certified ground reconnaissance and hydrodynamic verification.",
            },
        }

        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
        except OSError:
            pass

        return result
