import copy
import json
import random
import time
from pathlib import Path
from typing import Dict, List, Any, Optional

from src.config import settings, SCENARIO_DATA_DIR, PROCESSED_DATA_DIR
from src.data_ingestion.shelter_loader import ShelterManager
from src.routing.d_star_lite import DStarLiteRouter
from src.routing.astar import AStarRouter
from src.simulator.bpr_congestion import BPRCongestionModel
from src.simulator.metrics import SimulationMetricsLogger

class EvacueeAgent:
    def __init__(self, agent_id: str, origin: str, target_shelter_node: str, route_edges: List[str], departure_time: float = 0.0):
        self.id = agent_id
        self.origin = origin
        self.target_shelter_node = target_shelter_node
        self.assigned_shelter_id = target_shelter_node.replace("NODE_", "")
        self.current_route_edges = list(route_edges)
        self.departure_time = departure_time
        
        self.status = "pending"  # pending, en_route, evacuated, trapped, diverted
        self.current_edge_idx = 0
        self.dist_along_edge_m = 0.0
        self.cumulative_hazard_exposure = 0.0
        self.evacuation_time_s = 0.0
        self.replan_latencies: List[float] = []
        self.final_shelter = self.assigned_shelter_id

class DiscreteTimeSimulator:
    """
    Time-stepped discrete simulation engine (Phase 6) that models evacuee movement,
    dynamic BPR congestion, evolving flood hazards, dynamic replanning, and shelter capacity.
    """
    def __init__(
        self,
        network: Dict[str, Any] = None,
        step_seconds: int = 30,
        random_seed: Optional[int] = 42
    ):
        if random_seed is not None:
            random.seed(random_seed)

        if network is None:
            net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
            with open(net_path, "r", encoding="utf-8") as f:
                self.network = json.load(f)
        else:
            self.network = network

        self.step_seconds = step_seconds
        self.bpr = BPRCongestionModel()
        self.shelter_mgr = ShelterManager()
        self.metrics = SimulationMetricsLogger()
        self.router = DStarLiteRouter(self.network)
        self.fallback_router = AStarRouter(self.network)

        # Network edge lookup maps
        self.edge_map: Dict[str, Dict[str, Any]] = {e["id"]: copy.deepcopy(e) for e in self.network["edges"]}
        self.node_map: Dict[str, Dict[str, Any]] = self.network["nodes"]

        # Dynamic state
        self.current_time_s: float = 0.0
        self.agents: List[EvacueeAgent] = []
        self.hazard_scenario_events: List[Dict[str, Any]] = []
        self.edge_current_volumes: Dict[str, float] = {e["id"]: 0.0 for e in self.network["edges"]}

    def load_scenario(self, scenario_filename: str = "chennai_2015_flood_replay.json"):
        scenario_path = SCENARIO_DATA_DIR / scenario_filename
        if not scenario_path.exists():
            return
        with open(scenario_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            self.hazard_scenario_events = sorted(data.get("hazard_evolution", []), key=lambda x: x["time_seconds"])

    def generate_evacuation_demand(self, count: int = 200, origins: Optional[List[str]] = None) -> List[EvacueeAgent]:
        """
        Synthesizes evacuee population from vulnerable flood plain origins to designated shelters.
        """
        valid_origins = origins or [
            "N_MUDICHUR_01", "N_VELACHERY_01", "N_SAIDAPET_01",
            "N_KOTTUR_01", "N_MADIPAKKAM_01", "N_RAMAPURAM_01"
        ]
        shelter_nodes = [nid for nid, node in self.node_map.items() if node.get("is_shelter")]

        self.agents = []
        for i in range(count):
            orig = random.choice(valid_origins)
            # Pick a preferred shelter (e.g. closest or random shelter)
            dest_shelter = random.choice(shelter_nodes)
            
            # Initial route plan via A*
            route_res = self.fallback_router.plan_route(orig, dest_shelter)
            assigned_edges = route_res.get("edges", [])
            dep_delay = random.uniform(0.0, 300.0)  # Depart within first 5 minutes

            agent = EvacueeAgent(
                agent_id=f"EVAC_{i+1:04d}",
                origin=orig,
                target_shelter_node=dest_shelter,
                route_edges=assigned_edges,
                departure_time=dep_delay
            )
            self.agents.append(agent)

        return self.agents

    def _apply_hazard_updates_at_time(self, t: float):
        """
        Checks scenario hazard progression and updates edge/node statuses.
        """
        for event in self.hazard_scenario_events:
            if event["time_seconds"] <= t and not event.get("_applied", False):
                # Apply edge hazards
                for eid, edata in event.get("affected_edges", {}).items():
                    candidate_ids = [eid] if eid.endswith(("_FWD", "_REV")) else [f"{eid}_FWD", f"{eid}_REV"]
                    for full_id in candidate_ids:
                        if full_id in self.edge_map:
                            self.edge_map[full_id]["hazard_level"] = edata["hazard_level"]
                            self.edge_map[full_id]["is_blocked"] = edata.get("blocked", False)
                            u = self.edge_map[full_id]["source"]
                            v = self.edge_map[full_id]["target"]
                            self.router.update_edge_hazard_or_block(
                                u, v,
                                new_hazard=edata["hazard_level"],
                                is_blocked=edata.get("blocked", False)
                            )
                event["_applied"] = True

    def _replan_agent(self, agent: EvacueeAgent, current_node: str) -> bool:
        """
        Executes dynamic replanning for an agent whose path is blocked by rising flood hazard.
        """
        t0 = time.perf_counter()
        active_hazards = {eid: e["hazard_level"] for eid, e in self.edge_map.items()}

        # Attempt to reach assigned shelter first
        res = self.router.plan_route(
            origin=current_node,
            destination=agent.target_shelter_node,
            departure_time=self.current_time_s,
            hazard_overrides=active_hazards
        )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        agent.replan_latencies.append(round(latency_ms, 3))

        if res["success"] and res["edges"]:
            agent.current_route_edges = res["edges"]
            agent.current_edge_idx = 0
            agent.dist_along_edge_m = 0.0
            return True

        # If original shelter is cut off, find any reachable alternative shelter
        shelter_nodes = [nid for nid, node in self.node_map.items() if node.get("is_shelter") and nid != agent.target_shelter_node]
        for alt_shelter in shelter_nodes:
            t_alt = time.perf_counter()
            alt_res = self.router.plan_route(
                origin=current_node,
                destination=alt_shelter,
                departure_time=self.current_time_s,
                hazard_overrides=active_hazards
            )
            lat_alt = (time.perf_counter() - t_alt) * 1000.0
            agent.replan_latencies.append(round(lat_alt, 3))

            if alt_res["success"] and alt_res["edges"]:
                agent.current_route_edges = alt_res["edges"]
                agent.current_edge_idx = 0
                agent.dist_along_edge_m = 0.0
                agent.target_shelter_node = alt_shelter
                agent.final_shelter = alt_shelter.replace("NODE_", "")
                agent.status = "diverted"
                return True

        agent.status = "trapped"
        return False

    def step(self):
        """
        Advances the discrete simulation by one time step (e.g., 30 seconds).
        """
        self.current_time_s += self.step_seconds
        self._apply_hazard_updates_at_time(self.current_time_s)

        # 1. Recalculate edge volumes based on active agents
        edge_counts = {eid: 0.0 for eid in self.edge_map}
        for agent in self.agents:
            if agent.status in ("en_route", "diverted"):
                if agent.current_edge_idx < len(agent.current_route_edges):
                    curr_edge_id = agent.current_route_edges[agent.current_edge_idx]
                    if curr_edge_id in edge_counts:
                        edge_counts[curr_edge_id] += 1.0
        self.edge_current_volumes = edge_counts

        # Log congestion stats for this step
        step_cong = {
            eid: edge_counts[eid] / max(1.0, float(self.edge_map[eid].get("capacity", 1500.0)))
            for eid in self.edge_map
        }
        self.metrics.log_step_congestion(self.current_time_s, step_cong)

        # 2. Advance agents
        for agent in self.agents:
            if agent.status == "pending":
                if self.current_time_s >= agent.departure_time:
                    agent.status = "en_route"
                else:
                    continue

            if agent.status not in ("en_route", "diverted"):
                continue

            if agent.current_edge_idx >= len(agent.current_route_edges):
                # Arrived at destination shelter!
                shelter_accepted = self.shelter_mgr.record_intake(agent.final_shelter, 1)
                if not shelter_accepted:
                    self.metrics.record_shelter_overflow()
                agent.status = "evacuated"
                agent.evacuation_time_s = self.current_time_s - agent.departure_time
                self.metrics.log_evacuee(
                    evacuee_id=agent.id,
                    origin=agent.origin,
                    assigned_shelter=agent.assigned_shelter_id,
                    final_shelter=agent.final_shelter,
                    status=agent.status,
                    evacuation_time_s=agent.evacuation_time_s,
                    cumulative_hazard_exposure=agent.cumulative_hazard_exposure,
                    replans_count=len(agent.replan_latencies),
                    replans_latencies=agent.replan_latencies
                )
                continue

            current_edge_id = agent.current_route_edges[agent.current_edge_idx]
            edge = self.edge_map.get(current_edge_id)
            if not edge:
                agent.status = "trapped"
                continue

            # Check if edge is blocked or critical hazard
            if edge.get("is_blocked") or edge.get("hazard_level", 0.0) >= 0.95:
                # Trigger dynamic replanning from source of current edge
                replan_ok = self._replan_agent(agent, edge["source"])
                if not replan_ok:
                    agent.evacuation_time_s = self.current_time_s - agent.departure_time
                    self.metrics.log_evacuee(
                        evacuee_id=agent.id,
                        origin=agent.origin,
                        assigned_shelter=agent.assigned_shelter_id,
                        final_shelter=agent.final_shelter,
                        status=agent.status,
                        evacuation_time_s=agent.evacuation_time_s,
                        cumulative_hazard_exposure=agent.cumulative_hazard_exposure,
                        replans_count=len(agent.replan_latencies),
                        replans_latencies=agent.replan_latencies
                    )
                    continue
                else:
                    current_edge_id = agent.current_route_edges[agent.current_edge_idx]
                    edge = self.edge_map[current_edge_id]

            # Compute effective velocity using BPR function
            vol = self.edge_current_volumes.get(current_edge_id, 0.0)
            hazard = edge.get("hazard_level", 0.0)
            eff_speed_kmh = self.bpr.calculate_effective_speed_kmh(
                free_flow_speed_kmh=edge["free_flow_speed_kmh"],
                current_volume=vol,
                capacity=edge["capacity"],
                hazard_level=hazard
            )
            step_distance_m = self.bpr.calculate_step_distance_m(eff_speed_kmh, self.step_seconds)

            # Accrue hazard exposure (hazard * dt in hours)
            hazard_exposure_increment = hazard * (self.step_seconds / 3600.0)
            agent.cumulative_hazard_exposure += hazard_exposure_increment

            # Advance along edge
            agent.dist_along_edge_m += step_distance_m
            if agent.dist_along_edge_m >= edge["length_m"]:
                agent.current_edge_idx += 1
                agent.dist_along_edge_m = 0.0

    def run_simulation(self, max_duration_seconds: int = 3600) -> Dict[str, Any]:
        """
        Runs the full simulation until all agents finish or max duration is reached.
        """
        steps = int(max_duration_seconds / self.step_seconds)
        for _ in range(steps):
            self.step()
            active_count = sum(1 for a in self.agents if a.status in ("pending", "en_route", "diverted"))
            if active_count == 0:
                break

        # Log any unfinished agents
        for agent in self.agents:
            if agent.status in ("en_route", "pending", "diverted"):
                agent.status = "trapped"
                agent.evacuation_time_s = self.current_time_s - agent.departure_time
                self.metrics.log_evacuee(
                    evacuee_id=agent.id,
                    origin=agent.origin,
                    assigned_shelter=agent.assigned_shelter_id,
                    final_shelter=agent.final_shelter,
                    status=agent.status,
                    evacuation_time_s=agent.evacuation_time_s,
                    cumulative_hazard_exposure=agent.cumulative_hazard_exposure,
                    replans_count=len(agent.replan_latencies),
                    replans_latencies=agent.replan_latencies
                )

        return self.metrics.compute_summary()
