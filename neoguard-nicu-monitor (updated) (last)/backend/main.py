import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend import config
from backend.routes import health, vitals, predictions, debug, patients

app = FastAPI(
    title="NeoGuard ML + InfluxDB Backend Service",
    description="FastAPI service for neonatal ICU patient monitoring and apnea/sepsis prediction.",
    version="1.0.0"
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Routers
app.include_router(health.router)
app.include_router(vitals.router)
app.include_router(predictions.router)
app.include_router(debug.router)
app.include_router(patients.router)
