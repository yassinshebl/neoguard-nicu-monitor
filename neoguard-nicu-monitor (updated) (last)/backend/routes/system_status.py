"""
NeoGuard System Status API Routes
=================================
"""

import time
from fastapi import APIRouter
from backend import config
from backend.neoguard_config import cfg
from backend.db import influx_client
from backend.routes.predictions import get_latest_predictions
from backend.control.system_state import (
    prevention_manager,
    thermal_controller,
    humidity_monitor,
    sepsis_advisory,
    sim_state,
    driver,
)
from backend.routes.apnea_detection import get_latest_detection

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

    # Get status snapshots (READ-ONLY — no actuator side effects)
    prev_status = prevention_manager.get_status()
    thermal_status = thermal_controller.get_status()
    humidity_status = humidity_monitor.get_status()

    # Compute display-only temperature status (no actuator control)
    if temp is None:
        temp_display = {"temperature_c": None, "temperature_status": "No Data", "alarm_active": False}
    elif temp >= cfg.CRITICAL_HIGH_TEMP_C:
        temp_display = {"temperature_c": temp, "temperature_status": "Critical High", "alarm_active": True}
    elif temp >= cfg.HIGH_TEMP_WARNING_C:
        temp_display = {"temperature_c": temp, "temperature_status": "Warning High", "alarm_active": True}
    elif temp < cfg.LOW_TEMP_WARNING_C:
        temp_display = {"temperature_c": temp, "temperature_status": "Warning Low", "alarm_active": True}
    else:
        temp_display = {"temperature_c": temp, "temperature_status": "Normal", "alarm_active": False}
    thermal_status.update(temp_display)

    # Compute display-only humidity status (no actuator control)
    if humidity is None:
        hum_display = {"humidity_pct": None, "humidity_status": "No Data", "alarm_active": False}
    elif humidity < cfg.HUMIDITY_LOW_THRESHOLD:
        hum_display = {"humidity_pct": humidity, "humidity_status": "Warning Low", "alarm_active": True}
    elif humidity > cfg.HUMIDITY_HIGH_THRESHOLD:
        hum_display = {"humidity_pct": humidity, "humidity_status": "Warning High", "alarm_active": True}
    else:
        hum_display = {"humidity_pct": humidity, "humidity_status": "Normal", "alarm_active": False}
    humidity_status.update(hum_display)

    sepsis_status = sepsis_advisory.get_advisory(sepsis_pct, sepsis_contributors)
    hw_status = influx_client.query_latest_system_status()

    return {
        "prevention": prev_status,
        "detection": get_latest_detection(),
        "thermal": thermal_status,
        "humidity": humidity_status,
        "sepsis": sepsis_status,
        "actuators": driver.get_state().to_dict(),
        "hardware_status": hw_status,
        "simulation_overrides": {
            "simulated_apnea": sim_state.simulated_apnea,
            "simulated_sepsis_pct": sim_state.simulated_sepsis_pct,
            "simulated_temp": sim_state.simulated_temp,
            "simulated_humidity": sim_state.simulated_humidity,
        },
    }
