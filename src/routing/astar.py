import heapq
import time
import math
from typing import Dict, List, Any, Optional
from src.routing.cost_model import GeneralizedCostCalculator
from src.utils.geo import haversine_distance_m

class AStarRouter:
    """
    Multi-criteria A* router using admissible Haversine-based heuristic.
    """
    def __init__(self, network: Dict[str, Any], cost_calc: Optional[GeneralizedCostCalculator] = None):
        self.network = network
        self.nodes = network["nodes"]
        self.edges = network["edges"]
        self.cost_calc = cost_calc or GeneralizedCostCalculator()
        self.adj = self._build_adjacency()

    def _build_adjacency(self) -> Dict[str, List[Dict[str, Any]]]:
        adj = {node_id: [] for node_id in self.nodes}
        for edge in self.edges:
            src = edge["source"]
            if src in adj:
                adj[src].append(edge)
        return adj

    def _heuristic(self, node_id: str, goal_id: str) -> float:
        """
        Admissible heuristic: normalized lower-bound cost based on straight-line distance.
        """
        n1 = self.nodes[node_id]
        n2 = self.nodes[goal_id]
        dist_m = haversine_distance_m(n1["lat"], n1["lon"], n2["lat"], n2["lon"])
        # Min normalized distance factor
        norm_dist = min(1.0, max(0.0, (dist_m - 10.0) / 10000.0))
        # Scaled by distance weight to guarantee admissibility (never overestimates)
        return self.cost_calc.weights.distance * norm_dist

    def plan_route(
        self,
        origin: str,
        destination: str,
        departure_time: float = 0.0,
        edge_volumes: Optional[Dict[str, float]] = None,
        hazard_overrides: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        start_clock = time.perf_counter()
        edge_volumes = edge_volumes or {}
        hazard_overrides = hazard_overrides or {}

        if origin not in self.nodes or destination not in self.nodes:
            raise ValueError(f"Origin {origin} or Destination {destination} not in network")

        g_score: Dict[str, float] = {node_id: float("inf") for node_id in self.nodes}
        travel_times: Dict[str, float] = {node_id: float("inf") for node_id in self.nodes}
        hazards: Dict[str, float] = {node_id: 0.0 for node_id in self.nodes}
        previous: Dict[str, Optional[str]] = {node_id: None for node_id in self.nodes}
        previous_edge: Dict[str, Optional[Dict[str, Any]]] = {node_id: None for node_id in self.nodes}

        g_score[origin] = 0.0
        travel_times[origin] = 0.0

        f_start = self._heuristic(origin, destination)
        # Min-heap stores: (f_score, current_cost, current_node, current_departure_time)
        pq = [(f_start, 0.0, origin, departure_time)]
        nodes_explored = 0

        while pq:
            f, current_cost, u, curr_time = heapq.heappop(pq)
            nodes_explored += 1

            if u == destination:
                break

            if current_cost > g_score[u]:
                continue

            for edge in self.adj.get(u, []):
                v = edge["target"]
                vol = edge_volumes.get(edge["id"], 0.0)
                haz = hazard_overrides.get(edge["id"])

                cost_res = self.cost_calc.calculate_cost_and_time(
                    edge=edge,
                    departure_time=curr_time,
                    current_volume=vol,
                    dynamic_hazard=haz
                )

                if cost_res["is_blocked"] or math.isinf(cost_res["generalized_cost"]):
                    continue

                tentative_g = current_cost + cost_res["generalized_cost"]

                if tentative_g < g_score[v]:
                    g_score[v] = tentative_g
                    travel_times[v] = travel_times[u] + cost_res["travel_time_s"]
                    hazards[v] = hazards[u] + cost_res["hazard"]
                    previous[v] = u
                    previous_edge[v] = edge
                    
                    new_dep_time = curr_time + cost_res["travel_time_s"]
                    f_score = tentative_g + self._heuristic(v, destination)
                    heapq.heappush(pq, (f_score, tentative_g, v, new_dep_time))

        compute_latency_s = time.perf_counter() - start_clock

        if g_score[destination] == float("inf"):
            return {
                "success": False,
                "algorithm": "a_star",
                "origin": origin,
                "destination": destination,
                "path": [],
                "edges": [],
                "total_cost": float("inf"),
                "total_travel_time_s": float("inf"),
                "cumulative_hazard": float("inf"),
                "nodes_explored": nodes_explored,
                "latency_ms": round(compute_latency_s * 1000.0, 3)
            }

        path = []
        edge_path = []
        curr = destination
        while curr is not None:
            path.append(curr)
            edge = previous_edge[curr]
            if edge:
                edge_path.append(edge["id"])
            curr = previous[curr]

        path.reverse()
        edge_path.reverse()

        return {
            "success": True,
            "algorithm": "a_star",
            "origin": origin,
            "destination": destination,
            "path": path,
            "edges": edge_path,
            "total_cost": round(g_score[destination], 4),
            "total_travel_time_s": round(travel_times[destination], 2),
            "cumulative_hazard": round(hazards[destination], 4),
            "nodes_explored": nodes_explored,
            "latency_ms": round(compute_latency_s * 1000.0, 3)
        }
