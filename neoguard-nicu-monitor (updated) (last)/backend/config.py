import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os
from dotenv import load_dotenv

# Resolve the project root (neoguard-nicu-monitor) and load the environment file
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# InfluxDB parameters (with fallback mapping to match both INFLUX_* and INFLUXDB_*)
INFLUX_URL = os.getenv("INFLUX_URL") or os.getenv("INFLUXDB_URL") or "http://localhost:8086"
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN") or os.getenv("INFLUXDB_TOKEN") or ""
INFLUX_ORG = os.getenv("INFLUX_ORG") or os.getenv("INFLUXDB_ORG") or "NeoGuard"
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET") or os.getenv("INFLUXDB_BUCKET") or "sensor_data"

# Default target patient
PATIENT_ID = os.getenv("PATIENT_ID", "baby_001")

# Deployment role separation
DEPLOYMENT_ROLE = os.getenv("DEPLOYMENT_ROLE", "server").lower()
ENABLE_CONTROL_LOOP = os.getenv("ENABLE_CONTROL_LOOP", "false").lower() in ("1", "true", "yes", "on")

# Machine Learning model locations
SOFTWARE_DIR = BASE_DIR.parent
APNEA_MODEL_PATH = os.getenv(
    "APNEA_MODEL_PATH",
    str(SOFTWARE_DIR / "Apnea Codes" / "APNEA" / "best_model2_complete_case.pkl")
)
SEPSIS_MODEL_PATH = os.getenv(
    "SEPSIS_MODEL_PATH",
    str(SOFTWARE_DIR / "Apnea Codes" / "SEPSIS" / "best_sepsis_risk_regressor.pkl")
)

# CORS configurations
CORS_ORIGINS_STR = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000,http://localhost:5174")
CORS_ORIGINS = [origin.strip() for origin in CORS_ORIGINS_STR.split(",") if origin.strip()]
