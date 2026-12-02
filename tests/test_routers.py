import pytest
import json
from src.config import PROCESSED_DATA_DIR
from src.routing.dijkstra import DijkstraRouter
from src.routing.astar import AStarRouter
from src.routing.time_dependent_astar import TimeDependentAStarRouter
from src.routing.d_star_lite import DStarLiteRouter

@pytest.fixture(scope="module")
def network():
    net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    with open(net_path, "r", encoding="utf-8") as f:
        return json.load(f)

def test_all_routers_find_valid_path(network):
    origin = "N_MUDICHUR_01"
    destination = "NODE_SHELTER_GCC_01"

    dijkstra = DijkstraRouter(network)
    astar = AStarRouter(network)
    td_astar = TimeDependentAStarRouter(network)
    dstar = DStarLiteRouter(network)

    res_dijkstra = dijkstra.plan_route(origin, destination)
    res_astar = astar.plan_route(origin, destination)
    res_td_astar = td_astar.plan_route(origin, destination)
    res_dstar = dstar.plan_route(origin, destination)

    assert res_dijkstra["success"] is True
    assert res_astar["success"] is True
    assert res_td_astar["success"] is True
    assert res_dstar["success"] is True

    assert res_dijkstra["path"][0] == origin
    assert res_dijkstra["path"][-1] == destination
    assert res_astar["path"][0] == origin
    assert res_astar["path"][-1] == destination

def test_router_avoids_blocked_edges(network):
    origin = "N_SAIDAPET_01"
    destination = "NODE_SHELTER_GCC_05"  # Kotturpuram shelter

    # Sever the main direct Saidapet bridge edge
    hazard_overrides = {
        "E_SAIDA_BRIDGE_01_FWD": 1.0,
        "E_SAIDA_BRIDGE_01_REV": 1.0
    }

    astar = AStarRouter(network)
    res = astar.plan_route(origin, destination, hazard_overrides=hazard_overrides)

    assert res["success"] is True
    # The direct severed edge must NOT be in the chosen path
    assert "E_SAIDA_BRIDGE_01_FWD" not in res["edges"]
    assert "E_SAIDA_BRIDGE_01_REV" not in res["edges"]

