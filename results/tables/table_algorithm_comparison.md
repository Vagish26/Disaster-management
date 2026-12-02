# Algorithmic Performance Comparison (N=30 Random Seeds)

| Algorithm | Mean Cost (±95% CI) | Mean Travel Time (s) | Mean Cumulative Hazard | Mean Latency (ms) | P95 Latency (ms) | Target (<1000ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **DIJKSTRA** | 0.261 ± 0.054 | 715.2 ± 148.3 | 0.053 ± 0.063 | 0.23 ± 0.04 | 0.42 | **PASSED** |
| **A_STAR** | 0.261 ± 0.054 | 715.2 ± 148.3 | 0.053 ± 0.063 | 0.19 ± 0.03 | 0.33 | **PASSED** |
| **TIME_DEPENDENT_ASTAR** | 0.261 ± 0.054 | 715.2 ± 148.3 | 0.053 ± 0.063 | 0.20 ± 0.03 | 0.37 | **PASSED** |
| **D_STAR_LITE** | 0.728 ± 0.185 | 776.7 ± 189.0 | 0.099 ± 0.087 | 0.25 ± 0.05 | 0.53 | **PASSED** |

## Paired Significance Test (Wilcoxon Signed-Rank, α=0.05)

| Comparison | Metric | Mean Difference | Wilcoxon p-value | Significant (p < 0.05) |
| :--- | :--- | :---: | :---: | :---: |
| D* Lite vs dijkstra | latency_ms | 0.027 | 2.0221e-01 | **NO** |
| D* Lite vs a_star | latency_ms | 0.061 | 7.0474e-03 | **YES** |
| D* Lite vs time_dependent_astar | latency_ms | 0.058 | 1.0598e-02 | **YES** |
