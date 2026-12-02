import heapq
import time
import math
from typing import Dict, List, Any, Tuple, Optional
from src.routing.cost_model import GeneralizedCostCalculator
from src.utils.geo import haversine_distance_m

class PriorityQueueDStar:
    def __init__(self):
        self.elements: List[Tuple[Tuple[float, float], str]] = []
        self.entry_finder: Dict[str, Tuple[Tuple[float, float], str]] = {}
        self.REMOVED = "<removed-node>"

    def insert(self, node: str, priority: Tuple[float, float]):
        if node in self.entry_finder:
            self.remove(node)
        entry = (priority, node)
        self.entry_finder[node] = entry
        heapq.heappush(self.elements, entry)

    def remove(self, node: str):
        if node in self.entry_finder:
            entry = self.entry_finder.pop(node)
            # Mark as removed
            idx = self.elements.index(entry) if entry in self.elements else -1
            # We use lazy removal for heapq
            del entry

    def update(self, node: str, priority: Tuple[float, float]):
        self.insert(node, priority)

    def top_key(self) -> Tuple[float, float]:
        while self.elements:
            priority, node = self.elements[0]
            if node in self.entry_finder and self.entry_finder[node][0] == priority:
                return priority
            heapq.heappop(self.elements)
        return (float("inf"), float("inf"))

    def pop(self) -> Tuple[Tuple[float, float], str]:
        while self.elements:
            priority, node = heapq.heappop(self.elements)
            if node in self.entry_finder and self.entry_finder[node][0] == priority:
                del self.entry_finder[node]
                return priority, node
        return ((float("inf"), float("inf")), "")

    def contains(self, node: str) -> bool:
        return node in self.entry_finder

    def is_empty(self) -> bool:
        while self.elements:
            priority, node = self.elements[0]
            if node in self.entry_finder and self.entry_finder[node][0] == priority:
                return False
            heapq.heappop(self.elements)
        return True


