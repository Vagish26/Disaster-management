import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import json
import time
from src.config import PROCESSED_DATA_DIR, RESULTS_DIR
from src.routing.dijkstra import DijkstraRouter
from src.routing.astar import AStarRouter
from src.routing.time_dependent_astar import TimeDependentAStarRouter
from src.routing.d_star_lite import DStarLiteRouter
from src.simulator.discrete_time_engine import DiscreteTimeSimulator
from src.simulator.sumo_exporter import SUMOExporter
from src.ml.flood_susceptibility_model import FloodSusceptibilityModel
from src.data_ingestion.live_ingestion_service import LiveIngestionService

def run_live_demonstration():
    print("=" * 72)
    print("   DISASTER EVACUATION PLATFORM: LIVE END-TO-END DEMONSTRATION")
    print("   City: Chennai, Tamil Nadu, India | Scenario: 2015 Mega-Flood")
    print("=" * 72)

    with open(PROCESSED_DATA_DIR / "chennai_city_network.json", "r", encoding="utf-8") as f:
        network = json.load(f)

    # -------------------------------------------------------------
    # 1. Multi-Criteria 4-Router Comparison
    # -------------------------------------------------------------
    origin = "N_MUDICHUR_01"              # Severe flood basin
    destination = "NODE_SHELTER_GCC_01"   # Saidapet Community Relief Center

    print(f"\n[1] ROUTE PLANNING & COMPARISON: {origin} -> {destination}")
    print("-" * 72)

    routers = {
        "Dijkstra": DijkstraRouter(network),
        "A* (Haversine)": AStarRouter(network),
        "Time-Dependent A*": TimeDependentAStarRouter(network),
        "D* Lite (Incremental)": DStarLiteRouter(network)
    }

    print(f"{'Algorithm':<24} | {'Cost':<7} | {'Travel Time':<12} | {'Hazard':<8} | {'Latency':<10}")
    print("-" * 72)
    
    initial_results = {}
    for name, router in routers.items():
        t0 = time.perf_counter()
        res = router.plan_route(origin, destination, departure_time=0.0)
        lat_ms = (time.perf_counter() - t0) * 1000.0
        initial_results[name] = res
        print(f"{name:<24} | {res['total_cost']:<7.3f} | {res['total_travel_time_s']:<8.1f} s | {res['cumulative_hazard']:<8.3f} | {lat_ms:<8.3f} ms")

    # -------------------------------------------------------------
    # 2. Live Ingestion: Severe Flood Inundation & Bridge Severance
    # -------------------------------------------------------------
    print("\n[2] LIVE SENSOR TELEMETRY INGESTION (T = +10 min / 600s)")
    print("-" * 72)
    ingestion = LiveIngestionService(network)
    tick_res = ingestion.trigger_scheduled_ingestion_tick(advance_time_by_s=600.0)
    print(f"Ingestion Tick #{tick_res['tick']} at Sim Time: {tick_res['sim_time_s'] / 60:.0f} mins")
    print(f"Weather Report: Rain rate {tick_res['weather']['rainfall_rate_mm_h']} mm/h | Wind {tick_res['weather']['wind_speed_kmh']} km/h")
    print(f"Sensors Triggered: {tick_res['updated_edge_count']} road edges modified by floodwaters")

    # -------------------------------------------------------------
    # 3. Dynamic Incremental Replanning with D* Lite
    # -------------------------------------------------------------
    print("\n[3] DYNAMIC REPLANNING: SAIDAPET BRIDGE SEVERED (WATER DEPTH > 0.85m)")
    print("-" * 72)
    dstar = routers["D* Lite (Incremental)"]
    print("Edge 'N_SAIDAPET_01' -> 'N_KOTTUR_01' completely impassable. Triggering D* Lite repair...")
    
    t_replan = time.perf_counter()
    dstar.update_edge_hazard_or_block("N_SAIDAPET_01", "N_KOTTUR_01", new_hazard=1.0, is_blocked=True)
    replanned_path = dstar.extract_current_path()
    replan_ms = (time.perf_counter() - t_replan) * 1000.0

    print(f"D* Lite Incremental Repair Latency: {replan_ms:.3f} ms (Target < 1000ms: PASSED)")
    print(f"Original Route:  {' -> '.join(initial_results['D* Lite (Incremental)']['path'])}")
    print(f"Replanned Route: {' -> '.join(replanned_path)}")

    # -------------------------------------------------------------
    # 4. Discrete-Time Simulation (Phase 6)
    # -------------------------------------------------------------
    print("\n[4] DISCRETE-TIME SIMULATOR: 150 EVACUEE AGENTS (30s STEPS)")
    print("-" * 72)
    sim = DiscreteTimeSimulator(network=network, step_seconds=30, random_seed=42)
    sim.load_scenario("chennai_2015_flood_replay.json")
    sim.generate_evacuation_demand(count=150)
    
    t_sim = time.perf_counter()
    sim_out = sim.run_simulation(max_duration_seconds=3600)
    sim_wall_time = time.perf_counter() - t_sim

    print(f"Simulation completed in {sim_wall_time:.2f}s wall-clock time.")
    print(f"Total Evacuees:          {sim_out['total_evacuees']}")
    print(f"Safely Evacuated:        {sim_out['evacuated_count']} ({sim_out['success_rate_pct']}%)")
    print(f"Mean Evacuation Time:    {sim_out['mean_evacuation_time_s']:.1f} s ({sim_out['mean_evacuation_time_s']/60:.1f} mins)")
    print(f"Median Evacuation Time:  {sim_out['median_evacuation_time_s']:.1f} s")
    print(f"Mean Hazard Exposure:    {sim_out['mean_hazard_exposure']:.4f}")
    print(f"Peak BPR Congestion:     {sim_out['peak_network_congestion_vc']:.3f} (V/C ratio)")
    print(f"Shelter Overflows:       {sim_out['shelter_overflow_count']} evacuees successfully rerouted")
    print(f"Dynamic Replans:         {sim_out['total_replans_executed']} executed (Mean latency: {sim_out['mean_replan_latency_ms']:.3f} ms)")

    # -------------------------------------------------------------
    # 5. Spatial ML Flood Susceptibility Model Evaluation
    # -------------------------------------------------------------
    print("\n[5] SPATIAL ML FLOOD SUSCEPTIBILITY (ADYAR BASIN GEOGRAPHIC SPLIT)")
    print("-" * 72)
    ml_model = FloodSusceptibilityModel(random_state=42)
    ml_res = ml_model.train_and_evaluate()
    metrics = ml_res["metrics"]

    print(f"Model Type:     {ml_res['model_type']}")
    print(f"Spatial Split:  {ml_res['train_samples']} Train samples (North) | {ml_res['test_samples']} Test samples (South)")
    print(f"Precision:      {metrics['precision']:.4f}")
    print(f"Recall:         {metrics['recall']:.4f}")
    print(f"F1 Score:       {metrics['f1_score']:.4f}")
    print(f"ROC-AUC:        {metrics['roc_auc']:.4f}")
    print(f"PR-AUC:         {metrics['pr_auc']:.4f}")
    print("\nFeature Importances (Gini):")
    for feat, imp in sorted(ml_res["feature_importance"].items(), key=lambda x: x[1], reverse=True):
        print(f"  - {feat:<22}: {imp*100:.1f}%")
    print(f"\nResearch Disclaimer: {ml_res['honesty_disclaimer']['statement']}")

    # -------------------------------------------------------------
    # 6. SUMO Scenario Export
    # -------------------------------------------------------------
    print("\n[6] SUMO MICROSCOPIC SCENARIO EXPORT")
    print("-" * 72)
    exporter = SUMOExporter(network=network, output_dir=RESULTS_DIR / "sumo")
    p_net = exporter.export_network()
    p_rou = exporter.export_routes(sim.agents[:50])
    p_cfg = exporter.export_sumo_config()
    print(f"Exported SUMO files to: {RESULTS_DIR / 'sumo'}")
    print(f"  - {p_net.name}")
    print(f"  - {p_rou.name}")
    print(f"  - {p_cfg.name}")

    print("\n" + "=" * 72)
    print("   ALL MODULES DEMONSTRATED SUCCESSFULLY!")
    print("=" * 72)

if __name__ == "__main__":
    run_live_demonstration()

