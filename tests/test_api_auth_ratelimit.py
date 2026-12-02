import pytest
from fastapi import HTTPException
from src.api.routes import health_check, list_shelters, plan_evacuation_route, run_simulation
from src.api.auth import get_current_user_role, require_admin
from src.api.rate_limiter import SlidingWindowRateLimiter
from src.api.schemas import RoutePlanRequest, SimulationRunRequest
from src.config import settings

def test_health_endpoints():
    res = health_check()
    assert res["status"] == "healthy"
    assert res["city"] == "CHENNAI"
    assert res["network_nodes"] > 0
    assert res["network_edges"] > 0

def test_api_auth_roles():
    # Admin key yields admin role
    role_admin = get_current_user_role(api_key=settings.admin_api_key)
    assert role_admin == "admin"
    assert require_admin(role=role_admin) == "admin"

    # Viewer key yields viewer role
    role_viewer = get_current_user_role(api_key=settings.viewer_api_key)
    assert role_viewer == "viewer"

    # Viewer cannot access admin operations
    with pytest.raises(HTTPException) as exc_info:
        require_admin(role=role_viewer)
    assert exc_info.value.status_code == 403

    # Invalid key is rejected with 401
    with pytest.raises(HTTPException) as exc_info:
        get_current_user_role(api_key="unauthorized-malicious-key")
    assert exc_info.value.status_code == 401

def test_rate_limiter_enforcement():
    limiter = SlidingWindowRateLimiter(limit_per_minute=5)
    client_id = "test_client_ip"

    # First 5 calls pass
    for _ in range(5):
        limiter.check(client_id)

    # 6th call raises HTTP 429
    with pytest.raises(HTTPException) as exc_info:
        limiter.check(client_id)
    assert exc_info.value.status_code == 429

def test_route_plan_endpoint():
    req = RoutePlanRequest(
        origin="N_MUDICHUR_01",
        destination="NODE_SHELTER_GCC_01",
        algorithm="d_star_lite"
    )
    res = plan_evacuation_route(req, role="viewer")
    assert res["success"] is True
    assert res["origin"] == "N_MUDICHUR_01"
    assert res["destination"] == "NODE_SHELTER_GCC_01"
    assert res["latency_ms"] < 1000.0

def test_simulation_admin_endpoint():
    req = SimulationRunRequest(
        evacuee_count=20,
        step_seconds=30,
        max_duration_seconds=600,
        random_seed=42
    )
    res = run_simulation(req, role="admin")
    assert "total_evacuees" in res
    assert res["total_evacuees"] == 20
    assert res["success_rate_pct"] > 0
