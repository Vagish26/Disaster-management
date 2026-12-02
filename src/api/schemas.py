from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional

class RoutePlanRequest(BaseModel):
    origin: str = Field(..., json_schema_extra={"example": "N_MUDICHUR_01"})
    destination: str = Field(..., json_schema_extra={"example": "NODE_SHELTER_GCC_01"})
    algorithm: str = Field("d_star_lite", json_schema_extra={"example": "d_star_lite"})
    departure_time: float = Field(0.0, json_schema_extra={"example": 0.0})
    hazard_overrides: Optional[Dict[str, float]] = Field(default_factory=dict)
    travel_mode: str = Field("driving", json_schema_extra={"example": "driving"})
    avoid_stairs: bool = Field(False)
    wheelchair_accessible: bool = Field(False)
    elderly_friendly: bool = Field(False)
    profile: str = Field("balanced", json_schema_extra={"example": "balanced"})

class FastestVsSafestRequest(BaseModel):
    origin: str = Field(..., json_schema_extra={"example": "N_SAIDAPET_01"})
    destination: str = Field(..., json_schema_extra={"example": "NODE_SHELTER_GCC_02"})
    travel_mode: str = Field("driving")
    avoid_stairs: bool = Field(False)
    wheelchair_accessible: bool = Field(False)
    elderly_friendly: bool = Field(False)

class RouteCompareRequest(BaseModel):
    origin: str = Field(..., json_schema_extra={"example": "N_VELACHERY_01"})
    destination: str = Field(..., json_schema_extra={"example": "NODE_SHELTER_GCC_02"})
    departure_time: float = Field(0.0, json_schema_extra={"example": 0.0})
    hazard_overrides: Optional[Dict[str, float]] = Field(default_factory=dict)

class SimulationRunRequest(BaseModel):
    evacuee_count: int = Field(150, ge=10, le=2000, json_schema_extra={"example": 150})
    step_seconds: int = Field(30, ge=10, le=120, json_schema_extra={"example": 30})
    max_duration_seconds: int = Field(3600, ge=600, le=7200, json_schema_extra={"example": 3600})
    random_seed: int = Field(42, json_schema_extra={"example": 42})
    scenario_id: str = Field("CHENNAI_2015_MEGAFLOOD")
    custom_rainfall_mm: Optional[float] = Field(None, ge=0.0, le=1000.0)

class IngestionTickRequest(BaseModel):
    advance_time_s: float = Field(300.0, json_schema_extra={"example": 300.0})

class NearestShelterRequest(BaseModel):
    origin_node: Optional[str] = Field(None, json_schema_extra={"example": "N_MUDICHUR_01"})
    lat: Optional[float] = Field(None, json_schema_extra={"example": 12.9110})
    lon: Optional[float] = Field(None, json_schema_extra={"example": 80.0880})
    algorithm: str = Field("d_star_lite", json_schema_extra={"example": "d_star_lite"})
    travel_mode: str = Field("driving")
    avoid_stairs: bool = Field(False)
    wheelchair_accessible: bool = Field(False)
    elderly_friendly: bool = Field(False)

class HazardReportRequest(BaseModel):
    edge_id: Optional[str] = Field(None, json_schema_extra={"example": "E_SAIDA_BRIDGE_01_FWD"})
    lat: Optional[float] = Field(None, json_schema_extra={"example": 13.0180})
    lon: Optional[float] = Field(None, json_schema_extra={"example": 80.2220})
    hazard_level: float = Field(1.0, ge=0.0, le=1.0, json_schema_extra={"example": 1.0})
    water_depth_m: Optional[float] = Field(None, ge=0.0, le=5.0)
    description: str = Field("Severe water accumulation", json_schema_extra={"example": "Water overtopping causeway"})
    photo_base64: Optional[str] = Field(None)
    verified_by_sensor: bool = Field(False)
