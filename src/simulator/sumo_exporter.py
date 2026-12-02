import xml.etree.ElementTree as ET
from xml.dom import minidom
from pathlib import Path
from typing import Dict, Any, List

class SUMOExporter:
    """
    Exports Chennai road network and evacuation simulation trips into SUMO (Simulation of Urban MObility) XML format.
    """
    def __init__(self, network: Dict[str, Any], output_dir: Path):
        self.network = network
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _prettify(self, elem: ET.Element) -> str:
        rough_string = ET.tostring(elem, "utf-8")
        reparsed = minidom.parseString(rough_string)
        return reparsed.toprettyxml(indent="  ")

    def export_network(self) -> Path:
        """
        Generates SUMO network XML file.
        """
        net = ET.Element("net", version="1.16")
        
        # Location element
        ET.SubElement(net, "location", {
            "netOffset": "0.0,0.0",
            "convBoundary": "80.0,12.8,80.4,13.2",
            "origBoundary": "80.0,12.8,80.4,13.2",
            "projParameter": "+proj=utm +zone=44 +ellps=WGS84 +datum=WGS84 +units=m +no_defs"
        })

        # Junctions / Nodes
        for nid, node in self.network["nodes"].items():
            # Projected coords approximate for SUMO
            x = str((node["lon"] - 80.0) * 111320.0)
            y = str((node["lat"] - 12.8) * 110540.0)
            ET.SubElement(net, "junction", {
                "id": nid,
                "type": "priority",
                "x": x,
                "y": y,
                "incLanes": "",
                "intLanes": ""
            })

        # Edges
        for edge in self.network["edges"]:
            speed_ms = str(round((edge["free_flow_speed_kmh"] * 1000.0) / 3600.0, 2))
            edge_el = ET.SubElement(net, "edge", {
                "id": edge["id"],
                "from": edge["source"],
                "to": edge["target"],
                "priority": "2" if edge["road_type"] in ("trunk", "motorway") else "1"
            })
            ET.SubElement(edge_el, "lane", {
                "id": f"{edge['id']}_0",
                "index": "0",
                "speed": speed_ms,
                "length": str(edge["length_m"])
            })

        net_path = self.output_dir / "chennai.net.xml"
        with open(net_path, "w", encoding="utf-8") as f:
            f.write(self._prettify(net))

        return net_path

    def export_routes(self, evacuees: List[Any]) -> Path:
        """
        Generates SUMO vehicle trips and routes.
        """
        routes_el = ET.Element("routes")
        
        # Vehicle Type
        ET.SubElement(routes_el, "vType", {
            "id": "evacuee_car",
            "accel": "2.0",
            "decel": "4.5",
            "sigma": "0.5",
            "length": "4.5",
            "maxSpeed": "16.6"
        })

        for agent in evacuees:
            if hasattr(agent, "current_route_edges") and agent.current_route_edges:
                route_id = f"r_{agent.id}"
                edges_str = " ".join(agent.current_route_edges)
                
                r_el = ET.SubElement(routes_el, "route", {
                    "id": route_id,
                    "edges": edges_str
                })
                
                ET.SubElement(routes_el, "vehicle", {
                    "id": agent.id,
                    "type": "evacuee_car",
                    "route": route_id,
                    "depart": str(round(getattr(agent, "departure_time", 0.0), 1))
                })

        rou_path = self.output_dir / "chennai.rou.xml"
        with open(rou_path, "w", encoding="utf-8") as f:
            f.write(self._prettify(routes_el))

        return rou_path

    def export_sumo_config(self) -> Path:
        """
        Creates the .sumocfg file linking network and routes.
        """
        cfg = ET.Element("configuration")
        input_el = ET.SubElement(cfg, "input")
        ET.SubElement(input_el, "net-file", value="chennai.net.xml")
        ET.SubElement(input_el, "route-files", value="chennai.rou.xml")

        time_el = ET.SubElement(cfg, "time")
        ET.SubElement(time_el, "begin", value="0")
        ET.SubElement(time_el, "end", value="3600")
        ET.SubElement(time_el, "step-length", value="1.0")

        cfg_path = self.output_dir / "chennai.sumocfg"
        with open(cfg_path, "w", encoding="utf-8") as f:
            f.write(self._prettify(cfg))

        return cfg_path
