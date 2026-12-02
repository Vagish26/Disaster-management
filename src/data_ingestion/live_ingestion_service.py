import time
import math
from typing import Dict, Any, List, Callable, Optional
from src.data_ingestion.mock_sensor_feed import MockSensorFeedAdapter
from src.data_ingestion.weather_adapter import BaseWeatherAdapter, OpenMeteoWeatherAdapter
from src.utils.logging import logger

class LiveIngestionService:
    """
    Scheduled ingestion service with pluggable adapter interface (Phase 3).
    Polls sensor feeds and weather APIs, updates edge hazards/reliability,
    and triggers rolling recomputation callbacks.
    """
    def __init__(
        self,
        network: Dict[str, Any],
        weather_adapter: Optional[BaseWeatherAdapter] = None,
        sensor_feed: Optional[MockSensorFeedAdapter] = None
    ):
        self.network = network
        self.weather_adapter = weather_adapter or OpenMeteoWeatherAdapter()
        self.sensor_feed = sensor_feed or MockSensorFeedAdapter()
        
        # Edge index map for fast updates
        self.edge_map: Dict[str, Dict[str, Any]] = {e["id"]: e for e in self.network["edges"]}
        self.recomputation_listeners: List[Callable[[Dict[str, Any]], None]] = []
        self.current_sim_time_s: float = 0.0
        self.ingestion_tick_count: int = 0

    def register_recomputation_listener(self, callback: Callable[[Dict[str, Any]], None]):
        self.recomputation_listeners.append(callback)

    def trigger_scheduled_ingestion_tick(self, advance_time_by_s: float = 300.0) -> Dict[str, Any]:
        """
        Executes one scheduled ingestion cycle:
        1. Ingests mock sensor readings for current time step.
        2. Ingests weather telemetry.
        3. Updates edge hazards and dynamic reliability.
        4. Triggers recomputation callbacks if significant hazard changes occurred.
        """
        self.current_sim_time_s += advance_time_by_s
        self.ingestion_tick_count += 1
        
        telemetry = self.sensor_feed.poll_telemetry_at_time(self.current_sim_time_s)
        weather_info = self.weather_adapter.fetch_current_weather(lat=13.04, lon=80.20)
        
        updated_edges: Dict[str, Dict[str, Any]] = {}

        # Apply sensor telemetry to network edges
        for base_eid, sdata in telemetry.get("edge_sensors", {}).items():
            for suffix in ["_FWD", "_REV"]:
                full_id = f"{base_eid}{suffix}" if not base_eid.endswith(("_FWD", "_REV")) else base_eid
                if full_id in self.edge_map:
                    edge = self.edge_map[full_id]
                    old_hazard = edge.get("hazard_level", 0.0)
                    new_hazard = sdata["hazard_level"]
                    is_blocked = sdata.get("blocked", False)

                    edge["hazard_level"] = new_hazard
                    edge["is_blocked"] = is_blocked
                    
                    # Update dynamic reliability
                    base_rel = edge.get("base_reliability", 0.90)
                    edge["current_reliability"] = 0.0 if is_blocked else round(base_rel * math.exp(-1.8 * new_hazard), 4)

                    if abs(new_hazard - old_hazard) > 0.05 or is_blocked:
                        updated_edges[full_id] = {
                            "hazard": new_hazard,
                            "reliability": edge["current_reliability"],
                            "blocked": is_blocked
                        }

        # If edges updated, trigger rolling recomputations
        if updated_edges:
            logger.info(f"Ingestion tick {self.ingestion_tick_count}: {len(updated_edges)} edges modified by telemetry")
            for listener in self.recomputation_listeners:
                try:
                    listener(updated_edges)
                except Exception as e:
                    logger.error(f"Error executing recomputation listener: {e}")

        return {
            "tick": self.ingestion_tick_count,
            "sim_time_s": self.current_sim_time_s,
            "weather": weather_info,
            "updated_edge_count": len(updated_edges),
            "updated_edges": updated_edges
        }
