import time
from typing import Dict, Any, List
from src.routing.dijkstra import DijkstraRouter
from src.routing.astar import AStarRouter
from src.routing.time_dependent_astar import TimeDependentAStarRouter
from src.routing.d_star_lite import DStarLiteRouter

class RouterBenchmark:
    """
    Harness comparing all 4 evacuation routing algorithms under static and dynamic flood conditions.
    """
    def __init__(self, network: Dict[str, Any]):
        self.network = network
        self.dijkstra = DijkstraRouter(network)
        self.astar = AStarRouter(network)
        self.time_dep_astar = TimeDependentAStarRouter(network)
        self.d_star_lite = DStarLiteRouter(network)

    def run_comparison(
        self,
        origin: str,
        destination: str,
        departure_time: float = 0.0,
        hazard_overrides: Dict[str, float] = None
    ) -> Dict[str, Any]:
        hazard_overrides = hazard_overrides or {}

        # 1. Dijkstra
        res_dijkstra = self.dijkstra.plan_route(origin, destination, departure_time, hazard_overrides=hazard_overrides)

        # 2. A*
        res_astar = self.astar.plan_route(origin, destination, departure_time, hazard_overrides=hazard_overrides)

        # 3. Time Dependent A*
        hazard_sched = {eid: {int(departure_time): haz} for eid, haz in hazard_overrides.items()}
        res_td_astar = self.time_dep_astar.plan_route(origin, destination, departure_time, dynamic_hazard_schedule=hazard_sched)

        # 4. D* Lite
        res_d_star = self.d_star_lite.plan_route(origin, destination, departure_time, hazard_overrides=hazard_overrides)

        return {
            "origin": origin,
            "destination": destination,
            "algorithms": {
                "dijkstra": res_dijkstra,
                "a_star": res_astar,
                "time_dependent_astar": res_td_astar,
                "d_star_lite": res_d_star
            }
        }
