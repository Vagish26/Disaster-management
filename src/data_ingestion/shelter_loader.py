import json
from pathlib import Path
from typing import Dict, List, Any
from src.config import RAW_DATA_DIR

class ShelterManager:
    """
    Manages public emergency shelters for Chennai, including capacity and resource tracking.
    """
    def __init__(self, shelters_path: Path = None):
        self.shelters_path = shelters_path or (RAW_DATA_DIR / "chennai_shelters.json")
        self.shelters: Dict[str, Dict[str, Any]] = {}
        self.load_shelters()

    def load_shelters(self):
        if not self.shelters_path.exists():
            raise FileNotFoundError(f"Shelter catalog not found at {self.shelters_path}")
        with open(self.shelters_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            for item in data:
                item["current_occupancy"] = 0
                item["is_open"] = True
                self.shelters[item["id"]] = item

    def get_shelter(self, shelter_id: str) -> Dict[str, Any]:
        return self.shelters.get(shelter_id)

    def get_all_shelters(self) -> List[Dict[str, Any]]:
        return list(self.shelters.values())

    def record_intake(self, shelter_id: str, count: int = 1) -> bool:
        """
        Records evacuee arrival. Returns True if accepted, False if overflowed.
        """
        shelter = self.shelters.get(shelter_id)
        if not shelter:
            return False
        if shelter["current_occupancy"] + count <= shelter["capacity"]:
            shelter["current_occupancy"] += count
            return True
        else:
            shelter["current_occupancy"] += count  # Over-capacity
            return False

    def reset_occupancies(self):
        for s in self.shelters.values():
            s["current_occupancy"] = 0
