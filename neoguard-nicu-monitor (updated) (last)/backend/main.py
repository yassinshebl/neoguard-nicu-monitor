import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
import logging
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
    demo,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan handler.

    On Raspberry Pi (DEPLOYMENT_ROLE=raspberry_pi + ENABLE_CONTROL_LOOP=true):
      - Initializes real hardware drivers (GPIO, SVS audio via AudioSVSController)
      - Starts the background control loop

    On Server (DEPLOYMENT_ROLE=server):
      - Skips all hardware initialization
      - Runs API-only mode with safe simulation singletons
    """
    deployment_role = config.DEPLOYMENT_ROLE
    enable_loop = config.ENABLE_CONTROL_LOOP
    loop_task = None

    if enable_loop and deployment_role == "raspberry_pi":
        # ── Raspberry Pi mode: initialize real hardware and start control loop ──
        logger.info(
            "[STARTUP] DEPLOYMENT_ROLE=raspberry_pi, ENABLE_CONTROL_LOOP=true "
            "→ Starting hardware control loop on Raspberry Pi"
        )
        from backend.control.system_state import initialize_hardware
        initialize_hardware()

        from backend.control.system_loop import run_system_control_loop
        loop_task = asyncio.create_task(run_system_control_loop())
    else:
        # ── Server mode: API/dashboard only, no hardware ──
        reason_parts = []
        if deployment_role != "raspberry_pi":
            reason_parts.append(f"deployment_role={deployment_role}")
        if not enable_loop:
            reason_parts.append("ENABLE_CONTROL_LOOP=false")
        reason = ", ".join(reason_parts)
        logger.info(
            f"[STARTUP] Skipping hardware control loop ({reason}). "
            f"Running in API-only mode with simulation singletons."
        )

    yield

    # ── Shutdown ──
    if loop_task is not None:
        loop_task.cancel()
        try:
            await loop_task
        except asyncio.CancelledError:
            pass

    # Only shut down hardware if it was initialized
    from backend.control import system_state as _ss
    if _ss.is_hardware_initialized():
        _ss.driver.shutdown()
        _ss.svs_controller.shutdown()
        _ss.termination_controller.shutdown()
        logger.info("[SHUTDOWN] Hardware drivers shut down safely")
    else:
        logger.info("[SHUTDOWN] No hardware to shut down (server mode)")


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
app.include_router(demo.router)
