import time
import json
import numpy as np
import pytest
from src.config import PROCESSED_DATA_DIR
from src.routing.d_star_lite import DStarLiteRouter

@pytest.fixture(scope="module")
def network():
    net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    with open(net_path, "r", encoding="utf-8") as f:
        return json.load(f)

def test_single_evacuee_replan_under_one_second(network):
    """
    SLA Verification: Replanning a single evacuee must complete in under 1 second (< 1000 ms).
    """
    router = DStarLiteRouter(network)
    origin = "N_MUDICHUR_01"
    destination = "NODE_SHELTER_GCC_01"

    # Initial plan
    router.plan_route(origin, destination)

    latencies_ms = []
    # Test 50 incremental replans under varying severed edge conditions
    test_edges = list(network["edges"])[:50]

    for edge in test_edges:
        u = edge["source"]
        v = edge["target"]
        
        t0 = time.perf_counter()
        # Incrementally sever/block edge
        router.update_edge_hazard_or_block(u, v, new_hazard=0.98, is_blocked=True)
        path = router.extract_current_path()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        # Restore edge for next trial
        router.update_edge_hazard_or_block(u, v, new_hazard=0.0, is_blocked=False)

    mean_lat = float(np.mean(latencies_ms))
    p95_lat = float(np.percentile(latencies_ms, 95))
    p99_lat = float(np.percentile(latencies_ms, 99))
    max_lat = float(np.max(latencies_ms))

    print(f"\n[LATENCY REPORT] Mean: {mean_lat:.3f}ms, P95: {p95_lat:.3f}ms, P99: {p99_lat:.3f}ms, Max: {max_lat:.3f}ms")

    # Strict SLA Assertions
    assert max_lat < 1000.0, f"Max replanning latency ({max_lat:.2f}ms) exceeded 1000ms SLA target"
    assert p95_lat < 100.0, f"P95 latency ({p95_lat:.2f}ms) expected to be well below 100ms"

