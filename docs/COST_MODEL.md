# Cost Model & FIFO Time-Dependent Routing Specification

This document details the multi-criteria generalized cost function, normalization schemes, reliability formulation, the First-In-First-Out (FIFO) property for time-varying networks, and Analytic Hierarchy Process (AHP) weight derivations used across our evacuation routing engine.

---

## 1. Multi-Criteria Generalized Edge Cost Function

For an edge $e = (u, v)$ traversed at departure time $t$, the generalized traversal cost $C(e, t)$ is modeled as a weighted linear combination of five criteria:

$$C(e, t) = w_t \cdot \widetilde{T}(e, t) + w_d \cdot \widetilde{D}(e) + w_h \cdot \widetilde{H}(e, t) + w_r \cdot \widetilde{R}_{\text{pen}}(e, t) + w_s \cdot \widetilde{S}(e)$$

where:
- $\sum_{i \in \{t, d, h, r, s\}} w_i = 1$ and $w_i \ge 0$.
- $\widetilde{T}(e, t)$: Normalized dynamic travel time (accounting for BPR congestion).
- $\widetilde{D}(e)$: Normalized edge length (distance).
- $\widetilde{H}(e, t)$: Normalized flood hazard risk exposure.
- $\widetilde{R}_{\text{pen}}(e, t)$: Reliability penalty (disincentivizing fragile or prone links).
- $\widetilde{S}(e)$: Slope / topographic impedance penalty.

---

## 2. Normalization Formulas

To ensure scale invariance across heterogeneous physical units (seconds, meters, dimensionless risk), each attribute is normalized into $[0, 1]$ using min-max scaling with theoretical bounding caps:

### 2.1 Distance Normalization $\widetilde{D}(e)$
Given edge physical length $L(e)$ in meters:
$$\widetilde{D}(e) = \frac{L(e) - L_{\min}}{L_{\max} - L_{\min}}$$
Where $L_{\min} = 10\text{ m}$ and $L_{\max} = 10{,}000\text{ m}$ (clamped to $[0, 1]$).

### 2.2 Dynamic Travel Time Normalization $\widetilde{T}(e, t)$
Dynamic travel time $T(e, t)$ considers free-flow time $T_0(e) = \frac{L(e)}{v_{\text{free}}(e)}$ modulated by the Bureau of Public Roads (BPR) congestion function:
$$T(e, t) = T_0(e) \cdot \left[1 + \alpha \cdot \left(\frac{V(e, t)}{C(e)}\right)^\beta\right]$$
where standard highway parameters are $\alpha = 0.15$, $\beta = 4.0$, $V(e, t)$ is instantaneous vehicle volume, and $C(e)$ is design capacity.
The normalized travel time is:
$$\widetilde{T}(e, t) = \frac{T(e, t) - T_{\min}}{T_{\max} - T_{\min}}$$
with practical upper bound $T_{\max} = 3{,}600\text{ s}$ per edge.

### 2.3 Hazard Level Normalization $\widetilde{H}(e, t)$
Hazard is a function of water depth $h_{\text{water}}(e, t)$ (in meters) and velocity $v_{\text{water}}(e, t)$ (in m/s), based on Australian Disaster Resilience / DEFRA flood hazard categories:
$$H_{\text{raw}}(e, t) = h_{\text{water}}(e, t) \cdot (v_{\text{water}}(e, t) + 0.5) + \text{DebrisFactor}$$
Normalized flood hazard $\widetilde{H}(e, t) \in [0, 1]$:
$$\widetilde{H}(e, t) = \min\left(1.0, \frac{h_{\text{water}}(e, t)}{h_{\text{critical}}}\right)$$
where $h_{\text{critical}} = 0.60\text{ m}$ represents the threshold above which standard emergency vehicles lose traction and float.

### 2.4 Reliability Penalty Normalization $\widetilde{R}_{\text{pen}}(e, t)$
Link reliability $R(e, t) \in (0, 1]$ reflects the probability that edge $e$ remains open, passable, and unblocked at time $t$. It incorporates road structural type, drainage quality, and proximity to active water bodies:
$$R(e, t) = R_{\text{base}}(e) \cdot \exp\left(-\lambda_{\text{flood}} \cdot \widetilde{H}(e, t)\right) \cdot (1 - \text{Blocked}(e, t))$$
The cost penalty is defined as the negative log-likelihood or reciprocal penalty:
$$\widetilde{R}_{\text{pen}}(e, t) = 1.0 - R(e, t)$$
When an edge is fully severed ($R(e, t) = 0$), $\widetilde{R}_{\text{pen}}(e, t) \to 1.0$ and effective cost is set to $\infty$ (impassable edge pruned from search).

