"""
NeoGuard System Status API Routes
=================================
"""

import time
from fastapi import APIRouter
from backend import config
from backend.db import influx_client
from backend.routes.predictions import get_latest_predictions
from backend.control.system_state import (
    prevention_manager,
    thermal_controller,
    humidity_monitor,
    sepsis_advisory,
    sim_state,
)

router = APIRouter()


@router.get("/api/system/status")
def get_system_status():
    """
    Returns the real-time active status of all control systems, alarms,
    and simulation override settings.
    """
    patient_id = config.PATIENT_ID
    now = time.time()

    # Get latest telemetry
    if sim_state.simulated_temp is not None:
        temp = sim_state.simulated_temp
    else:
        temp = influx_client.query_latest_incubator_values(patient_id).get("air_temp")

    if sim_state.simulated_humidity is not None:
        humidity = sim_state.simulated_humidity
    else:
        humidity = influx_client.query_latest_incubator_values(patient_id).get("humidity")

    # Sepsis metrics
    if sim_state.simulated_sepsis_pct is not None:
        sepsis_pct = sim_state.simulated_sepsis_pct
        sepsis_contributors = ["Developer simulated alert trigger"]
    else:
        preds = get_latest_predictions(patient_id)
        sepsis_pred = preds.get("sepsis")
        if sepsis_pred and sepsis_pred.get("success"):
            sepsis_pct = sepsis_pred["physiological_deterioration_percentage"]
            sepsis_contributors = sepsis_pred["main_contributors"]
        else:
            sepsis_pct = None
            sepsis_contributors = []

    # Get status snapshots
    prev_status = prevention_manager.get_status()
    # We tick/process read-only values to get their warning states
    thermal_status = thermal_controller.process_temperature(now, temp)
    humidity_status = humidity_monitor.process_humidity(humidity)
    sepsis_status = sepsis_advisory.get_advisory(sepsis_pct, sepsis_contributors)

    return {
        "prevention": prev_status,
        "thermal": thermal_status,
        "humidity": humidity_status,
        "sepsis": sepsis_status,
        "simulation_overrides": {
            "simulated_apnea": sim_state.simulated_apnea,
            "simulated_sepsis_pct": sim_state.simulated_sepsis_pct,
            "simulated_temp": sim_state.simulated_temp,
            "simulated_humidity": sim_state.simulated_humidity,
        },
    }
