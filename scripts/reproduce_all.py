import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import time
from scripts.generate_chennai_network import build_chennai_network
from scripts.run_all_experiments import run_30_seed_experiments
from src.simulator.discrete_time_engine import DiscreteTimeSimulator
from src.simulator.sumo_exporter import SUMOExporter
from src.ml.flood_susceptibility_model import FloodSusceptibilityModel
from src.config import RESULTS_DIR

def reproduce_all():
    start_time = time.perf_counter()
    print("=====================================================================")
    print(" DISASTER EVACUATION PLATFORM: END-TO-END REPRODUCIBILITY PIPELINE ")
    print("=====================================================================")

    # Step 1: Build Topological Network & Slopes from DEM
    print("\n[Step 1/5] Building topological city network with Copernicus DEM slopes & public shelters...")
    build_chennai_network()

    # Step 2: Run 30-Seed Routing & Simulation Experiments
    print("\n[Step 2/5] Running 30-seed stochastic routing benchmarks & discrete simulation...")
    run_30_seed_experiments(num_seeds=30)

    # Step 3: Spatial ML Flood Susceptibility Training & Honest Evaluation
    print("\n[Step 3/5] Training spatial ML flood susceptibility model with geographic split...")
    ml_model = FloodSusceptibilityModel(random_state=42)
    ml_out = ml_model.train_and_evaluate()
    print(f"ML Metrics -> Precision: {ml_out['metrics']['precision']}, Recall: {ml_out['metrics']['recall']}, F1: {ml_out['metrics']['f1_score']}, ROC-AUC: {ml_out['metrics']['roc_auc']}")
    print(f"ML Honesty -> {ml_out['honesty_disclaimer']['statement']}")

    # Step 4: SUMO Scenario Cross-Validation Export
    print("\n[Step 4/5] Exporting discrete scenario to SUMO (XML) format for cross-validation...")
    import json
    from src.config import PROCESSED_DATA_DIR
    with open(PROCESSED_DATA_DIR / "chennai_city_network.json", "r", encoding="utf-8") as f:
        net = json.load(f)
    sim = DiscreteTimeSimulator(network=net, random_seed=42)
    agents = sim.generate_evacuation_demand(count=50)
    exporter = SUMOExporter(network=net, output_dir=RESULTS_DIR / "sumo")
    exporter.export_network()
    exporter.export_routes(agents)
    exporter.export_sumo_config()
    print("SUMO network, routes, and configuration exported to results/sumo/")

    # Step 5: Verification & Latency Report
    elapsed = time.perf_counter() - start_time
    print("\n[Step 5/5] Pipeline completed successfully!")
    print(f"Total reproduction elapsed wall-clock time: {elapsed:.2f} seconds.")
    print("All research outputs, CSV/LaTeX/Markdown tables, and publication figures are fresh and synchronized.")
    print("=====================================================================")

if __name__ == "__main__":
    reproduce_all()

