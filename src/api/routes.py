import copy
import csv
import json
import tempfile
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from src.config import (
    AHPWeights,
    DOCS_DIR,
    PROCESSED_DATA_DIR,
    RAW_DATA_DIR,
    RESULTS_DIR,
    SCENARIO_DATA_DIR,
    TABLES_DIR,
)
from src.api.auth import get_current_user_role, require_admin
from src.api.schemas import (
    FastestVsSafestRequest,
    HazardReportRequest,
    IngestionTickRequest,
    NearestShelterRequest,
    RouteCompareRequest,
    RoutePlanRequest,
    SimulationRunRequest,
)
from src.data_ingestion.live_ingestion_service import LiveIngestionService
from src.data_ingestion.shelter_loader import ShelterManager
from src.ml.flood_susceptibility_model import FloodSusceptibilityModel
from src.routing.astar import AStarRouter
from src.routing.cost_model import GeneralizedCostCalculator
from src.routing.d_star_lite import DStarLiteRouter
from src.routing.dijkstra import DijkstraRouter
from src.routing.router_benchmark import RouterBenchmark
from src.routing.time_dependent_astar import TimeDependentAStarRouter
from src.simulator.discrete_time_engine import DiscreteTimeSimulator
from src.simulator.sumo_exporter import SUMOExporter
from src.utils.geo import haversine_distance_m
from src.utils.road_geometry import RoadGeometryService

router = APIRouter()


