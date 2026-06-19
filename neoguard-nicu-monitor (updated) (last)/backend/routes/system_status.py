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
# NOTE: We import the module, NOT the singletons directly, so that when
# initialize_hardware() replaces the globals on the Pi, our code always
# accesses the CURRENT (possibly upgraded) objects via the module reference.
from backend.control import system_state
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
    if system_state.sim_state.simulated_temp is not None:
        temp = system_state.sim_state.simulated_temp
    else:
        temp = influx_client.query_latest_incubator_values(patient_id).get("air_temp")

    if system_state.sim_state.simulated_humidity is not None:
        humidity = system_state.sim_state.simulated_humidity
    else:
        humidity = influx_client.query_latest_incubator_values(patient_id).get("humidity")

    # Sepsis metrics
    if system_state.sim_state.simulated_sepsis_pct is not None:
        sepsis_pct = system_state.sim_state.simulated_sepsis_pct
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
    prev_status = system_state.prevention_manager.get_status()
    thermal_status = system_state.thermal_controller.get_status()
    humidity_status = system_state.humidity_monitor.get_status()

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

    sepsis_status = system_state.sepsis_advisory.get_advisory(sepsis_pct, sepsis_contributors)
    hw_status = influx_client.query_latest_system_status()

    profile = cfg.active_profile

    return {
        "prevention": prev_status,
        "detection": get_latest_detection(),
        "thermal": thermal_status,
        "humidity": humidity_status,
        "sepsis": sepsis_status,
        "actuators": system_state.driver.get_state().to_dict(),
        "hardware_status": hw_status,
        "simulation_overrides": {
            "simulated_apnea": system_state.sim_state.simulated_apnea,
            "simulated_sepsis_pct": system_state.sim_state.simulated_sepsis_pct,
            "simulated_temp": system_state.sim_state.simulated_temp,
            "simulated_humidity": system_state.sim_state.simulated_humidity,
        },
        "deployment": {
            "deployment_role": config.DEPLOYMENT_ROLE,
            "control_loop_active": config.ENABLE_CONTROL_LOOP and config.DEPLOYMENT_ROLE == "raspberry_pi",
            "hardware_initialized": system_state.is_hardware_initialized(),
        },
        "threshold_profile": cfg.THRESHOLD_PROFILE,
        "scenario_testing_enabled": cfg.ENABLE_SCENARIO_TESTING,
        "active_thresholds": {
            "clinical_grade": profile.clinical_grade,
            "description": profile.description,
            "heart_rate": {
                "bradycardia": profile.hr_bradycardia,
                "moderate_bradycardia": profile.hr_moderate_bradycardia,
                "severe_bradycardia": profile.hr_severe_bradycardia,
            },
            "spo2": {
                "desaturation": profile.spo2_desaturation,
                "high_desaturation": profile.spo2_high_desaturation,
                "critical_desaturation": profile.spo2_critical_desaturation,
            },
            "apnea_pause_sec": {
                "warning": profile.pause_warning_sec,
                "confirmed": profile.pause_confirmed_sec,
                "critical": profile.pause_critical_sec,
            },
            "thermal_humidity_mode": {
                "target_air_temp_c": cfg.TARGET_AIR_TEMP_C,
                "heater_on_below_c": cfg.HEATER_ON_BELOW_C,
                "heater_off_above_c": cfg.HEATER_OFF_ABOVE_C,
                "high_temp_warning_c": cfg.HIGH_TEMP_WARNING_C,
                "critical_high_temp_c": cfg.CRITICAL_HIGH_TEMP_C,
                "low_temp_warning_c": cfg.LOW_TEMP_WARNING_C,
                "humidity_low_threshold": cfg.HUMIDITY_LOW_THRESHOLD,
                "humidity_high_threshold": cfg.HUMIDITY_HIGH_THRESHOLD,
            },
        },
    }
