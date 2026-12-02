import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import json
from src.config import PROCESSED_DATA_DIR
from src.data_ingestion.dem_loader import DEMElevationManager
from src.data_ingestion.shelter_loader import ShelterManager
from src.utils.geo import haversine_distance_m

def build_chennai_network():
    dem = DEMElevationManager()
    shelter_mgr = ShelterManager()

    raw_nodes = [
        {"id": "N_MUDICHUR_01", "name": "Mudichur Lowland Junction", "lat": 12.9110, "lon": 80.0880, "zone": "Tambaram"},
        {"id": "N_TAMBARAM_01", "name": "Tambaram GST Hub", "lat": 12.9240, "lon": 80.1260, "zone": "Tambaram"},
        {"id": "N_PORUR_01", "name": "Porur Roundabout", "lat": 13.0360, "lon": 80.1550, "zone": "Valasaravakkam"},
        {"id": "N_POONAMALLEE_01", "name": "Poonamallee Bypass", "lat": 13.0470, "lon": 80.0980, "zone": "Poonamallee"},
        {"id": "N_RAMAPURAM_01", "name": "Ramapuram River Crossing", "lat": 13.0310, "lon": 80.1820, "zone": "Valasaravakkam"},
        {"id": "N_ALANDUR_01", "name": "Alandur Asarkhana", "lat": 12.9975, "lon": 80.1985, "zone": "Alandur"},
        {"id": "N_GUINDY_01", "name": "Kathipara Guindy Cloverleaf", "lat": 13.0070, "lon": 80.2030, "zone": "Guindy"},
        {"id": "N_SAIDAPET_01", "name": "Saidapet Bridge (Adyar River)", "lat": 13.0180, "lon": 80.2220, "zone": "Saidapet"},
        {"id": "N_KOTTUR_01", "name": "Kotturpuram River Road", "lat": 13.0170, "lon": 80.2420, "zone": "Mylapore"},
        {"id": "N_ADYAR_01", "name": "Adyar Signal Junction", "lat": 13.0065, "lon": 80.2570, "zone": "Adyar"},
        {"id": "N_VELACHERY_01", "name": "Velachery Bypass Main Road", "lat": 12.9780, "lon": 80.2190, "zone": "Velachery"},
        {"id": "N_MADIPAKKAM_01", "name": "Madipakkam Koot Road", "lat": 12.9640, "lon": 80.1980, "zone": "Madipakkam"},
        {"id": "N_TNAGAR_01", "name": "T. Nagar Panagal Park", "lat": 13.0405, "lon": 80.2320, "zone": "T. Nagar"},
        {"id": "N_NUNGAMBAKKAM_01", "name": "Nungambakkam High Road", "lat": 13.0610, "lon": 80.2430, "zone": "Nungambakkam"},
        {"id": "N_CENTRAL_01", "name": "Chennai Central Arterial", "lat": 13.0827, "lon": 80.2707, "zone": "Central"},
        {"id": "N_MARINA_01", "name": "Marina Beach Kamarajar Salai", "lat": 13.0520, "lon": 80.2830, "zone": "Mylapore"},
        {"id": "N_KOYAMBEDU_01", "name": "Koyambedu CMBT", "lat": 13.0680, "lon": 80.2050, "zone": "Koyambedu"},
        {"id": "N_ANNANAGAR_01", "name": "Anna Nagar Roundtana", "lat": 13.0850, "lon": 80.2120, "zone": "Anna Nagar"},
        {"id": "N_PALLIKARANAI_01", "name": "Pallikaranai Radial Road", "lat": 12.9350, "lon": 80.2150, "zone": "Sholinganallur"},
        {"id": "N_OMR_01", "name": "OMR Sholinganallur Junction", "lat": 12.9010, "lon": 80.2280, "zone": "OMR"}
    ]

    shelters_list = shelter_mgr.get_all_shelters()
    shelter_nodes = []
    for s in shelters_list:
        elev = s.get("elevation_m") or dem.get_elevation_m(s["lat"], s["lon"])
        s_node = {
            "id": f"NODE_{s['id']}",
            "name": s["name"],
            "lat": s["lat"],
            "lon": s["lon"],
            "zone": s["zone"],
            "elevation_m": round(elev, 2),
            "is_shelter": True,
            "shelter_id": s["id"],
            "capacity": s["capacity"]
        }
        shelter_nodes.append(s_node)

    processed_nodes = {}
    for n in raw_nodes:
        elev = dem.get_elevation_m(n["lat"], n["lon"])
        n["elevation_m"] = round(elev, 2)
        n["is_shelter"] = False
        n["shelter_id"] = None
        processed_nodes[n["id"]] = n

    for sn in shelter_nodes:
        processed_nodes[sn["id"]] = sn

    raw_edges = [
        ("E_MUD_TAMB_01", "N_MUDICHUR_01", "N_TAMBARAM_01", "primary", 50, 1800),
        ("E_TAMB_PALLI_01", "N_TAMBARAM_01", "N_PALLIKARANAI_01", "secondary", 45, 1400),
        ("E_PALLI_OMR_01", "N_PALLIKARANAI_01", "N_OMR_01", "trunk", 60, 2400),
        ("E_TAMB_ALANDUR_01", "N_TAMBARAM_01", "N_ALANDUR_01", "trunk", 65, 3000),
        ("E_MADIP_VELA_01", "N_MADIPAKKAM_01", "N_VELACHERY_01", "secondary", 40, 1200),
        ("E_VELA_MADIP_01", "N_VELACHERY_01", "N_MADIPAKKAM_01", "secondary", 40, 1200),
        ("E_VELA_GUINDY_01", "N_VELACHERY_01", "N_GUINDY_01", "primary", 50, 2000),
        ("E_VELA_ADYAR_01", "N_VELACHERY_01", "N_ADYAR_01", "primary", 45, 1800),
        ("E_MADIP_ALANDUR_01", "N_MADIPAKKAM_01", "N_ALANDUR_01", "secondary", 45, 1200),
        ("E_POON_PORUR_01", "N_POONAMALLEE_01", "N_PORUR_01", "trunk", 60, 2600),
        ("E_PORUR_RAMA_01", "N_PORUR_01", "N_RAMAPURAM_01", "primary", 50, 1800),
        ("E_RAMA_GUINDY_01", "N_RAMAPURAM_01", "N_GUINDY_01", "primary", 50, 2000),
        ("E_PORUR_KOYAM_01", "N_PORUR_01", "N_KOYAMBEDU_01", "primary", 50, 2000),
        ("E_ALANDUR_GUINDY_01", "N_ALANDUR_01", "N_GUINDY_01", "trunk", 60, 2800),
        ("E_GUINDY_SAIDA_01", "N_GUINDY_01", "N_SAIDAPET_01", "trunk", 55, 3200),
        ("E_SAIDA_BRIDGE_01", "N_SAIDAPET_01", "N_KOTTUR_01", "primary", 40, 1600),
        ("E_KOTTUR_RIVER_01", "N_KOTTUR_01", "N_ADYAR_01", "primary", 40, 1600),
        ("E_SAIDA_TNAGAR_01", "N_SAIDAPET_01", "N_TNAGAR_01", "primary", 45, 2200),
        ("E_ADYAR_MARINA_01", "N_ADYAR_01", "N_MARINA_01", "primary", 50, 2000),
        ("E_TNAGAR_NUNGAM_01", "N_TNAGAR_01", "N_NUNGAMBAKKAM_01", "primary", 45, 2200),
        ("E_NUNGAM_CENTRAL_01", "N_NUNGAMBAKKAM_01", "N_CENTRAL_01", "primary", 45, 2400),
        ("E_CENTRAL_MARINA_01", "N_CENTRAL_01", "N_MARINA_01", "primary", 50, 2200),
        ("E_KOYAM_ANNANAGAR_01", "N_KOYAMBEDU_01", "N_ANNANAGAR_01", "primary", 50, 2200),
        ("E_ANNANAGAR_CENTRAL_01", "N_ANNANAGAR_01", "N_CENTRAL_01", "trunk", 55, 2600),
        ("E_KOYAM_TNAGAR_01", "N_KOYAMBEDU_01", "N_TNAGAR_01", "primary", 45, 2000)
    ]

    shelter_connectors = [
        ("SHELTER_GCC_01", "N_SAIDAPET_01", "secondary", 35, 1000),
        ("SHELTER_GCC_02", "N_GUINDY_01", "primary", 40, 1500),
        ("SHELTER_GCC_03", "N_VELACHERY_01", "secondary", 35, 1000),
        ("SHELTER_GCC_04", "N_GUINDY_01", "primary", 40, 1500),
        ("SHELTER_GCC_05", "N_KOTTUR_01", "secondary", 35, 900),
        ("SHELTER_GCC_06", "N_TAMBARAM_01", "primary", 40, 1400),
        ("SHELTER_GCC_07", "N_PORUR_01", "secondary", 35, 1100),
        ("SHELTER_GCC_08", "N_ALANDUR_01", "secondary", 35, 1000),
        ("SHELTER_GCC_09", "N_TNAGAR_01", "secondary", 35, 1200),
        ("SHELTER_GCC_10", "N_MARINA_01", "secondary", 35, 1000)
    ]

    for sid, nid, rtype, spd, cap in shelter_connectors:
        sn_id = f"NODE_{sid}"
        edge_id = f"E_{sid}_{nid}"
        raw_edges.append((edge_id, sn_id, nid, rtype, spd, cap))

    processed_edges = []
    for item in raw_edges:
        eid, u, v, rtype, free_spd, cap = item
        u_node = processed_nodes[u]
        v_node = processed_nodes[v]
        dist_m = haversine_distance_m(u_node["lat"], u_node["lon"], v_node["lat"], v_node["lon"])
        slope_info_fwd = dem.compute_edge_slope(u_node["lat"], u_node["lon"], v_node["lat"], v_node["lon"], dist_m)
        slope_info_rev = dem.compute_edge_slope(v_node["lat"], v_node["lon"], u_node["lat"], u_node["lon"], dist_m)

        base_rel = 0.95 if rtype == "trunk" else (0.90 if rtype == "primary" else 0.85)

        processed_edges.append({
            "id": f"{eid}_FWD",
            "source": u,
            "target": v,
            "length_m": round(dist_m, 1),
            "free_flow_speed_kmh": free_spd,
            "capacity": cap,
            "road_type": rtype,
            "slope_deg": slope_info_fwd["slope_deg"],
            "slope_pct": slope_info_fwd["slope_pct"],
            "base_reliability": base_rel,
            "hazard_level": 0.0,
            "is_blocked": False
        })
        processed_edges.append({
            "id": f"{eid}_REV",
            "source": v,
            "target": u,
            "length_m": round(dist_m, 1),
            "free_flow_speed_kmh": free_spd,
            "capacity": cap,
            "road_type": rtype,
            "slope_deg": slope_info_rev["slope_deg"],
            "slope_pct": slope_info_rev["slope_pct"],
            "base_reliability": base_rel,
            "hazard_level": 0.0,
            "is_blocked": False
        })

    network_data = {
        "city": "CHENNAI",
        "description": "Chennai Metropolitan Area Topological Road & Shelter Network",
        "node_count": len(processed_nodes),
        "edge_count": len(processed_edges),
        "nodes": processed_nodes,
        "edges": processed_edges
    }

    output_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(network_data, f, indent=2)

    print(f"Generated Chennai network with {len(processed_nodes)} nodes and {len(processed_edges)} directed edges at {output_path}")

if __name__ == "__main__":
    build_chennai_network()
