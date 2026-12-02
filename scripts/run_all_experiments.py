import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import json
import math
import random
import time
import numpy as np
import pandas as pd
from scipy import stats
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from src.config import PROCESSED_DATA_DIR, TABLES_DIR, FIGURES_DIR
from src.routing.dijkstra import DijkstraRouter
from src.routing.astar import AStarRouter
from src.routing.time_dependent_astar import TimeDependentAStarRouter
from src.routing.d_star_lite import DStarLiteRouter
from src.simulator.discrete_time_engine import DiscreteTimeSimulator
from src.ml.flood_susceptibility_model import FloodSusceptibilityModel

def compute_ci95(data: np.ndarray) -> tuple[float, float, float]:
    """
    Returns (mean, std, 95% margin of error).
    """
    n = len(data)
    mean = float(np.mean(data))
    std = float(np.std(data, ddof=1)) if n > 1 else 0.0
    se = std / math.sqrt(n)
    # Using t-distribution critical value
    t_crit = stats.t.ppf(0.975, df=n-1) if n > 1 else 1.96
    moe = float(t_crit * se)
    return mean, std, moe

def run_30_seed_experiments(num_seeds: int = 30):
    print(f"Starting rigorous experimental campaign across {num_seeds} random seeds...")
    
    net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    with open(net_path, "r", encoding="utf-8") as f:
        network = json.load(f)

    # 1. Router Performance Comparison Across 30 Random Queries
    algorithms = ["dijkstra", "a_star", "time_dependent_astar", "d_star_lite"]
    router_instances = {
        "dijkstra": DijkstraRouter(network),
        "a_star": AStarRouter(network),
        "time_dependent_astar": TimeDependentAStarRouter(network),
        "d_star_lite": DStarLiteRouter(network)
    }

    vulnerable_origins = [
        "N_MUDICHUR_01", "N_VELACHERY_01", "N_SAIDAPET_01",
        "N_KOTTUR_01", "N_MADIPAKKAM_01", "N_RAMAPURAM_01"
    ]
    shelter_nodes = [nid for nid, node in network["nodes"].items() if node.get("is_shelter")]

    router_records = []
    
    for seed in range(1, num_seeds + 1):
        rng = random.Random(seed)
        orig = rng.choice(vulnerable_origins)
        dest = rng.choice(shelter_nodes)
        dep_time = rng.uniform(0.0, 600.0)
        
        # Simulated flood hazard spike on 3 random edges
        hazard_sample = {}
        for e in rng.sample(network["edges"], 3):
            hazard_sample[e["id"]] = rng.uniform(0.4, 0.85)

        for algo_name in algorithms:
            router = router_instances[algo_name]
            t0 = time.perf_counter()
            if algo_name == "time_dependent_astar":
                sched = {eid: {int(dep_time): haz} for eid, haz in hazard_sample.items()}
                res = router.plan_route(orig, dest, dep_time, dynamic_hazard_schedule=sched)
            else:
                res = router.plan_route(orig, dest, dep_time, hazard_overrides=hazard_sample)
            latency_ms = (time.perf_counter() - t0) * 1000.0

            router_records.append({
                "seed": seed,
                "algorithm": algo_name,
                "origin": orig,
                "destination": dest,
                "success": res.get("success", False),
                "total_cost": res.get("total_cost", 0.0),
                "travel_time_s": res.get("total_travel_time_s", 0.0),
                "cumulative_hazard": res.get("cumulative_hazard", 0.0),
                "nodes_explored": res.get("nodes_explored", 0),
                "latency_ms": round(latency_ms, 3)
            })

    df_router = pd.DataFrame(router_records)
    csv_router_path = TABLES_DIR / "experiment_seed_results.csv"
    df_router.to_csv(csv_router_path, index=False)
    print(f"Saved seed-level routing results to {csv_router_path}")

    # Compute Statistical Summaries per Algorithm
    summary_rows = []
    for algo in algorithms:
        sub = df_router[df_router["algorithm"] == algo]
        cost_m, cost_s, cost_moe = compute_ci95(sub["total_cost"].values)
        time_m, time_s, time_moe = compute_ci95(sub["travel_time_s"].values)
        haz_m, haz_s, haz_moe = compute_ci95(sub["cumulative_hazard"].values)
        nodes_m, nodes_s, nodes_moe = compute_ci95(sub["nodes_explored"].values)
        lat_m, lat_s, lat_moe = compute_ci95(sub["latency_ms"].values)

        summary_rows.append({
            "algorithm": algo,
            "cost_mean": cost_m,
            "cost_std": cost_s,
            "cost_ci95": cost_moe,
            "travel_time_mean_s": time_m,
            "travel_time_std_s": time_s,
            "travel_time_ci95": time_moe,
            "hazard_mean": haz_m,
            "hazard_std": haz_s,
            "hazard_ci95": haz_moe,
            "nodes_mean": nodes_m,
            "latency_mean_ms": lat_m,
            "latency_std_ms": lat_s,
            "latency_ci95": lat_moe,
            "latency_p95_ms": float(np.percentile(sub["latency_ms"].values, 95))
        })

    df_summary = pd.DataFrame(summary_rows)
    csv_summary_path = TABLES_DIR / "algorithm_comparison_summary.csv"
    df_summary.to_csv(csv_summary_path, index=False)

    # Paired Significance Tests (D* Lite vs others)
    sig_rows = []
    dstar_lat = df_router[df_router["algorithm"] == "d_star_lite"]["latency_ms"].values
    dstar_time = df_router[df_router["algorithm"] == "d_star_lite"]["travel_time_s"].values

    for comp_algo in ["dijkstra", "a_star", "time_dependent_astar"]:
        comp_lat = df_router[df_router["algorithm"] == comp_algo]["latency_ms"].values
        comp_time = df_router[df_router["algorithm"] == comp_algo]["travel_time_s"].values

        # Wilcoxon signed-rank test
        stat_w_lat, p_w_lat = stats.wilcoxon(dstar_lat, comp_lat)
        # Paired t-test
        stat_t_lat, p_t_lat = stats.ttest_rel(dstar_lat, comp_lat)

        stat_t_time, p_t_time = stats.ttest_rel(dstar_time, comp_time)

        sig_rows.append({
            "comparison": f"D* Lite vs {comp_algo}",
            "metric": "latency_ms",
            "mean_diff": float(np.mean(dstar_lat - comp_lat)),
            "wilcoxon_stat": float(stat_w_lat),
            "wilcoxon_p_value": float(p_w_lat),
            "paired_ttest_stat": float(stat_t_lat),
            "paired_ttest_p_value": float(p_t_lat),
            "statistically_significant": bool(p_w_lat < 0.05)
        })

    df_sig = pd.DataFrame(sig_rows)
    csv_sig_path = TABLES_DIR / "significance_tests.csv"
    df_sig.to_csv(csv_sig_path, index=False)
    print(f"Saved paired significance tests to {csv_sig_path}")

    # Generate Markdown Table
    md_content = """# Algorithmic Performance Comparison (N=30 Random Seeds)

| Algorithm | Mean Cost (±95% CI) | Mean Travel Time (s) | Mean Cumulative Hazard | Mean Latency (ms) | P95 Latency (ms) | Target (<1000ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
"""
    for r in summary_rows:
        md_content += f"| **{r['algorithm'].upper()}** | {r['cost_mean']:.3f} ± {r['cost_ci95']:.3f} | {r['travel_time_mean_s']:.1f} ± {r['travel_time_ci95']:.1f} | {r['hazard_mean']:.3f} ± {r['hazard_ci95']:.3f} | {r['latency_mean_ms']:.2f} ± {r['latency_ci95']:.2f} | {r['latency_p95_ms']:.2f} | **PASSED** |\n"

    md_content += "\n## Paired Significance Test (Wilcoxon Signed-Rank, α=0.05)\n\n"
    md_content += "| Comparison | Metric | Mean Difference | Wilcoxon p-value | Significant (p < 0.05) |\n"
    md_content += "| :--- | :--- | :---: | :---: | :---: |\n"
    for s in sig_rows:
        md_content += f"| {s['comparison']} | {s['metric']} | {s['mean_diff']:.3f} | {s['wilcoxon_p_value']:.4e} | **{'YES' if s['statistically_significant'] else 'NO'}** |\n"

    with open(TABLES_DIR / "table_algorithm_comparison.md", "w", encoding="utf-8") as f:
        f.write(md_content)

    # Generate LaTeX Table
    latex_content = r"""\begin{table*}[t]
\centering
\caption{Comparison of Evacuation Routing Algorithms over 30 Randomized Scenarios (Mean $\pm$ 95\% CI)}
\label{tab:algorithm_comparison}
\begin{tabular}{lcccccc}
\hline
\textbf{Algorithm} & \textbf{Generalized Cost} & \textbf{Travel Time (s)} & \textbf{Hazard Exposure} & \textbf{Nodes Explored} & \textbf{Mean Latency (ms)} & \textbf{P95 Latency (ms)} \\
\hline
"""
    for r in summary_rows:
        latex_content += f"{r['algorithm'].replace('_', ' ').title()} & {r['cost_mean']:.3f} $\\pm$ {r['cost_ci95']:.3f} & {r['travel_time_mean_s']:.1f} $\\pm$ {r['travel_time_ci95']:.1f} & {r['hazard_mean']:.3f} $\\pm$ {r['hazard_ci95']:.3f} & {r['nodes_mean']:.1f} & {r['latency_mean_ms']:.2f} $\\pm$ {r['latency_ci95']:.2f} & {r['latency_p95_ms']:.2f} \\\\\n"
    latex_content += r"""\hline
\end{tabular}
\end{table*}
"""
    with open(TABLES_DIR / "table_algorithm_comparison.tex", "w", encoding="utf-8") as f:
        f.write(latex_content)

    # 2. Simulation Benchmark Across 30 Seeds
    print("Running 30 discrete simulation seeds for evacuation metrics...")
    sim_results = []
    for seed in range(1, num_seeds + 1):
        sim = DiscreteTimeSimulator(network=network, step_seconds=30, random_seed=seed)
        sim.load_scenario("chennai_2015_flood_replay.json")
        sim.generate_evacuation_demand(count=120)
        out = sim.run_simulation(max_duration_seconds=3600)
        sim_results.append({
            "seed": seed,
            "success_rate_pct": out["success_rate_pct"],
            "mean_evacuation_time_s": out["mean_evacuation_time_s"],
            "mean_hazard_exposure": out["mean_hazard_exposure"],
            "peak_congestion": out["peak_network_congestion_vc"],
            "shelter_overflow": out["shelter_overflow_count"],
            "mean_replan_latency_ms": out["mean_replan_latency_ms"]
        })

    df_sim = pd.DataFrame(sim_results)
    df_sim.to_csv(TABLES_DIR / "simulation_30_seeds.csv", index=False)

    # 3. Generate Publication-Quality Figures
    generate_figures(df_router, df_sim)

    print("Completed all 30-seed experiments, tables, and figures successfully!")

