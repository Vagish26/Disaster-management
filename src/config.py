import os
from pathlib import Path
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
SCENARIO_DATA_DIR = DATA_DIR / "scenarios"
RESULTS_DIR = BASE_DIR / "results"
TABLES_DIR = RESULTS_DIR / "tables"
FIGURES_DIR = RESULTS_DIR / "figures"
DOCS_DIR = BASE_DIR / "docs"

# Create directories if they do not exist (safe on read-only serverless filesystems)
for p in [DATA_DIR, RAW_DATA_DIR, PROCESSED_DATA_DIR, SCENARIO_DATA_DIR, RESULTS_DIR, TABLES_DIR, FIGURES_DIR, DOCS_DIR]:
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

class AHPWeights(BaseModel):
    hazard: float = 0.38
    reliability: float = 0.27
    travel_time: float = 0.20
    distance: float = 0.10
    slope: float = 0.05

class Settings(BaseModel):
    app_env: str = os.getenv("APP_ENV", "development")
    app_name: str = "Disaster Management Evacuation Platform"
    target_city: str = "CHENNAI"
    default_step_seconds: int = 30
    bpr_alpha: float = 0.15
    bpr_beta: float = 4.0
    critical_hazard_depth_m: float = 0.60
    admin_api_key: str = os.getenv("ADMIN_API_KEY", "admin-secret-disaster-mgmt-2026")
    viewer_api_key: str = os.getenv("VIEWER_API_KEY", "viewer-guest-access-chennai")
    rate_limit_per_minute: int = int(os.getenv("API_RATE_LIMIT", "120"))
    ahp_weights: AHPWeights = AHPWeights()

settings = Settings()
