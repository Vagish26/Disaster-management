import pytest
import json
from src.config import PROCESSED_DATA_DIR
from src.simulator.discrete_time_engine import DiscreteTimeSimulator
from src.simulator.bpr_congestion import BPRCongestionModel

@pytest.fixture
def network():
    net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    with open(net_path, "r", encoding="utf-8") as f:
        return json.load(f)

def test_bpr_congestion_behavior():
    bpr = BPRCongestionModel()
    free_speed = 60.0
    capacity = 1000.0

    # Uncongested
    speed_empty = bpr.calculate_effective_speed_kmh(free_speed, current_volume=0.0, capacity=capacity, hazard_level=0.0)
    assert speed_empty == pytest.approx(60.0, rel=1e-2)

    # Congested (V/C = 1.2)
    speed_congested = bpr.calculate_effective_speed_kmh(free_speed, current_volume=1200.0, capacity=capacity, hazard_level=0.0)
    assert speed_congested < speed_empty

    # Flooded road
    speed_flooded = bpr.calculate_effective_speed_kmh(free_speed, current_volume=0.0, capacity=capacity, hazard_level=0.5)
    assert speed_flooded < speed_empty

def test_discrete_simulator_execution(network):
    sim = DiscreteTimeSimulator(network=network, step_seconds=30, random_seed=42)
    sim.load_scenario("chennai_2015_flood_replay.json")
    agents = sim.generate_evacuation_demand(count=30)
    assert len(agents) == 30

    summary = sim.run_simulation(max_duration_seconds=1800)
    assert "total_evacuees" in summary
    assert summary["total_evacuees"] == 30
    assert summary["success_rate_pct"] > 50.0
    assert summary["mean_evacuation_time_s"] > 0.0
    assert summary["mean_replan_latency_ms"] < 1000.0

