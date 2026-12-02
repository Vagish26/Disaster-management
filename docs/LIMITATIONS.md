# Limitations & Methodological Assumptions

This document articulates key methodological limitations, modeling constraints, and operational boundaries of the Disaster Evacuation Routing and Simulation Framework.

---

## 1. Data Fidelity and Semi-Synthetic Elements

### 1.1 Flood Extents and Sensor Telemetry
While the elevation dataset (Copernicus DEM 30m) and historical rainfall (IMD Dec 2015 records) represent high-fidelity real-world observations:
- Dynamic water velocity vectors and block-by-block inundation depth profiles are generated through a simplified 2D hydrodynamic raster approximation rather than full-scale Navier-Stokes hydrodynamic solver (e.g., Telemac-2D or HEC-RAS).
- Mock sensor feeds simulate IoT ultrasonic water level gauges and road barrier detectors. In real operational deployments, sensor transmission dropout, sensor drift under debris impact, and battery drainage must be anticipated.

### 1.2 Evacuation Demand Origins
- Census and ward demographics provide baseline residential distribution, but daytime versus nighttime population fluctuations (commercial hub presence, educational institutions, floating transit passengers) rely on gravity-model synthetic demand generation.

---

## 2. Weight Selection & Multi-Criteria Assumptions

### 2.1 AHP Subjectivity
- The Analytic Hierarchy Process (AHP) weights ($w_h=0.38, w_r=0.27, w_t=0.20, w_d=0.10, w_s=0.05$) reflect expert consensus prioritizing human life preservation over transit convenience.
- Individual vehicle drivers and evacuees exhibit heterogeneous risk appetites: panic driving, hesitation, and refusal to abandon property cannot be fully captured by a static centralized weight vector without microscopic agent behavior calibration.
- The framework mitigates this via multi-profile sensitivity sweeps.

### 2.2 FIFO Monotonicity Enforcement
- While the FIFO property is mathematically necessary to guarantee polynomial optimality in time-dependent routing, extreme flash flooding or sudden bridge collapses could theoretically violate pure continuous FIFO in the real world (e.g., waiting at an uphill junction while water recedes). In our model, vehicle parking/holding is handled through dynamic replanning rather than negative travel times.

---

## 3. Single-City Validation Boundaries

- **Topographic Specificity**: Chennai is a low-lying coastal delta (average elevation 6–10 meters above MSL) bounded by the Bay of Bengal, drained by the Adyar, Cooum, and Kosasthalaiyar rivers. Models calibrated for Chennai's gentle coastal slope may not transfer directly to mountainous terrain (e.g., flash flood landslides in Dehradun or Himachal Pradesh) without recalibrating slope penalties and rainfall-runoff response times.
- **Infrastructure Topology**: The road network reflects Chennai's radial-concentric layout and specific choke-points (bridges across the Adyar and Buckingham Canal). Validation on secondary cities (e.g., Mumbai, Patna, Guwahati) is recommended before deploying the model in distinct urban geomorphologies.

---

## 4. Machine Learning Susceptibility Honesty

- Flood susceptibility classification models trained on historical spatial data and synthetic inundation augmentations serve as **illustrative decision support**.
- They are not certified hydraulic safety certificates. Emergency incident commanders must use ML predictions in conjunction with verified ground-truth reconnaissance from national disaster response teams.
