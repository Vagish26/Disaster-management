import math
from typing import Tuple

EARTH_RADIUS_METERS = 6371000.0

def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Computes the great-circle distance between two GPS coordinates in meters.
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_METERS * c

def calculate_slope(elev_source_m: float, elev_target_m: float, distance_m: float) -> Tuple[float, float]:
    """
    Computes edge slope in degrees and percentage gradient.
    Returns: (slope_degrees, slope_percent)
    """
    if distance_m <= 0.0:
        return 0.0, 0.0
    delta_elev = elev_target_m - elev_source_m
    slope_pct = (delta_elev / distance_m) * 100.0
    slope_deg = math.degrees(math.atan2(delta_elev, distance_m))
    return slope_deg, slope_pct