def get_network() -> Dict[str, Any]:
    net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    if not net_path.exists():
        raise HTTPException(status_code=500, detail="Network file not generated. Run build script.")
    with open(net_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_json_safe(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _load_csv_rows(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            parsed: Dict[str, Any] = {}
            for k, v in row.items():
                if v in ("True", "true"):
                    parsed[k] = True
                elif v in ("False", "false"):
                    parsed[k] = False
                else:
                    try:
                        parsed[k] = float(v) if "." in str(v) or "e-" in str(v).lower() else int(v)
                    except (ValueError, TypeError):
                        parsed[k] = v
            rows.append(parsed)
    return rows


# Global service instances
_network = get_network()
_benchmark = RouterBenchmark(_network)
_d_star_router = DStarLiteRouter(_network)
_shelter_mgr = ShelterManager()
_ingestion_service = LiveIngestionService(_network)
_ml_model = FloodSusceptibilityModel()
_road_geom = RoadGeometryService()

# Cached initial state & hazard feed
_last_update_iso = datetime.now(timezone.utc).isoformat()
_cached_ml_eval: Optional[Dict[str, Any]] = None
_hazard_reports: List[Dict[str, Any]] = [
    {
        "id": "SENSOR_SAIDAPET_01",
        "edge_id": "E_SAIDA_BRIDGE_01_FWD",
        "location_name": "Saidapet Bridge (Adyar River)",
        "lat": 13.0175,
        "lon": 80.2320,
        "water_depth_m": 0.45,
        "hazard_level": 0.75,
        "is_blocked": False,
        "verified_by_sensor": True,
        "source": "GCC Ultrasonic Gauge #04",
        "description": "Adyar river water rising near causeway deck",
        "timestamp": _last_update_iso,
        "photo_base64": None,
    },
    {
        "id": "SENSOR_VELACHERY_01",
        "edge_id": "E_VELA_MADIP_01_FWD",
        "location_name": "Velachery Main Rd Depression",
        "lat": 12.9710,
        "lon": 80.2085,
        "water_depth_m": 0.35,
        "hazard_level": 0.58,
        "is_blocked": False,
        "verified_by_sensor": True,
        "source": "TNDMA Telemetry Node #11",
        "description": "Standing stormwater in low-lying marsh corridor",
        "timestamp": _last_update_iso,
        "photo_base64": None,
    },
]


def _get_ml_cached() -> Dict[str, Any]:
    global _cached_ml_eval
    if _cached_ml_eval is None:
        _cached_ml_eval = _ml_model.train_and_evaluate()
    return _cached_ml_eval


def _build_weights_for_request(
    profile: str = "balanced",
    travel_mode: str = "driving",
    avoid_stairs: bool = False,
    wheelchair_accessible: bool = False,
    elderly_friendly: bool = False,
) -> AHPWeights:
    if profile == "fastest":
        w = AHPWeights(hazard=0.05, reliability=0.05, travel_time=0.75, distance=0.15, slope=0.00)
    elif profile == "safest":
        w = AHPWeights(hazard=0.55, reliability=0.28, travel_time=0.07, distance=0.05, slope=0.05)
    else:
        w = AHPWeights()

    # Vulnerable-user & travel mode adaptations
    if travel_mode == "walking":
        w.hazard = min(0.65, w.hazard + 0.12)
        w.travel_time = max(0.05, w.travel_time - 0.08)
        w.slope = min(0.25, w.slope + 0.06)

    if wheelchair_accessible or avoid_stairs:
        w.slope = min(0.30, w.slope + 0.18)
        w.hazard = min(0.60, w.hazard + 0.05)
        w.distance = max(0.03, w.distance - 0.05)

    if elderly_friendly:
        w.hazard = min(0.65, w.hazard + 0.12)
        w.reliability = min(0.35, w.reliability + 0.05)

    # Normalize to sum to 1.0
    total = w.hazard + w.reliability + w.travel_time + w.distance + w.slope
    if total > 0:
        w = AHPWeights(
            hazard=round(w.hazard / total, 4),
            reliability=round(w.reliability / total, 4),
            travel_time=round(w.travel_time / total, 4),
            distance=round(w.distance / total, 4),
            slope=round(w.slope / total, 4),
        )
    return w


def find_nearest_node(lat: float, lon: float) -> str:
    """Finds the closest road junction in the network for given coordinates."""
    best_node = None
    min_dist = float("inf")
    for nid, node in _network["nodes"].items():
        if not node.get("is_shelter"):
            d = haversine_distance_m(lat, lon, node["lat"], node["lon"])
            if d < min_dist:
                min_dist = d
                best_node = nid
    return best_node or "N_SAIDAPET_01"


def build_google_maps_url(nodes_in_path: List[str], travel_mode: str = "driving") -> str:
    """Constructs Google Maps directions URL with origin, destination, and waypoints."""
    if len(nodes_in_path) < 2:
        return ""

    orig_node = _network["nodes"][nodes_in_path[0]]
    dest_node = _network["nodes"][nodes_in_path[-1]]

    origin_str = f"{orig_node['lat']},{orig_node['lon']}"
    dest_str = f"{dest_node['lat']},{dest_node['lon']}"

    intermediate = nodes_in_path[1:-1]
    if len(intermediate) > 5:
        step = len(intermediate) // 5
        intermediate = intermediate[::step][:5]

    waypoints = [f"{_network['nodes'][nid]['lat']},{_network['nodes'][nid]['lon']}" for nid in intermediate]

    base_url = "https://www.google.com/maps/dir/?api=1"
    params = {
        "origin": origin_str,
        "destination": dest_str,
        "travelmode": "walking" if travel_mode == "walking" else "driving",
    }
    if waypoints:
        params["waypoints"] = "|".join(waypoints)

    return f"{base_url}&{urllib.parse.urlencode(params)}"


def build_turn_by_turn_legs(
    nodes_in_path: List[str],
    edge_ids: List[str],
    travel_mode: str = "driving",
    osrm_steps: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Builds user-friendly step-by-step turn directions combining network safety and street names."""
    legs = []
    edge_map = {e["id"]: e for e in _network["edges"]}

    for i in range(len(nodes_in_path) - 1):
        u_node = _network["nodes"][nodes_in_path[i]]
        v_node = _network["nodes"][nodes_in_path[i + 1]]
        u_name = u_node["name"]
        v_name = v_node["name"]
        eid = edge_ids[i] if i < len(edge_ids) else None
        edge_info = edge_map.get(eid, {}) if eid else {}

        dist_km = edge_info.get("length_m", 1000.0) / 1000.0
        if travel_mode == "walking":
            speed_kmh = 4.5
        else:
            speed_kmh = edge_info.get("free_flow_speed_kmh", 50.0)
        hazard = edge_info.get("hazard_level", 0.0)
        eff_speed = max(2.0, speed_kmh * max(0.2, 1.0 - 0.7 * hazard))
        time_min = round((dist_km / eff_speed) * 60.0, 1)
        slope = edge_info.get("slope_pct", 0.0)

        street_hint = ""
        if osrm_steps and i < len(osrm_steps):
            rn = osrm_steps[i].get("road_name", "")
            if rn and rn != "Connecting Road":
                street_hint = f" via {rn}"

        legs.append({
            "step_number": i + 1,
            "instruction": f"Head from {u_name} toward {v_name}{street_hint}",
            "road_type": edge_info.get("road_type", "arterial"),
            "distance_km": round(dist_km, 2),
            "est_time_minutes": time_min,
            "slope_percent": slope,
            "hazard_level": hazard,
            "water_depth_cm": round(hazard * 60.0),
            "safety_status": (
                "Blocked / Impassable"
                if hazard >= 0.90 or edge_info.get("is_blocked")
                else ("Caution (Standing Water)" if hazard > 0.25 else "Clear / Passable")
            ),
        })
    return legs


def _compute_route_explanation(
    origin: str,
    destination: str,
    safe_res: Dict[str, Any],
    travel_mode: str = "driving",
) -> str:
    """Generates a plain-English citizen explanation comparing the safe route against a pure fastest path."""
    if not safe_res.get("success"):
        return "All routes to this shelter are currently blocked by severe floodwater. Please try another shelter or call 1913."

    # Compute pure time-fastest baseline
    fast_weights = AHPWeights(hazard=0.0, reliability=0.0, travel_time=0.90, distance=0.10, slope=0.0)
    fast_router = AStarRouter(_network, GeneralizedCostCalculator(fast_weights))
    fast_res = fast_router.plan_route(origin, destination)

    # Identify flooded/blocked edges avoided
    used_edges = set(safe_res.get("edges", []))
    avoided_flooded = []
    for e in _network["edges"]:
        haz = e.get("hazard_level", 0.0)
        if (haz >= 0.30 or e.get("is_blocked")) and e["id"] not in used_edges:
            u_name = _network["nodes"][e["source"]]["name"]
            depth_cm = round(max(haz * 60.0, 45.0 if e.get("is_blocked") else 0.0))
            avoided_flooded.append((u_name, depth_cm, haz))

    safe_time_s = safe_res.get("total_travel_time_s", 0.0)
    if travel_mode == "walking":
        safe_time_s = safe_time_s * 7.5

    if fast_res.get("success"):
        fast_time_s = fast_res.get("total_travel_time_s", safe_time_s)
        if travel_mode == "walking":
            fast_time_s = fast_time_s * 7.5
        delta_min = max(0, round((safe_time_s - fast_time_s) / 60.0))
        fast_haz = max(0.01, fast_res.get("cumulative_hazard", 0.0))
        safe_haz = safe_res.get("cumulative_hazard", 0.0)
        safer_pct = round(max(0.0, min(99.0, ((fast_haz - safe_haz) / fast_haz) * 100.0)))

        if avoided_flooded and safer_pct >= 15:
            top_loc, depth_cm, _ = avoided_flooded[0]
            time_clause = f"+{delta_min} min" if delta_min > 0 else "same ETA"
            return f"Avoided {top_loc} (flooded, {depth_cm} cm). {time_clause}, but {safer_pct}% safer."

    if avoided_flooded:
        top_loc, depth_cm, _ = avoided_flooded[0]
        return f"Routed along elevated arterial roads, bypassing floodwater near {top_loc} ({depth_cm} cm)."

    return "Clear, flood-free route verified along high-elevation arterial corridors."


def _plan_with_options(
    origin: str,
    destination: str,
    algorithm: str = "d_star_lite",
    departure_time: float = 0.0,
    hazard_overrides: Optional[Dict[str, float]] = None,
    travel_mode: str = "driving",
    avoid_stairs: bool = False,
    wheelchair_accessible: bool = False,
    elderly_friendly: bool = False,
    profile: str = "balanced",
) -> Dict[str, Any]:
    hazard_overrides = hazard_overrides or {}
    weights = _build_weights_for_request(
        profile=profile,
        travel_mode=travel_mode,
        avoid_stairs=avoid_stairs,
        wheelchair_accessible=wheelchair_accessible,
        elderly_friendly=elderly_friendly,
    )
    cost_calc = GeneralizedCostCalculator(weights)

    # Apply walking/wheelchair edge adjustments temporarily on shallow edge copies if needed
    net_view = _network
    if travel_mode == "walking" or wheelchair_accessible or avoid_stairs:
        net_view = {
            "nodes": _network["nodes"],
            "edges": [],
        }
        for e in _network["edges"]:
            ec = dict(e)
            if travel_mode == "walking":
                ec["free_flow_speed_kmh"] = 4.5
                # Deep water (>0.35m / hazard > 0.58) is impassable on foot
                if ec.get("hazard_level", 0.0) >= 0.60:
                    ec["is_blocked"] = True
            if (wheelchair_accessible or avoid_stairs) and abs(ec.get("slope_pct", 0.0)) > 4.5:
                ec["base_reliability"] = max(0.3, ec.get("base_reliability", 0.9) * 0.6)
            net_view["edges"].append(ec)

    algo = algorithm.lower()
    if algo == "dijkstra":
        res = DijkstraRouter(net_view, cost_calc).plan_route(
            origin, destination, departure_time, hazard_overrides=hazard_overrides
        )
    elif algo == "a_star":
        res = AStarRouter(net_view, cost_calc).plan_route(
            origin, destination, departure_time, hazard_overrides=hazard_overrides
        )
    elif algo in ("time_dependent_astar", "td_astar"):
        sched = {eid: {int(departure_time): haz} for eid, haz in hazard_overrides.items()}
        res = TimeDependentAStarRouter(net_view, cost_calc).plan_route(
            origin, destination, departure_time, dynamic_hazard_schedule=sched
        )
    elif algo in ("d_star_lite", "dstar"):
        if profile == "balanced" and travel_mode == "driving" and not (avoid_stairs or wheelchair_accessible or elderly_friendly):
            res = _d_star_router.plan_route(origin, destination, departure_time, hazard_overrides=hazard_overrides)
        else:
            res = DStarLiteRouter(net_view, cost_calc).plan_route(
                origin, destination, departure_time, hazard_overrides=hazard_overrides
            )
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported algorithm '{algo}'")

    if res["success"]:
        snapped = _road_geom.snap_route_to_roads(res["path"], _network["nodes"], travel_mode=travel_mode)
        res["road_geometry"] = snapped["geometry"]
        res["snapping_source"] = snapped["snapping_source"]
        res["google_maps_url"] = build_google_maps_url(res["path"], travel_mode=travel_mode)
        res["directions"] = build_turn_by_turn_legs(
            res["path"], res.get("edges", []), travel_mode=travel_mode, osrm_steps=snapped.get("osrm_steps")
        )
        res["elevation_profile"] = [
            {"node": nid, "name": _network["nodes"][nid]["name"], "elevation_m": _network["nodes"][nid]["elevation_m"]}
            for nid in res["path"]
        ]
        res["route_explanation"] = _compute_route_explanation(origin, destination, res, travel_mode=travel_mode)
        res["total_distance_km"] = round(sum(leg["distance_km"] for leg in res["directions"]), 2)
        res["travel_mode"] = travel_mode
    else:
        res["route_explanation"] = "No passable road path found under current flood depth thresholds."

    return res


@router.get("/health")
@router.get("/healthz")
def health_check():
    return {
        "status": "healthy",
        "city": "CHENNAI",
        "network_nodes": len(_network["nodes"]),
        "network_edges": len(_network["edges"]),
        "last_updated": _last_update_iso,
        "sensors_online": 14,
        "sensors_total": 16,
    }


@router.get("/api/v1/dashboard/bootstrap")
def get_dashboard_bootstrap(role: str = Depends(get_current_user_role)):
    """
    Pre-populates dashboard panels on first load with benchmark summaries,
    30-seed scatter data, simulation metrics, ML evaluation, hospitals, rainfall stations, and sensor status.
    """
    algo_summary = _load_csv_rows(TABLES_DIR / "algorithm_comparison_summary.csv")
    sig_tests = _load_csv_rows(TABLES_DIR / "significance_tests.csv")
    seed_results = _load_csv_rows(TABLES_DIR / "experiment_seed_results.csv")
    sim_seeds = _load_csv_rows(TABLES_DIR / "simulation_30_seeds.csv")
    hospitals = _load_json_safe(RAW_DATA_DIR / "chennai_hospitals.json", [])
    rainfall = _load_json_safe(RAW_DATA_DIR / "imd_historical_rainfall_2015.json", {})
    ml_summary = _get_ml_cached()

    sim_summary = {}
    if sim_seeds:
        n = len(sim_seeds)
        sim_summary = {
            "runs_count": n,
            "success_rate_pct": round(sum(r["success_rate_pct"] for r in sim_seeds) / n, 2),
            "mean_evacuation_time_s": round(sum(r["mean_evacuation_time_s"] for r in sim_seeds) / n, 1),
            "mean_hazard_exposure": round(sum(r["mean_hazard_exposure"] for r in sim_seeds) / n, 4),
            "peak_network_congestion_vc": round(max(r["peak_congestion"] for r in sim_seeds), 3),
            "mean_replan_latency_ms": round(sum(r["mean_replan_latency_ms"] for r in sim_seeds) / n, 3),
        }

    return {
        "status": {
            "demo_mode": True,
            "scenario_label": "2015 Chennai Flood Replay",
            "last_updated": _last_update_iso,
            "sensors_online": 14,
            "sensors_total": 16,
        },
        "benchmark_summary": algo_summary,
        "significance_tests": sig_tests,
        "seed_scatter": seed_results,
        "simulation_summary": sim_summary,
        "ml_evaluation": ml_summary,
        "hospitals": hospitals,
        "rainfall_stations": rainfall.get("stations", []),
        "hazard_reports": _hazard_reports,
    }


@router.get("/api/v1/network")
def get_network_graph(role: str = Depends(get_current_user_role)):
    # Attach cached road geometry per edge when available so map edges follow curves rather than raw wires
    enriched = {
        "city": _network.get("city"),
        "description": _network.get("description"),
        "node_count": _network.get("node_count"),
        "edge_count": _network.get("edge_count"),
        "nodes": _network["nodes"],
        "edges": [],
    }
    for e in _network["edges"]:
        ec = dict(e)
        u = _network["nodes"].get(e["source"])
        v = _network["nodes"].get(e["target"])
        if u and v:
            coords, _, _ = _road_geom.fetch_osrm_segment(
                u["lat"], u["lon"], v["lat"], v["lon"], profile="driving"
            )
            ec["geometry"] = coords
        enriched["edges"].append(ec)
    return enriched


@router.get("/api/v1/shelters")
def list_shelters(
    origin_lat: Optional[float] = Query(None),
    origin_lon: Optional[float] = Query(None),
    role: str = Depends(get_current_user_role),
):
    shelters = _shelter_mgr.get_all_shelters()
    ref_lat = origin_lat if origin_lat is not None else 13.0180
    ref_lon = origin_lon if origin_lon is not None else 80.2220

    enriched = []
    for s in shelters:
        sc = dict(s)
        base_occ = sc.get("baseline_occupancy", int(sc.get("capacity", 1000) * 0.45))
        live_occ = min(sc.get("capacity", 1000), base_occ + sc.get("current_occupancy", 0))
        sc["live_occupancy"] = live_occ
        sc["occupancy_pct"] = round((live_occ / max(1, sc.get("capacity", 1000))) * 100, 1)
        sc["distance_km"] = round(haversine_distance_m(ref_lat, ref_lon, sc["lat"], sc["lon"]) / 1000.0, 2)
        sc["node_id"] = f"NODE_{sc['id']}"
        enriched.append(sc)

    enriched.sort(key=lambda x: x["distance_km"])
    return {"shelters": enriched}


@router.post("/api/v1/routing/plan")
def plan_evacuation_route(req: RoutePlanRequest, role: str = Depends(get_current_user_role)):
    return _plan_with_options(
        origin=req.origin,
        destination=req.destination,
        algorithm=req.algorithm,
        departure_time=req.departure_time,
        hazard_overrides=req.hazard_overrides,
        travel_mode=req.travel_mode,
        avoid_stairs=req.avoid_stairs,
        wheelchair_accessible=req.wheelchair_accessible,
        elderly_friendly=req.elderly_friendly,
        profile=req.profile,
    )


@router.post("/api/v1/routing/fastest-vs-safest")
def compare_fastest_vs_safest(req: FastestVsSafestRequest, role: str = Depends(get_current_user_role)):
    """Compares Fastest Route vs Safest Route side by side for citizen decision making."""
    fastest = _plan_with_options(
        origin=req.origin,
        destination=req.destination,
        algorithm="a_star",
        travel_mode=req.travel_mode,
        avoid_stairs=req.avoid_stairs,
        wheelchair_accessible=req.wheelchair_accessible,
        elderly_friendly=False,
        profile="fastest",
    )
    safest = _plan_with_options(
        origin=req.origin,
        destination=req.destination,
        algorithm="d_star_lite",
        travel_mode=req.travel_mode,
        avoid_stairs=req.avoid_stairs,
        wheelchair_accessible=req.wheelchair_accessible,
        elderly_friendly=req.elderly_friendly,
        profile="safest",
    )

    time_diff_min = 0.0
    safer_pct = 0.0
    if fastest.get("success") and safest.get("success"):
        time_diff_min = round((safest["total_travel_time_s"] - fastest["total_travel_time_s"]) / 60.0, 1)
        fh = max(0.01, fastest["cumulative_hazard"])
        sh = safest["cumulative_hazard"]
        safer_pct = round(max(0.0, ((fh - sh) / fh) * 100.0), 1)

    return {
        "origin": req.origin,
        "destination": req.destination,
        "fastest": fastest,
        "safest": safest,
        "comparison_summary": {
            "time_delta_minutes": time_diff_min,
            "hazard_reduction_pct": safer_pct,
            "recommendation": safest.get("route_explanation", ""),
        },
    }


@router.post("/api/v1/routing/nearest-shelter")
def find_nearest_safe_shelter(req: NearestShelterRequest, role: str = Depends(get_current_user_role)):
    """
    Finds the reachable relief shelter honoring vulnerable-user preferences
    (wheelchair accessibility, medical support, walking vs driving) and lowest flood hazard.
    """
    orig_node = req.origin_node
    if not orig_node:
        if req.lat is not None and req.lon is not None:
            orig_node = find_nearest_node(req.lat, req.lon)
        else:
            raise HTTPException(status_code=400, detail="Provide origin_node or lat/lon coordinates")

    shelters_by_id = {s["id"]: s for s in _shelter_mgr.get_all_shelters()}
    shelter_nodes = [nid for nid, node in _network["nodes"].items() if node.get("is_shelter")]

    best_plan = None
    best_score = float("inf")
    best_shelter = None

    for s_node in shelter_nodes:
        sid = s_node.replace("NODE_", "")
        s_meta = shelters_by_id.get(sid, {})
        plan = _plan_with_options(
            origin=orig_node,
            destination=s_node,
            algorithm=req.algorithm,
            travel_mode=req.travel_mode,
            avoid_stairs=req.avoid_stairs,
            wheelchair_accessible=req.wheelchair_accessible,
            elderly_friendly=req.elderly_friendly,
            profile="safest" if req.elderly_friendly else "balanced",
        )
        if plan["success"]:
            score = plan["total_cost"]
            if req.wheelchair_accessible and not s_meta.get("wheelchair_accessible", True):
                score += 0.50
            if req.elderly_friendly and not s_meta.get("medical_support", False):
                score += 0.25
            if score < best_score:
                best_score = score
                best_plan = plan
                best_shelter = dict(_network["nodes"][s_node])
                best_shelter.update(s_meta)

    if not best_plan:
        raise HTTPException(status_code=404, detail="No reachable shelter found under current flood conditions.")

    best_plan["shelter_details"] = best_shelter
    return best_plan


@router.post("/api/v1/hazard/report")
def report_citizen_hazard(req: HazardReportRequest, role: str = Depends(get_current_user_role)):
    """
    Citizen SOS or Field Operator reporting an obstacle or high water level with optional photo.
    Dynamically updates network edge and re-plans affected search graphs.
    """
    global _last_update_iso
    target_edge_id = req.edge_id
    snap_lat = req.lat
    snap_lon = req.lon

    if not target_edge_id and req.lat is not None and req.lon is not None:
        min_d = float("inf")
        for e in _network["edges"]:
            u = _network["nodes"][e["source"]]
            v = _network["nodes"][e["target"]]
            mid_lat = (u["lat"] + v["lat"]) / 2.0
            mid_lon = (u["lon"] + v["lon"]) / 2.0
            d = haversine_distance_m(req.lat, req.lon, mid_lat, mid_lon)
            if d < min_d:
                min_d = d
                target_edge_id = e["id"]

    if not target_edge_id:
        raise HTTPException(status_code=400, detail="Could not resolve road edge for report")

    is_blocked = req.hazard_level >= 0.90
    loc_name = target_edge_id
    for e in _network["edges"]:
        if e["id"] == target_edge_id or e["id"].startswith(target_edge_id.replace("_FWD", "").replace("_REV", "")):
            e["hazard_level"] = req.hazard_level
            e["is_blocked"] = is_blocked
            _d_star_router.update_edge_hazard_or_block(
                e["source"], e["target"], new_hazard=req.hazard_level, is_blocked=is_blocked
            )
            u = _network["nodes"][e["source"]]
            v = _network["nodes"][e["target"]]
            if snap_lat is None:
                snap_lat = (u["lat"] + v["lat"]) / 2.0
                snap_lon = (u["lon"] + v["lon"]) / 2.0
            loc_name = f"{u['name']} - {v['name']}"

    _last_update_iso = datetime.now(timezone.utc).isoformat()
    water_depth_m = req.water_depth_m if req.water_depth_m is not None else round(req.hazard_level * 0.60, 2)
    report_entry = {
        "id": f"REPORT_{len(_hazard_reports) + 1:03d}",
        "edge_id": target_edge_id,
        "location_name": loc_name,
        "lat": snap_lat or 13.018,
        "lon": snap_lon or 80.222,
        "water_depth_m": water_depth_m,
        "hazard_level": req.hazard_level,
        "is_blocked": is_blocked,
        "verified_by_sensor": req.verified_by_sensor,
        "source": "Sensor Telemetry" if req.verified_by_sensor else "Citizen Report (Unverified)",
        "description": req.description,
        "timestamp": _last_update_iso,
        "photo_base64": req.photo_base64,
    }
    _hazard_reports.insert(0, report_entry)

    return {
        "status": "recorded",
        "report": report_entry,
        "edge_id": target_edge_id,
        "hazard_level": req.hazard_level,
        "is_blocked": is_blocked,
        "description": req.description,
        "message": "Hazard registered. Safe routing updated immediately.",
    }


@router.get("/api/v1/search")
def search_landmarks(q: str):
    """Searches Chennai landmarks and returns matching nodes with coordinates."""
    query = q.strip().lower()
    matches = []
    for nid, node in _network["nodes"].items():
        name = node["name"].lower()
        zone = node.get("zone", "").lower()
        if query in name or query in zone or query in nid.lower():
            matches.append({
                "id": nid,
                "name": node["name"],
                "lat": node["lat"],
                "lon": node["lon"],
                "is_shelter": node.get("is_shelter", False),
                "zone": node.get("zone"),
            })
    return {"query": q, "results": matches[:8]}


@router.get("/api/v1/scenarios/{scenario_id}/timeline")
def get_scenario_timeline(
    scenario_id: str,
    rainfall_mm: float = Query(380.0, ge=0.0, le=1000.0),
    role: str = Depends(get_current_user_role),
):
    """
    Returns hourly / 10-minute flood-depth replay snapshots for the map time slider.
    """
    sid = scenario_id.upper()
    if sid == "CYCLONE_SURGE_COASTAL":
        raw = _load_json_safe(SCENARIO_DATA_DIR / "cyclone_surge_coastal.json", {})
        events = raw.get("hazard_evolution", [])
    elif sid == "CUSTOM_RAINFALL":
        scale = min(1.5, max(0.1, rainfall_mm / 350.0))
        events = []
        for idx, t_s in enumerate([0, 600, 1200, 2400, 3600]):
            prog = (idx + 1) / 5.0
            aff_nodes = {}
            aff_edges = {}
            for nid, node in _network["nodes"].items():
                if not node.get("is_shelter") and node.get("elevation_m", 15.0) < 13.0:
                    depth = round(max(0.05, (13.0 - node["elevation_m"]) * 0.11 * scale * prog), 2)
                    haz = min(1.0, round(depth / 0.60, 2))
                    aff_nodes[nid] = {"water_depth_m": depth, "hazard_level": haz, "blocked": haz >= 0.90}
            for e in _network["edges"]:
                u_n = _network["nodes"][e["source"]]
                if u_n["id"] in aff_nodes:
                    h = aff_nodes[u_n["id"]]["hazard_level"]
                    aff_edges[e["id"]] = {"hazard_level": h, "blocked": h >= 0.90}
            events.append({
                "time_seconds": t_s,
                "description": f"Custom Rainfall ({rainfall_mm:.0f} mm/24h) • T+{t_s // 60} min",
                "affected_nodes": aff_nodes,
                "affected_edges": aff_edges,
            })
        raw = {"scenario_id": "CUSTOM_RAINFALL", "name": f"Custom Rainfall ({rainfall_mm:.0f} mm)", "hazard_evolution": events}
    else:
        raw = _load_json_safe(SCENARIO_DATA_DIR / "chennai_2015_flood_replay.json", {})
        events = raw.get("hazard_evolution", [])

    frames = []
    for ev in events:
        heat_points = []
        for nid, nd in ev.get("affected_nodes", {}).items():
            node = _network["nodes"].get(nid)
            if node:
                heat_points.append({
                    "node_id": nid,
                    "name": node["name"],
                    "lat": node["lat"],
                    "lon": node["lon"],
                    "water_depth_m": nd.get("water_depth_m", 0.2),
                    "hazard_level": nd.get("hazard_level", 0.3),
                    "blocked": nd.get("blocked", False),
                })
        frames.append({
            "time_seconds": ev["time_seconds"],
            "time_label": f"T + {ev['time_seconds'] // 60} min",
            "description": ev.get("description", ""),
            "heat_points": heat_points,
            "affected_edges": ev.get("affected_edges", {}),
        })

    return {
        "scenario_id": raw.get("scenario_id", sid),
        "name": raw.get("name", sid),
        "source": "ISRO Bhuvan / IMD 2015 Replay Dataset",
        "frames": frames,
    }


@router.post("/api/v1/routing/compare")
def compare_routers(req: RouteCompareRequest, role: str = Depends(get_current_user_role)):
    return _benchmark.run_comparison(
        origin=req.origin,
        destination=req.destination,
        departure_time=req.departure_time,
        hazard_overrides=req.hazard_overrides,
    )


@router.post("/api/v1/simulation/run")
def run_simulation(req: SimulationRunRequest, role: str = Depends(require_admin)):
    sim = DiscreteTimeSimulator(
        network=_network,
        step_seconds=req.step_seconds,
        random_seed=req.random_seed,
    )
    if req.scenario_id == "CYCLONE_SURGE_COASTAL":
        sim.load_scenario("cyclone_surge_coastal.json")
    else:
        sim.load_scenario("chennai_2015_flood_replay.json")

    if req.scenario_id == "CUSTOM_RAINFALL" and req.custom_rainfall_mm is not None:
        scale = min(1.5, max(0.1, req.custom_rainfall_mm / 350.0))
        for ev in sim.hazard_scenario_events:
            for edata in ev.get("affected_edges", {}).values():
                edata["hazard_level"] = min(1.0, round(edata["hazard_level"] * scale, 2))
                edata["blocked"] = edata["hazard_level"] >= 0.90

    sim.generate_evacuation_demand(count=req.evacuee_count)
    summary = sim.run_simulation(max_duration_seconds=req.max_duration_seconds)

    # Provide sampled evacuee route trajectories for interactive Analyst playback
    trajectories = []
    for agent in sim.agents[:35]:
        path_nodes = []
        if agent.current_route_edges:
            first_e = sim.edge_map.get(agent.current_route_edges[0])
            if first_e:
                path_nodes.append(first_e["source"])
            for eid in agent.current_route_edges:
                edge_obj = sim.edge_map.get(eid)
                if edge_obj:
                    path_nodes.append(edge_obj["target"])
        coords = [
            [_network["nodes"][nid]["lat"], _network["nodes"][nid]["lon"]]
            for nid in path_nodes
            if nid in _network["nodes"]
        ]
        if len(coords) >= 2:
            trajectories.append({
                "id": agent.id,
                "status": agent.status,
                "departure_time_s": round(agent.departure_time, 1),
                "evacuation_time_s": round(agent.evacuation_time_s, 1),
                "coords": coords,
            })

    summary["scenario_id"] = req.scenario_id
    summary["agent_trajectories"] = trajectories
    return summary


def _get_sumo_dir() -> Path:
    preferred = RESULTS_DIR / "sumo"
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        probe = preferred / ".write_test"
        probe.touch()
        probe.unlink()
        return preferred
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "sumo"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


@router.post("/api/v1/simulation/export-sumo")
def export_sumo_scenario(role: str = Depends(require_admin)):
    sim = DiscreteTimeSimulator(network=_network, random_seed=42)
    agents = sim.generate_evacuation_demand(count=50)
    sumo_dir = _get_sumo_dir()
    exporter = SUMOExporter(network=_network, output_dir=sumo_dir)
    net_path = exporter.export_network()
    rou_path = exporter.export_routes(agents)
    cfg_path = exporter.export_sumo_config()

    return {
        "status": "success",
        "output_directory": str(sumo_dir),
        "files_generated": [net_path.name, rou_path.name, cfg_path.name],
        "download_urls": {
            net_path.name: f"/api/v1/export/sumo/{net_path.name}",
            rou_path.name: f"/api/v1/export/sumo/{rou_path.name}",
            cfg_path.name: f"/api/v1/export/sumo/{cfg_path.name}",
        },
    }


@router.get("/api/v1/export/benchmark-csv")
def download_benchmark_csv(dataset: str = Query("summary")):
    filename = "experiment_seed_results.csv" if dataset == "seeds" else "algorithm_comparison_summary.csv"
    file_path = TABLES_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="CSV benchmark file not found")
    return FileResponse(path=str(file_path), filename=filename, media_type="text/csv")


@router.get("/api/v1/export/sumo/{filename}")
def download_sumo_file(filename: str):
    allowed = {"chennai.net.xml", "chennai.rou.xml", "chennai.sumocfg"}
    if filename not in allowed:
        raise HTTPException(status_code=400, detail="Invalid SUMO file name")
    file_path = _get_sumo_dir() / filename
    if not file_path.exists():
        file_path = RESULTS_DIR / "sumo" / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="SUMO file not generated yet")
    return FileResponse(path=str(file_path), filename=filename, media_type="application/xml")


@router.get("/api/v1/docs/methodology")
def get_methodology_and_docs():
    """Returns project documentation, benchmark table, significance tests, and limitations."""
    def read_doc(name: str) -> str:
        p = DOCS_DIR / name
        if p.exists():
            return p.read_text(encoding="utf-8")
        return ""

    return {
        "data_doc": read_doc("DATA.md"),
        "cost_model_doc": read_doc("COST_MODEL.md"),
        "limitations_doc": read_doc("LIMITATIONS.md"),
        "benchmark_summary": _load_csv_rows(TABLES_DIR / "algorithm_comparison_summary.csv"),
        "significance_tests": _load_csv_rows(TABLES_DIR / "significance_tests.csv"),
    }


@router.get("/api/v1/ml/train-evaluate")
def train_and_eval_ml(role: str = Depends(get_current_user_role)):
    results = _get_ml_cached()
    return results


@router.post("/api/v1/ingestion/tick")
def live_ingestion_tick(req: IngestionTickRequest, role: str = Depends(require_admin)):
    global _last_update_iso
    res = _ingestion_service.trigger_scheduled_ingestion_tick(advance_time_by_s=req.advance_time_s)
    _last_update_iso = datetime.now(timezone.utc).isoformat()
    res["last_updated"] = _last_update_iso
    return res