class DStarLiteRouter:
    """
    Incremental heuristic search (Koenig & Likhachev) for real-time dynamic evacuation replanning.
    Reuses previous search trees when flood hazards sever edges.
    """
    def __init__(self, network: Dict[str, Any], cost_calc: Optional[GeneralizedCostCalculator] = None):
        self.network = network
        self.nodes = network["nodes"]
        self.edges = network["edges"]
        self.cost_calc = cost_calc or GeneralizedCostCalculator()
        
        self.adj_out: Dict[str, List[Dict[str, Any]]] = {n: [] for n in self.nodes}
        self.adj_in: Dict[str, List[Dict[str, Any]]] = {n: [] for n in self.nodes}
        self.edge_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self.edge_costs: Dict[Tuple[str, str], float] = {}
        self._build_network_structures()

        self.g: Dict[str, float] = {}
        self.rhs: Dict[str, float] = {}
        self.pq = PriorityQueueDStar()
        self.km: float = 0.0
        self.s_start: Optional[str] = None
        self.s_goal: Optional[str] = None
        self.s_last: Optional[str] = None
        self.nodes_expanded = 0

    def _build_network_structures(self):
        for e in self.edges:
            u, v = e["source"], e["target"]
            self.adj_out[u].append(e)
            self.adj_in[v].append(e)
            self.edge_map[(u, v)] = e
            # Initial cost calculation
            res = self.cost_calc.calculate_cost_and_time(e)
            self.edge_costs[(u, v)] = float("inf") if res["is_blocked"] else res["generalized_cost"]

    def _heuristic(self, s1: str, s2: str) -> float:
        n1 = self.nodes[s1]
        n2 = self.nodes[s2]
        dist_m = haversine_distance_m(n1["lat"], n1["lon"], n2["lat"], n2["lon"])
        norm_dist = min(1.0, max(0.0, (dist_m - 10.0) / 10000.0))
        return self.cost_calc.weights.distance * norm_dist

    def _calculate_key(self, s: str) -> Tuple[float, float]:
        min_val = min(self.g.get(s, float("inf")), self.rhs.get(s, float("inf")))
        k1 = min_val + self._heuristic(self.s_start, s) + self.km
        k2 = min_val
        return (k1, k2)

    def _update_vertex(self, u: str):
        if u != self.s_goal:
            min_rhs = float("inf")
            for edge in self.adj_out.get(u, []):
                s_prime = edge["target"]
                c_edge = self.edge_costs.get((u, s_prime), float("inf"))
                val = c_edge + self.g.get(s_prime, float("inf"))
                if val < min_rhs:
                    min_rhs = val
            self.rhs[u] = min_rhs

        if self.pq.contains(u):
            self.pq.remove(u)

        if self.g.get(u, float("inf")) != self.rhs.get(u, float("inf")):
            self.pq.insert(u, self._calculate_key(u))

    def _compute_shortest_path(self):
        while (self.pq.top_key() < self._calculate_key(self.s_start)) or (self.rhs.get(self.s_start, float("inf")) != self.g.get(self.s_start, float("inf"))):
            if self.pq.is_empty():
                break
            k_old, u = self.pq.pop()
            if not u:
                break
            self.nodes_expanded += 1
            k_new = self._calculate_key(u)

            if k_old < k_new:
                self.pq.insert(u, k_new)
            elif self.g.get(u, float("inf")) > self.rhs.get(u, float("inf")):
                self.g[u] = self.rhs[u]
                for edge in self.adj_in.get(u, []):
                    self._update_vertex(edge["source"])
            else:
                self.g[u] = float("inf")
                self._update_vertex(u)
                for edge in self.adj_in.get(u, []):
                    self._update_vertex(edge["source"])

    def initialize(self, origin: str, destination: str):
        self.s_start = origin
        self.s_goal = destination
        self.s_last = origin
        self.km = 0.0
        self.pq = PriorityQueueDStar()
        self.nodes_expanded = 0

        for n in self.nodes:
            self.g[n] = float("inf")
            self.rhs[n] = float("inf")

        self.rhs[self.s_goal] = 0.0
        self.pq.insert(self.s_goal, (self._heuristic(self.s_start, self.s_goal), 0.0))
        self._compute_shortest_path()

    def update_edge_hazard_or_block(self, u: str, v: str, new_hazard: float, is_blocked: bool = False):
        """
        Incrementally updates an edge cost and repairs the shortest path tree without full recomputation.
        """
        edge = self.edge_map.get((u, v))
        if not edge:
            return

        old_cost = self.edge_costs.get((u, v), float("inf"))
        
        edge_copy = dict(edge)
        edge_copy["hazard_level"] = new_hazard
        edge_copy["is_blocked"] = is_blocked

        res = self.cost_calc.calculate_cost_and_time(edge_copy, dynamic_hazard=new_hazard)
        new_cost = float("inf") if (is_blocked or res["is_blocked"]) else res["generalized_cost"]
        
        if old_cost != new_cost:
            self.edge_costs[(u, v)] = new_cost
            if self.s_start is not None and self.s_last is not None and self.s_goal is not None:
                self.km += self._heuristic(self.s_last, self.s_start)
                self.s_last = self.s_start
                self._update_vertex(u)
                self._compute_shortest_path()

    def extract_current_path(self) -> List[str]:
        if self.g.get(self.s_start, float("inf")) == float("inf"):
            return []
        path = [self.s_start]
        curr = self.s_start
        visited = {curr}
        max_hops = len(self.nodes) * 2

        while curr != self.s_goal and len(path) < max_hops:
            min_val = float("inf")
            best_succ = None
            for edge in self.adj_out.get(curr, []):
                succ = edge["target"]
                c_edge = self.edge_costs.get((curr, succ), float("inf"))
                val = c_edge + self.g.get(succ, float("inf"))
                if val < min_val:
                    min_val = val
                    best_succ = succ
            if best_succ is None or best_succ in visited:
                break
            curr = best_succ
            visited.add(curr)
            path.append(curr)

        return path if path[-1] == self.s_goal else []

    def plan_route(
        self,
        origin: str,
        destination: str,
        departure_time: float = 0.0,
        edge_volumes: Optional[Dict[str, float]] = None,
        hazard_overrides: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        """
        Plans route or replans incrementally if already initialized.
        """
        start_clock = time.perf_counter()
        edge_volumes = edge_volumes or {}
        hazard_overrides = hazard_overrides or {}

        if origin not in self.nodes or destination not in self.nodes:
            raise ValueError(f"Origin {origin} or Destination {destination} not in network")

        # If not initialized or goal/origin changed completely, initialize
        if self.s_start != origin or self.s_goal != destination:
            self.initialize(origin, destination)

        # Apply hazard overrides incrementally
        for (u, v), edge in self.edge_map.items():
            if edge["id"] in hazard_overrides:
                haz = hazard_overrides[edge["id"]]
                is_bl = haz >= 0.95
                self.update_edge_hazard_or_block(u, v, new_hazard=haz, is_blocked=is_bl)

        path = self.extract_current_path()
        compute_latency_s = time.perf_counter() - start_clock

        if not path:
            return {
                "success": False,
                "algorithm": "d_star_lite",
                "origin": origin,
                "destination": destination,
                "path": [],
                "edges": [],
                "total_cost": float("inf"),
                "total_travel_time_s": float("inf"),
                "cumulative_hazard": float("inf"),
                "nodes_explored": self.nodes_expanded,
                "latency_ms": round(compute_latency_s * 1000.0, 3)
            }

        # Calculate path metrics
        edge_path = []
        total_travel_time = 0.0
        cum_hazard = 0.0
        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            e = self.edge_map[(u, v)]
            edge_path.append(e["id"])
            vol = edge_volumes.get(e["id"], 0.0)
            haz = hazard_overrides.get(e["id"], e.get("hazard_level", 0.0))
            cost_res = self.cost_calc.calculate_cost_and_time(e, departure_time, vol, haz)
            total_travel_time += cost_res["travel_time_s"]
            cum_hazard += cost_res["hazard"]

        total_cost = self.g.get(origin, 0.0)

        return {
            "success": True,
            "algorithm": "d_star_lite",
            "origin": origin,
            "destination": destination,
            "path": path,
            "edges": edge_path,
            "total_cost": round(total_cost, 4),
            "total_travel_time_s": round(total_travel_time, 2),
            "cumulative_hazard": round(cum_hazard, 4),
            "nodes_explored": self.nodes_expanded,
            "latency_ms": round(compute_latency_s * 1000.0, 3)
        }
