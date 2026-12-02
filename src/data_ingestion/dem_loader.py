import json
from pathlib import Path
from typing import Dict, List, Any
from src.utils.geo import haversine_distance_m, calculate_slope
from src.config import RAW_DATA_DIR

class DEMElevationManager:
    """
    Manages elevation data from Copernicus DEM / SRTM and computes slopes for network edges.
    """
    def __init__(self, dem_path: Path = None):
        self.dem_path = dem_path or (RAW_DATA_DIR / "chennai_elevation_dem.json")
        self.elevation_points: List[Dict[str, Any]] = []
        self.load_dem()

    def load_dem(self):
        if not self.dem_path.exists():
            raise FileNotFoundError(f"DEM dataset not found at {self.dem_path}")
        with open(self.dem_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            self.elevation_points = data.get("key_locations", [])

    def get_elevation_m(self, lat: float, lon: float) -> float:
        """
        Interpolates elevation using Inverse Distance Weighting (IDW) over reference DEM stations.
        """
        if not self.elevation_points:
            return 10.0  # Default coastal plain elevation

        weights_sum = 0.0
        elev_sum = 0.0
        for pt in self.elevation_points:
            d = haversine_distance_m(lat, lon, pt["lat"], pt["lon"])
            if d < 10.0:  # Direct hit
                return float(pt["elevation_m"])
            weight = 1.0 / (d ** 2)
            weights_sum += weight
            elev_sum += weight * float(pt["elevation_m"])

        return elev_sum / weights_sum if weights_sum > 0 else 10.0

    def compute_edge_slope(self, src_lat: float, src_lon: float, tgt_lat: float, tgt_lon: float, length_m: float = None):
        elev_src = self.get_elevation_m(src_lat, src_lon)
        elev_tgt = self.get_elevation_m(tgt_lat, tgt_lon)
        if length_m is None or length_m <= 0:
            length_m = haversine_distance_m(src_lat, src_lon, tgt_lat, tgt_lon)
        slope_deg, slope_pct = calculate_slope(elev_src, elev_tgt, length_m)
        return {
            "elev_source_m": round(elev_src, 2),
            "elev_target_m": round(elev_tgt, 2),
            "slope_deg": round(slope_deg, 3),
            "slope_pct": round(slope_pct, 2)
        }
