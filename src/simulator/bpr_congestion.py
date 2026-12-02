from typing import Dict, Any
from src.config import settings

class BPRCongestionModel:
    """
    Bureau of Public Roads (BPR) congestion function for dynamic edge velocity and travel times.
    """
    def __init__(self, alpha: float = None, beta: float = None):
        self.alpha = alpha if alpha is not None else settings.bpr_alpha
        self.beta = beta if beta is not None else settings.bpr_beta

    def calculate_effective_speed_kmh(
        self,
        free_flow_speed_kmh: float,
        current_volume: float,
        capacity: float,
        hazard_level: float = 0.0
    ) -> float:
        """
        Calculates degraded vehicle speed accounting for traffic volume and water obstruction.
        """
        vc_ratio = current_volume / max(1.0, capacity)
        bpr_denom = 1.0 + self.alpha * (vc_ratio ** self.beta)
        speed = free_flow_speed_kmh / bpr_denom

        # Water depth impedes velocity
        hazard_slowdown = max(0.10, 1.0 - 0.75 * min(1.0, hazard_level))
        effective_speed = max(3.0, speed * hazard_slowdown)
        return effective_speed

    def calculate_step_distance_m(
        self,
        speed_kmh: float,
        step_seconds: float = 30.0
    ) -> float:
        speed_ms = (speed_kmh * 1000.0) / 3600.0
        return speed_ms * step_seconds