### 2.5 Slope Normalization $\widetilde{S}(e)$
Steep positive slopes impede human movement and heavy rescue vehicles, whereas concave negative dips collect stagnant runoff:
$$\widetilde{S}(e) = \min\left(1.0, \frac{|\text{Slope}_{\%}(e)|}{\text{Slope}_{\max}}\right)$$
with $\text{Slope}_{\max} = 15\%$.

---

## 3. The FIFO (First-In-First-Out) Property in Time-Dependent Routing

### 3.1 Mathematical Definition
Let $\tau(e, t)$ be the traversal time of edge $e = (u, v)$ when entering at departure time $t$. The arrival time function is:
$$\text{Arr}(e, t) = t + \tau(e, t)$$

The network satisfies the **FIFO property** (also known as the non-overtaking condition) if and only if for all edges $e$ and any departure times $t_1, t_2$:
$$t_1 \le t_2 \implies \text{Arr}(e, t_1) \le \text{Arr}(e, t_2) \iff t_1 + \tau(e, t_1) \le t_2 + \tau(e, t_2)$$

In continuous terms, $\frac{d}{dt}\text{Arr}(e, t) = 1 + \frac{d\tau}{dt} \ge 0$, or $\frac{d\tau}{dt} \ge -1$.

### 3.2 Algorithmic Significance
- When the FIFO property holds, standard label-setting algorithms (Dijkstra and A*) are guaranteed to find the exact optimal shortest path in polynomial time $O(|E| + |V| \log |V|)$ without cycling or retrograde anomalies.
- If FIFO is violated, a vehicle departing later could arrive earlier (overtaking), making the sub-path optimality principle (Bellman's principle) fail. In non-FIFO networks, time-dependent shortest path is NP-hard.

### 3.3 Enforcement in Cost Lookup
In real-world dynamic disaster conditions, water levels may subside or congestion may dissipate rapidly, which could theoretically cause $\frac{d\tau}{dt} < -1$ if raw interpolation is applied naively.
To guarantee mathematical correctness and valid router proofs, our cost query engine enforces FIFO via monotonicity envelope clamping:
$$\tau_{\text{FIFO}}(e, t_2) = \max\left(\tau(e, t_2), \, t_1 + \tau(e, t_1) - t_2\right) \quad \forall t_2 > t_1$$
This guarantees that departure at $t_2$ can never arrive earlier than departure at $t_1$.

---

## 4. Weight Selection via Analytic Hierarchy Process (AHP)

### 4.1 AHP Pairwise Comparison Matrix
To avoid ad-hoc heuristic tuning, default weights are derived using Saaty's Analytic Hierarchy Process (AHP). In disaster evacuation, safety (hazard and reliability) dominates travel time and distance:

| Criterion | Hazard ($H$) | Reliability ($R$) | Time ($T$) | Distance ($D$) | Slope ($S$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Hazard ($H$)** | 1 | 1.5 | 3 | 5 | 7 |
| **Reliability ($R$)** | 0.67 | 1 | 2 | 4 | 5 |
| **Time ($T$)** | 0.33 | 0.5 | 1 | 3 | 4 |
| **Distance ($D$)** | 0.20 | 0.25 | 0.33 | 1 | 2 |
| **Slope ($S$)** | 0.14 | 0.20 | 0.25 | 0.5 | 1 |

### 4.2 Derived Normalized Priority Weights
Computing the principal eigenvector ($\lambda_{\max} \approx 5.08$, Consistency Ratio $CR = 0.018 < 0.10$):
- **Hazard Weight ($w_h$)**: `0.38` (Safety-critical flood avoidance)
- **Reliability Weight ($w_r$)**: `0.27` (Link survival probability)
- **Time Weight ($w_t$)**: `0.20` (Evacuation clearance speed)
- **Distance Weight ($w_d$)**: `0.10` (Fuel/energy conservation)
- **Slope Weight ($w_s$)**: `0.05` (Incline/drainage resistance)

### 4.3 Sensitivity Sweeps
The framework provides an automated sensitivity sweep over the parameter simplex:
- Evacuation-time priority profile: $[w_t=0.55, w_h=0.20, w_r=0.15, w_d=0.05, w_s=0.05]$
- Ultra-safe risk-averse profile: $[w_t=0.10, w_h=0.55, w_r=0.25, w_d=0.05, w_s=0.05]$
- Balanced baseline profile: $[0.20, 0.38, 0.27, 0.10, 0.05]$
- Distance-minimizing baseline: $[w_t=0.15, w_h=0.15, w_r=0.10, w_d=0.55, w_s=0.05]$
