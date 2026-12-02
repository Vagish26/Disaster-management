import heapq
import time
from typing import Dict, List, Any, Optional
from src.routing.cost_model import GeneralizedCostCalculator

class DijkstraRouter:
    """
    Multi-criteria Dijkstra shortest-path router.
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

        distances: Dict[str, float] = {node_id: float("inf") for node_id in self.nodes}
        travel_times: Dict[str, float] = {node_id: float("inf") for node_id in self.nodes}
        hazards: Dict[str, float] = {node_id: 0.0 for node_id in self.nodes}
        previous: Dict[str, Optional[str]] = {node_id: None for node_id in self.nodes}
        previous_edge: Dict[str, Optional[Dict[str, Any]]] = {node_id: None for node_id in self.nodes}

        distances[origin] = 0.0
        travel_times[origin] = 0.0

        # Min-heap stores: (cost, current_node, current_departure_time)
        pq = [(0.0, origin, departure_time)]
        nodes_explored = 0

        while pq:
            current_cost, u, curr_time = heapq.heappop(pq)
            nodes_explored += 1

            if u == destination:
                break

            if current_cost > distances[u]:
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

                new_cost = current_cost + cost_res["generalized_cost"]
                new_travel_time = travel_times[u] + cost_res["travel_time_s"]
                new_dep_time = curr_time + cost_res["travel_time_s"]

                if new_cost < distances[v]:
                    distances[v] = new_cost
                    travel_times[v] = new_travel_time
                    hazards[v] = hazards[u] + cost_res["hazard"]
                    previous[v] = u
                    previous_edge[v] = edge
                    heapq.heappush(pq, (new_cost, v, new_dep_time))

        compute_latency_s = time.perf_counter() - start_clock

        # Reconstruct path
        if distances[destination] == float("inf"):
            return {
                "success": False,
                "algorithm": "dijkstra",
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
            "algorithm": "dijkstra",
            "origin": origin,
            "destination": destination,
            "path": path,
            "edges": edge_path,
            "total_cost": round(distances[destination], 4),
            "total_travel_time_s": round(travel_times[destination], 2),
            "cumulative_hazard": round(hazards[destination], 4),
            "nodes_explored": nodes_explored,
            "latency_ms": round(compute_latency_s * 1000.0, 3)
        }

import math
