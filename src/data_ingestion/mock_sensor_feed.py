import json
from pathlib import Path
from typing import Dict, Any, List
from src.config import SCENARIO_DATA_DIR

class MockSensorFeedAdapter:
    """
    Simulates real-time IoT water-depth sensors and road barrier transponders
    replaying the Chennai 2015 scenario chronologically.
    """
    def __init__(self, scenario_path: Path = None):
        self.scenario_path = scenario_path or (SCENARIO_DATA_DIR / "chennai_2015_flood_replay.json")
        self.timeline: List[Dict[str, Any]] = []
        self._load_timeline()

    def _load_timeline(self):
        if not self.scenario_path.exists():
            return
        with open(self.scenario_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            self.timeline = sorted(data.get("hazard_evolution", []), key=lambda x: x["time_seconds"])

    def poll_telemetry_at_time(self, current_time_s: float) -> Dict[str, Any]:
        """
        Returns latest active sensor telemetry readings at current simulation or clock seconds.
        """
        active_edge_hazards: Dict[str, Dict[str, Any]] = {}
        active_node_sensors: Dict[str, Dict[str, Any]] = {}

        for step in self.timeline:
            if step["time_seconds"] <= current_time_s:
                for nid, ndata in step.get("affected_nodes", {}).items():
                    active_node_sensors[nid] = {
                        "sensor_id": f"SENSOR_{nid}",
                        "water_depth_m": ndata["water_depth_m"],
                        "hazard_level": ndata["hazard_level"],
                        "blocked": ndata.get("blocked", False)
                    }
                for eid, edata in step.get("affected_edges", {}).items():
                    active_edge_hazards[eid] = {
                        "sensor_id": f"RADAR_{eid}",
                        "hazard_level": edata["hazard_level"],
                        "speed_factor": edata.get("speed_factor", 1.0),
                        "blocked": edata.get("blocked", False)
                    }

        return {
            "current_time_s": current_time_s,
            "node_sensors": active_node_sensors,
            "edge_sensors": active_edge_hazards
        }
