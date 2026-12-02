import pytest
import json
from src.config import PROCESSED_DATA_DIR
from src.routing.d_star_lite import DStarLiteRouter

@pytest.fixture
def network():
    net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    with open(net_path, "r", encoding="utf-8") as f:
        return json.load(f)

def test_d_star_lite_initial_plan(network):
    router = DStarLiteRouter(network)
    origin = "N_MUDICHUR_01"
    destination = "NODE_SHELTER_GCC_01"

    res = router.plan_route(origin, destination)
    assert res["success"] is True
    assert res["path"][0] == origin
    assert res["path"][-1] == destination
    assert res["total_cost"] > 0
    assert res["latency_ms"] < 1000.0

def test_d_star_lite_incremental_replan(network):
    router = DStarLiteRouter(network)
    origin = "N_SAIDAPET_01"
    destination = "NODE_SHELTER_GCC_05"

    initial_res = router.plan_route(origin, destination)
    assert initial_res["success"] is True
    initial_path = list(initial_res["path"])

    # Now sever the primary bridge edge dynamically
    router.update_edge_hazard_or_block("N_SAIDAPET_01", "N_KOTTUR_01", new_hazard=1.0, is_blocked=True)
    
    # Replan from current node
    replanned_path = router.extract_current_path()
    assert len(replanned_path) > 0
    assert replanned_path[-1] == destination
    # The direct edge N_SAIDAPET_01 -> N_KOTTUR_01 must not be used consecutively
    for i in range(len(replanned_path) - 1):
        assert not (replanned_path[i] == "N_SAIDAPET_01" and replanned_path[i+1] == "N_KOTTUR_01")

