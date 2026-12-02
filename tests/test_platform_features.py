import pytest
from src.api.routes import (
    get_dashboard_bootstrap,
    compare_fastest_vs_safest,
    plan_evacuation_route,
    find_nearest_safe_shelter,
    get_scenario_timeline,
    list_shelters,
    get_methodology_and_docs,
    report_citizen_hazard,
)
from src.api.schemas import (
    FastestVsSafestRequest,
    RoutePlanRequest,
    NearestShelterRequest,
    HazardReportRequest,
)


def test_dashboard_bootstrap_prepopulated():
    boot = get_dashboard_bootstrap(role="viewer")
    assert boot["status"]["demo_mode"] is True
    assert boot["status"]["sensors_online"] == 14
    assert len(boot["benchmark_summary"]) == 4
    assert len(boot["significance_tests"]) == 3
    assert len(boot["seed_scatter"]) == 120
    assert boot["simulation_summary"]["success_rate_pct"] > 0
    assert boot["ml_evaluation"]["metrics"]["f1_score"] > 0
    assert len(boot["hospitals"]) >= 5
    assert len(boot["rainfall_stations"]) >= 4


def test_shelters_include_occupancy_and_accessibility():
    res = list_shelters(origin_lat=13.018, origin_lon=80.222, role="viewer")
    shelters = res["shelters"]
    assert len(shelters) >= 10
    first = shelters[0]
    assert "live_occupancy" in first
    assert "occupancy_pct" in first
    assert "distance_km" in first
    assert "phone" in first
    assert "wheelchair_accessible" in first


def test_fastest_vs_safest_comparison_and_explanation():
    req = FastestVsSafestRequest(
        origin="N_MUDICHUR_01",
        destination="NODE_SHELTER_GCC_01",
        travel_mode="driving",
    )
    res = compare_fastest_vs_safest(req, role="viewer")
    assert res["fastest"]["success"] is True
    assert res["safest"]["success"] is True
    assert len(res["safest"]["road_geometry"]) >= 2
    assert len(res["safest"]["route_explanation"]) > 10
    assert "hazard_reduction_pct" in res["comparison_summary"]


def test_vulnerable_user_routing_options():
    req = RoutePlanRequest(
        origin="N_SAIDAPET_01",
        destination="NODE_SHELTER_GCC_02",
        travel_mode="walking",
        avoid_stairs=True,
        wheelchair_accessible=True,
        elderly_friendly=True,
    )
    res = plan_evacuation_route(req, role="viewer")
    assert res["success"] is True
    assert res["travel_mode"] == "walking"
    assert len(res["directions"]) >= 1

    near_req = NearestShelterRequest(
        origin_node="N_SAIDAPET_01",
        wheelchair_accessible=True,
        elderly_friendly=True,
    )
    near_res = find_nearest_safe_shelter(near_req, role="viewer")
    assert near_res["success"] is True
    assert "shelter_details" in near_res


def test_scenario_timelines():
    for sid in ["CHENNAI_2015_MEGAFLOOD", "CYCLONE_SURGE_COASTAL", "CUSTOM_RAINFALL"]:
        tl = get_scenario_timeline(sid, rainfall_mm=420.0, role="viewer")
        assert tl["scenario_id"] == sid
        assert len(tl["frames"]) >= 3


def test_citizen_hazard_report_and_docs():
    rep = report_citizen_hazard(
        HazardReportRequest(
            edge_id="E_SAIDA_BRIDGE_01_FWD",
            water_depth_m=0.5,
            hazard_level=0.83,
            description="Knee deep water test",
            verified_by_sensor=False,
        ),
        role="viewer",
    )
    assert rep["status"] == "recorded"
    assert rep["report"]["verified_by_sensor"] is False

    docs = get_methodology_and_docs()
    assert "Copernicus" in docs["data_doc"]
    assert len(docs["benchmark_summary"]) == 4


def test_vercel_entrypoint_and_ml_cache():
    from pathlib import Path
    from api.index import app
    from src.config import TABLES_DIR
    from src.ml.flood_susceptibility_model import FloodSusceptibilityModel

    assert app is not None
    res = FloodSusceptibilityModel().train_and_evaluate()
    assert res["is_trained"] is True
    assert (TABLES_DIR / "ml_evaluation_summary.json").exists()

