import numpy as np
from typing import List, Tuple, Dict, Any

class SpatialKFoldSplitter:
    """
    Spatial block / geographic train-test splitter to prevent spatial autocorrelation leakage.
    Splits samples based on geographic coordinates (e.g. latitude partitioning across the Adyar river basin).
    """
    def __init__(self, n_splits: int = 3, split_axis: str = "lat"):
        self.n_splits = n_splits
        self.split_axis = split_axis

    def split(self, data: List[Dict[str, Any]]) -> List[Tuple[List[int], List[int]]]:
        """
        Returns list of (train_indices, test_indices) tuples.
        """
        coords = np.array([d[self.split_axis] for d in data])
        # Sort indices by spatial coordinate
        sorted_indices = np.argsort(coords)
        folds = np.array_split(sorted_indices, self.n_splits)

        splits = []
        for i in range(self.n_splits):
            test_idx = list(folds[i])
            train_idx = [idx for j, fold in enumerate(folds) if j != i for idx in fold]
            splits.append((train_idx, test_idx))

        return splits

def spatial_train_test_split(
    data: List[Dict[str, Any]],
    test_ratio: float = 0.3,
    split_boundary_lat: float = 13.01
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Geographic split: Train on North Chennai (lat >= split_boundary), Test on South Chennai (lat < split_boundary).
    """
    train_data = []
    test_data = []
    for row in data:
        if row["lat"] >= split_boundary_lat:
            train_data.append(row)
        else:
            test_data.append(row)

    # In case of imbalanced spatial partition, ensure both have data
    if len(train_data) == 0 or len(test_data) == 0:
        cutoff = int(len(data) * (1.0 - test_ratio))
        return data[:cutoff], data[cutoff:]

    return train_data, test_data