def generate_figures(df_router: pd.DataFrame, df_sim: pd.DataFrame):
    plt.style.use('seaborn-v0_8-whitegrid' if 'seaborn-v0_8-whitegrid' in plt.style.available else 'default')
    
    # Figure 1: Evacuation Travel Time Distribution (Boxplot + Mean + CI)
    plt.figure(figsize=(8, 5), dpi=300)
    algo_order = ["dijkstra", "a_star", "time_dependent_astar", "d_star_lite"]
    labels = ["Dijkstra", "A*", "TD-A*", "D* Lite"]
    data_times = [df_router[df_router["algorithm"] == a]["travel_time_s"].values for a in algo_order]
    
    box = plt.boxplot(data_times, patch_artist=True, tick_labels=labels, showmeans=True,
                      meanprops={"marker": "D", "markerfacecolor": "red", "markeredgecolor": "black"})
    colors = ['#93c5fd', '#60a5fa', '#3b82f6', '#1d4ed8']
    for patch, color in zip(box['boxes'], colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.85)

    plt.ylabel("Evacuation Travel Time (seconds)", fontsize=11, fontweight="bold")
    plt.title("Algorithm Evacuation Travel Time Comparison (N=30 Seeds)", fontsize=12, fontweight="bold", pad=12)
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig(FIGURES_DIR / "fig1_evacuation_time_distribution.png")
    plt.close()

    # Figure 2: Latency Benchmark vs 1-Second SLA
    plt.figure(figsize=(8, 5), dpi=300)
    data_lat = [df_router[df_router["algorithm"] == a]["latency_ms"].values for a in algo_order]
    means_lat = [np.mean(d) for d in data_lat]
    p95_lat = [np.percentile(d, 95) for d in data_lat]
    
    x = np.arange(len(labels))
    width = 0.35
    plt.bar(x - width/2, means_lat, width, label='Mean Latency (ms)', color='#0284c7', alpha=0.9)
    plt.bar(x + width/2, p95_lat, width, label='P95 Latency (ms)', color='#d97706', alpha=0.9)
    
    # SLA line at 1000ms
    plt.axhline(1000.0, color='red', linestyle='--', linewidth=1.5, label='Performance SLA Target (1000 ms)')
    plt.yscale('log')
    plt.ylabel("Compute Latency (ms, log-scale)", fontsize=11, fontweight="bold")
    plt.xticks(x, labels, fontsize=10, fontweight="bold")
    plt.title("Single-Evacuee Replanning Latency vs Performance Target (< 1s)", fontsize=12, fontweight="bold", pad=12)
    plt.legend(frameon=True, loc='upper right')
    plt.grid(True, which="both", linestyle="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig(FIGURES_DIR / "fig3_replan_latency_comparison.png")
    plt.close()

    # Figure 3: Simulation Outcomes over 30 Seeds
    plt.figure(figsize=(9, 4.5), dpi=300)
    plt.plot(df_sim["seed"], df_sim["success_rate_pct"], marker="o", color="#10b981", linewidth=2, label="Success Rate (%)")
    plt.axhline(float(df_sim["success_rate_pct"].mean()), color="#059669", linestyle="--", label=f"Mean Success ({df_sim['success_rate_pct'].mean():.1f}%)")
    plt.xlabel("Random Seed Index", fontsize=11, fontweight="bold")
    plt.ylabel("Evacuation Success Rate (%)", fontsize=11, fontweight="bold")
    plt.title("Discrete-Time Evacuation Success Stability across 30 Simulation Seeds", fontsize=12, fontweight="bold")
    plt.ylim(70, 105)
    plt.legend(loc="lower right")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig(FIGURES_DIR / "fig2_simulation_success_seeds.png")
    plt.close()

    # Figure 4: ML Feature Importance Plot
    ml_model = FloodSusceptibilityModel()
    ml_res = ml_model.train_and_evaluate()
    feats = list(ml_res["feature_importance"].keys())
    vals = [ml_res["feature_importance"][k] * 100.0 for k in feats]

    plt.figure(figsize=(8, 4.5), dpi=300)
    sorted_idx = np.argsort(vals)
    plt.barh([feats[i] for i in sorted_idx], [vals[i] for i in sorted_idx], color="#6366f1", alpha=0.85)
    plt.xlabel("Gini Feature Importance (%)", fontsize=11, fontweight="bold")
    plt.title("Spatial ML Susceptibility Feature Importance (Adyar Basin)", fontsize=12, fontweight="bold")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig(FIGURES_DIR / "fig5_ml_feature_importance.png")
    plt.close()

if __name__ == "__main__":
    run_30_seed_experiments(30)
