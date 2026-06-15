import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend import config
from backend.routes import (
    health,
    vitals,
    predictions,
    debug,
    patients,
    system_status,
    prevention,
    events,
    simulation,
    apnea_detection,
)
from backend.control.system_loop import run_system_control_loop
from backend.control.system_state import driver, arduino_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Run the active control loop in the background
    loop_task = asyncio.create_task(run_system_control_loop())
    yield
    # Shutdown: Stop the background loop and shut down physical/simulated actuators safely
    loop_task.cancel()
    try:
        await loop_task
    except asyncio.CancelledError:
        pass
    driver.shutdown()
    arduino_client.shutdown()


app = FastAPI(
    title="NeoGuard ML + InfluxDB Backend Service",
    description="FastAPI service for neonatal ICU patient monitoring and apnea/sepsis prediction.",
    version="1.0.0",
    lifespan=lifespan,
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
app.include_router(system_status.router)
app.include_router(prevention.router)
app.include_router(events.router)
app.include_router(simulation.router)
app.include_router(apnea_detection.router)
