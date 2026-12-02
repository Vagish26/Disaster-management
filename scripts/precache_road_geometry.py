import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import PROCESSED_DATA_DIR
from src.utils.road_geometry import RoadGeometryService

def precache_edges():
    net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    with open(net_path, "r", encoding="utf-8") as f:
        network = json.load(f)

    geom = RoadGeometryService(timeout_s=3.5)
    nodes = network["nodes"]
    count = 0
    live_count = 0

    for e in network["edges"]:
        u = nodes.get(e["source"])
        v = nodes.get(e["target"])
        if not u or not v:
            continue
        coords, steps, src = geom.fetch_osrm_segment(u["lat"], u["lon"], v["lat"], v["lon"], profile="driving")
        count += 1
        if "OSRM" in src:
            live_count += 1

    print(f"Processed {count} edges ({live_count} OSRM road-snapped). Cache saved at {geom.cache_path}")

if __name__ == "__main__":
    precache_edges()
