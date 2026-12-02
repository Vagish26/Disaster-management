import pytest
from src.routing.fifo import verify_fifo_property, enforce_fifo_traversal_time
from src.routing.cost_model import GeneralizedCostCalculator

def test_fifo_monotonicity_enforcement():
    """
    Test that enforce_fifo_traversal_time strictly prevents overtaking.
    """
    t1 = 100.0
    tau1 = 50.0  # Arrival = 150.0
    
    t2 = 120.0
    raw_tau2 = 10.0  # Without FIFO, arrival = 130.0 (overtaking t1!)
    
    clamped_tau2 = enforce_fifo_traversal_time(
        raw_traversal_time=raw_tau2,
        departure_time=t2,
        prev_departure_time=t1,
        prev_traversal_time=tau1
    )
    
    arr1 = t1 + tau1
    arr2 = t2 + clamped_tau2
    assert arr2 >= arr1, f"Arrival at t2 ({arr2}) must be >= arrival at t1 ({arr1})"
    assert clamped_tau2 == pytest.approx(30.0)

def test_fifo_lookup_in_cost_calculator():
    """
    Test that GeneralizedCostCalculator maintains FIFO across consecutive time lookups.
    """
    calc = GeneralizedCostCalculator()
    edge = {
        "id": "TEST_FIFO_EDGE",
        "length_m": 2000.0,
        "free_flow_speed_kmh": 60.0,
        "capacity": 1500.0,
        "slope_pct": 1.2,
        "base_reliability": 0.90,
        "hazard_level": 0.20,
        "is_blocked": False
    }

    t1 = 0.0
    res1 = calc.calculate_cost_and_time(edge, departure_time=t1, current_volume=1200.0)
    arr1 = t1 + res1["travel_time_s"]

    # At t2 congestion suddenly drops to 0, which could cause overtaking if not clamped
    t2 = 30.0
    res2 = calc.calculate_cost_and_time(edge, departure_time=t2, current_volume=0.0)
    arr2 = t2 + res2["travel_time_s"]

    assert arr2 >= arr1, f"FIFO property violated: Arr(t1)={arr1:.2f}s > Arr(t2)={arr2:.2f}s"

