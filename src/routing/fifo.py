"""
FIFO (First-In, First-Out) Property Verification and Monotonicity Enforcement

In time-dependent networks, edge traversal cost tau(e, t) must satisfy:
    t1 <= t2 ==> t1 + tau(e, t1) <= t2 + tau(e, t2)
This guarantees non-overtaking and preserves the Bellman optimality principle.
"""
from typing import Callable, List, Tuple

def verify_fifo_property(traversal_fn: Callable[[float], float], time_points: List[float]) -> Tuple[bool, List[str]]:
    """
    Verifies if a traversal time function tau(t) satisfies the FIFO property across sampled time points.
    Returns (is_fifo, violations_list).
    """
    violations = []
    sorted_times = sorted(time_points)
    for i in range(len(sorted_times) - 1):
        t1 = sorted_times[i]
        t2 = sorted_times[i + 1]
        arr1 = t1 + traversal_fn(t1)
        arr2 = t2 + traversal_fn(t2)
        if arr2 < arr1:
            violations.append(
                f"FIFO violation at t1={t1:.1f}s, t2={t2:.1f}s: Arr(t1)={arr1:.2f}s > Arr(t2)={arr2:.2f}s (overtaking)"
            )
    return (len(violations) == 0), violations

def enforce_fifo_traversal_time(raw_traversal_time: float, departure_time: float, prev_departure_time: float, prev_traversal_time: float) -> float:
    """
    Clamps the traversal time to satisfy FIFO monotonicity:
    Arr(t) = t + tau(t) >= prev_departure_time + prev_traversal_time
    tau(t) >= prev_arr - t
    """
    if prev_departure_time is None or prev_traversal_time is None:
        return max(0.1, raw_traversal_time)
    
    if departure_time < prev_departure_time:
        return max(0.1, raw_traversal_time)

    prev_arrival = prev_departure_time + prev_traversal_time
    min_allowable_traversal = prev_arrival - departure_time
    return max(0.1, raw_traversal_time, min_allowable_traversal)
