# Data Registry and Inventory

This document tracks all datasets utilized across the Multi-Criteria Disaster Evacuation Routing, Simulation, and Benchmarking Platform for Chennai Metropolitan Area (`CHENNAI`), detailing origin, license, processing pipeline, and classification (Real, Derived, or Synthetic).

---

## 1. Primary Datasets Overview

| Dataset Identifier | Description | Source / Publisher | License / Terms | Classification |
| :--- | :--- | :--- | :--- | :--- |
| `chennai_elevation_dem` | Digital Elevation Model (DEM) for Chennai coastal plain | Copernicus DEM GLO-30 / NASA SRTM 30m | Open Access / CC BY 4.0 / Public Domain | **Real** |
| `chennai_road_network` | Topological road network with road hierarchy and lane capacities | OpenStreetMap (OSM) via Geofabrik & Overpass | ODbL (Open Database License) | **Real / Derived** |
| `chennai_public_shelters`| Corporation relief centers, cyclone shelters, community halls | Greater Chennai Corporation (GCC) & TNDMA | Open Government Data (OGD) India | **Real** |
| `chennai_rainfall_2015` | Historical precipitation records during Nov-Dec 2015 cyclone | India Meteorological Department (IMD) / Open-Meteo Archive | Public Meteorological Data | **Real** |
| `chennai_2015_flood_replay` | Spatiotemporal flood inundation and river breach replay | Anna University / ISRO Bhuvan Inundation Maps (2015) | Open Research / OGD India | **Real-Derived** |
| `evacuee_population_demand` | Origin-destination evacuation demands, ward-level populations | Census of India 2011 / GCC Ward Projections | OGD India (Demographics) + Synthetic OD Matrix | **Semi-Synthetic** |
| `sensor_telemetry_stream` | Time-series water level gauges and road blockage telemetry | Disaster Management Mock Sensor & Live Weather Ingestion | Generated for Simulation / Replay | **Synthetic / Real-Derived** |
| `ml_flood_inventory_labels`| Road inundation presence labels for susceptibility classifier | Historical flood maps (ISRO Bhuvan) combined with topographic wetness index (TWI) | Derived Research Data | **Derived / Illustrative** |

---

## 2. Detailed Dataset Profiles

### 2.1 Elevation & Slope (`chennai_elevation_dem.json`)
- **Spatial Coverage**: Lat 12.85°N to 13.20°N, Lon 80.05°E to 80.32°E.
- **Resolution**: 30-meter ground sample distance.
- **Vertical Accuracy**: ±2 meters relative accuracy.
- **Derived Metric**: Edge-wise slope computed as:
  $$\text{Slope}(\%) = \left(\frac{Z_{\text{target}} - Z_{\text{source}}}{d_{\text{haversine}}}\right) \times 100$$
- **Downstream Usage**: Road traversability under flood conditions, uphill routing priority, runoff accumulation modeling.

### 2.2 Shelters (`chennai_shelters.json`)
- **Authority**: Greater Chennai Corporation (GCC) Relief Centers and Tamil Nadu State Disaster Management Authority (TNDMA).
- **Attributes per Shelter**:
  - `id`: Unique identifier (e.g., `SHELTER_GCC_01`).
  - `name`: Official facility name (e.g., *Saidapet Community Hall*, *Anna University Indoor Stadium*).
  - `lat`, `lon`: Coordinates.
  - `capacity`: Maximum evacuee intake capacity (range: 250 - 4,000 persons).
  - `current_occupancy`: Real-time occupancy state during simulation.
  - `elevation_m`: Ground elevation ensuring shelter itself is above flood inundation line.
  - `supplies_stock_days`: Medical, potable water, and ration autonomy index.

### 2.3 Historical Precipitation & Scenario Replay (`chennai_2015_flood_replay.json`)
- **Event**: Chennai Mega-Flood (November 30 – December 2, 2015).
- **Observations**: Record precipitation exceeding 490 mm in 24 hours at Chembarambakkam and Tambaram stations; surplus discharge from Chembarambakkam reservoir into the Adyar River exceeding 29,000 cusecs.
- **Dynamic Hazard Layers**:
  - Stepwise inundation depth ($h(x, y, t)$ in meters) at 30-minute intervals over a 12-hour simulation horizon.
  - Hazard zones classified into:
    - *Low* ($< 0.15\text{ m}$): traversable by all vehicles.
    - *Moderate* ($0.15 - 0.45\text{ m}$): speed degraded by 60%, light vehicles vulnerable.
    - *Critical/Severe* ($> 0.45\text{ m}$): impassable; road impassable/blocked ($R(e, t) = 0$).

### 2.4 Road Network & Edge Impedance
- **Source**: OpenStreetMap road vector extracts for Chennai Metropolitan Area.
- **Edge Attributes**:
  - `length_m`: Geodesic distance (meters).
  - `road_type`: `motorway`, `trunk`, `primary`, `secondary`, `tertiary`, `residential`.
  - `free_flow_speed_kmh`: Default unimpeded velocity (25 - 80 km/h).
  - `hourly_capacity`: Practical vehicle capacity $C_e$ based on lane count and hierarchy.
  - `slope_deg`: Gradient derived from DEM.
  - `hazard_level`: Time-dependent flood exposure index $\in [0, 1]$.
  - `reliability`: Structural and hydraulic operability probability $\in [0, 1]$.

---

## 3. Data Lineage and Reproducibility

1. Raw elevation and public shelter registries are cached in `data/raw/`.
2. Processed topological road networks with embedded slope, capacity, and historical baseline reliability are stored in `data/processed/`.
3. Discrete scenario files containing chronological water level and road blockage state machines are maintained in `data/scenarios/`.
4. The end-to-end execution pipeline ensures that raw immutable inputs are preserved and reproducible via `scripts/reproduce_all.py`.
