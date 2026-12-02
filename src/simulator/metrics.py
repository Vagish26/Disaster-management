from typing import List, Dict, Any
import numpy as np

class SimulationMetricsLogger:
    """
    Logs and calculates per-evacuee outcomes and network-level congestion statistics.
    """
    def __init__(self):
        self.evacuee_logs: List[Dict[str, Any]] = []
        self.step_congestion_logs: List[Dict[str, float]] = []
        self.shelter_overflow_count: int = 0
        self.replan_latencies_ms: List[float] = []

    def log_evacuee(
        self,
        evacuee_id: str,
        origin: str,
        assigned_shelter: str,
        final_shelter: str,
        status: str,
        evacuation_time_s: float,
        cumulative_hazard_exposure: float,
        replans_count: int,
        replans_latencies: List[float]
    ):
        self.evacuee_logs.append({
            "evacuee_id": evacuee_id,
            "origin": origin,
            "assigned_shelter": assigned_shelter,
            "final_shelter": final_shelter,
            "status": status,
            "evacuation_time_s": evacuation_time_s,
            "cumulative_hazard_exposure": cumulative_hazard_exposure,
            "replans_count": replans_count,
            "replans_latencies_ms": replans_latencies
        })
        self.replan_latencies_ms.extend(replans_latencies)

    def log_step_congestion(self, time_s: float, edge_congestion_dict: Dict[str, float]):
        if edge_congestion_dict:
            values = list(edge_congestion_dict.values())
            self.step_congestion_logs.append({
                "time_s": time_s,
                "mean_congestion": float(np.mean(values)),
                "peak_congestion": float(np.max(values))
            })

    def record_shelter_overflow(self):
        self.shelter_overflow_count += 1

    def compute_summary(self) -> Dict[str, Any]:
        total_evacuees = len(self.evacuee_logs)
        if total_evacuees == 0:
            return {"error": "No evacuees simulated"}

        successful = [e for e in self.evacuee_logs if e["status"] == "evacuated"]
        trapped = [e for e in self.evacuee_logs if e["status"] == "trapped"]
        diverted = [e for e in self.evacuee_logs if e["status"] == "diverted"]

        evac_times = [e["evacuation_time_s"] for e in successful] if successful else [0.0]
        hazard_exposures = [e["cumulative_hazard_exposure"] for e in self.evacuee_logs]

        mean_cong_list = [sc["mean_congestion"] for sc in self.step_congestion_logs] if self.step_congestion_logs else [0.0]
        peak_cong_list = [sc["peak_congestion"] for sc in self.step_congestion_logs] if self.step_congestion_logs else [0.0]

        mean_replan_latency = float(np.mean(self.replan_latencies_ms)) if self.replan_latencies_ms else 0.0
        p95_replan_latency = float(np.percentile(self.replan_latencies_ms, 95)) if self.replan_latencies_ms else 0.0

        success_rate = (len(successful) / total_evacuees) * 100.0

        return {
            "total_evacuees": total_evacuees,
            "evacuated_count": len(successful),
            "trapped_count": len(trapped),
            "diverted_count": len(diverted),
            "success_rate_pct": round(success_rate, 2),
            "mean_evacuation_time_s": round(float(np.mean(evac_times)), 2),
            "median_evacuation_time_s": round(float(np.median(evac_times)), 2),
            "std_evacuation_time_s": round(float(np.std(evac_times)), 2),
            "mean_hazard_exposure": round(float(np.mean(hazard_exposures)), 4),
            "peak_network_congestion_vc": round(float(np.max(peak_cong_list)), 3),
            "mean_network_congestion_vc": round(float(np.mean(mean_cong_list)), 3),
            "shelter_overflow_count": self.shelter_overflow_count,
            "total_replans_executed": len(self.replan_latencies_ms),
            "mean_replan_latency_ms": round(mean_replan_latency, 3),
            "p95_replan_latency_ms": round(p95_replan_latency, 3),
            "evacuee_details": self.evacuee_logs
        }
