import math
from typing import Dict, Any, Optional
from src.config import settings, AHPWeights
from src.routing.fifo import enforce_fifo_traversal_time

class GeneralizedCostCalculator:
    """
    Computes multi-criteria generalized edge impedance and travel time
    according to docs/COST_MODEL.md with FIFO guarantee.
    """
    def __init__(self, weights: Optional[AHPWeights] = None):
        self.weights = weights or settings.ahp_weights
        self._prev_evaluations: Dict[str, Dict[str, float]] = {}

    def calculate_bpr_travel_time(
        self,
        length_m: float,
        free_flow_speed_kmh: float,
        current_volume: float,
        capacity: float,
        hazard_level: float = 0.0
    ) -> float:
        """
        BPR travel time adjusted for congestion and road surface water impairment:
        T = T0 * (1 + alpha * (V/C)^beta) / max(0.1, 1 - 0.7 * hazard_level)
        """
        free_flow_speed_ms = max(1.0, (free_flow_speed_kmh * 1000.0) / 3600.0)
        t0 = length_m / free_flow_speed_ms

        vc_ratio = current_volume / max(1.0, capacity)
        bpr_factor = 1.0 + settings.bpr_alpha * (vc_ratio ** settings.bpr_beta)
        
        # Hazard water resistance factor slows vehicle velocity
        water_slowdown = max(0.15, 1.0 - 0.75 * min(1.0, hazard_level))
        
        travel_time = (t0 * bpr_factor) / water_slowdown
        return max(0.5, travel_time)

    def calculate_cost_and_time(
        self,
        edge: Dict[str, Any],
        departure_time: float = 0.0,
        current_volume: float = 0.0,
        dynamic_hazard: Optional[float] = None
    ) -> Dict[str, float]:
        """
        Calculates multi-criteria normalized cost and FIFO-guaranteed travel time.
        """
        if edge.get("is_blocked", False):
            return {
                "generalized_cost": float("inf"),
                "travel_time_s": float("inf"),
                "is_blocked": True
            }

        length_m = float(edge.get("length_m", 100.0))
        free_flow_speed_kmh = float(edge.get("free_flow_speed_kmh", 50.0))
        capacity = float(edge.get("capacity", 1500.0))
        slope_pct = float(edge.get("slope_pct", 0.0))
        base_rel = float(edge.get("base_reliability", 0.90))

        # Dynamic hazard level (overrides static edge hazard if provided)
        hazard = float(dynamic_hazard if dynamic_hazard is not None else edge.get("hazard_level", 0.0))
        hazard = min(1.0, max(0.0, hazard))

        if hazard >= 0.95:  # Critical road inundation severing the route
            return {
                "generalized_cost": float("inf"),
                "travel_time_s": float("inf"),
                "is_blocked": True
            }

        raw_travel_time = self.calculate_bpr_travel_time(
            length_m=length_m,
            free_flow_speed_kmh=free_flow_speed_kmh,
            current_volume=current_volume,
            capacity=capacity,
            hazard_level=hazard
        )

        # Enforce FIFO property for time-varying lookup
        edge_id = edge.get("id", "UNKNOWN")
        prev = self._prev_evaluations.get(edge_id)
        if prev:
            fifo_travel_time = enforce_fifo_traversal_time(
                raw_traversal_time=raw_travel_time,
                departure_time=departure_time,
                prev_departure_time=prev["time"],
                prev_traversal_time=prev["duration"]
            )
        else:
            fifo_travel_time = raw_travel_time

        self._prev_evaluations[edge_id] = {
            "time": departure_time,
            "duration": fifo_travel_time
        }

        # Normalizations in [0, 1]
        norm_dist = min(1.0, max(0.0, (length_m - 10.0) / (10000.0 - 10.0)))
        norm_time = min(1.0, max(0.0, (fifo_travel_time - 0.5) / (3600.0 - 0.5)))
        norm_hazard = hazard

        # Reliability drops with flood hazard: R = base_rel * exp(-1.8 * hazard)
        dynamic_rel = base_rel * math.exp(-1.8 * hazard)
        norm_rel_penalty = min(1.0, max(0.0, 1.0 - dynamic_rel))

        norm_slope = min(1.0, max(0.0, abs(slope_pct) / 15.0))

        w = self.weights
        generalized_cost = (
            w.hazard * norm_hazard +
            w.reliability * norm_rel_penalty +
            w.travel_time * norm_time +
            w.distance * norm_dist +
            w.slope * norm_slope
        )

        return {
            "generalized_cost": round(generalized_cost, 6),
            "travel_time_s": round(fifo_travel_time, 2),
            "hazard": round(hazard, 4),
            "reliability": round(dynamic_rel, 4),
            "norm_dist": round(norm_dist, 4),
            "norm_time": round(norm_time, 4),
            "is_blocked": False
        }
