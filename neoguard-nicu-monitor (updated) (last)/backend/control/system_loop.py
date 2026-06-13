"""
NeoGuard Background Control Loop
================================

Executes the central decision loop at a regular interval (3 seconds) to
process incoming telemetry, compute alert statuses, toggle hardware drivers,
and log event changes to InfluxDB.
"""

import asyncio
import time
import logging
from datetime import datetime, timezone
from backend import config
from backend.db import influx_client
from backend.routes.predictions import get_latest_predictions
from backend.db.event_logger import log_system_event
from backend.control.system_state import (
    prevention_manager,
    breathing_monitor,
    thermal_controller,
    humidity_monitor,
    sepsis_advisory,
    sim_state,
)

logger = logging.getLogger(__name__)


async def run_system_control_loop(interval_sec: float = 3.0):
    """
    Background control task. Runs indefinitely to feed sensor readings into the
    control algorithms and actuators.
    """
    logger.info(f"[SYSTEM-LOOP] Starting active control loop (interval={interval_sec}s)")
    patient_id = config.PATIENT_ID

    # Keep track of previous warning states to avoid event logger flooding
    prev_temp_status = None
    prev_humidity_status = None

    while True:
        try:
            now = time.time()

            # 1. Gather Temperature and Humidity (Simulated or InfluxDB)
            if sim_state.simulated_temp is not None:
                temp = sim_state.simulated_temp
            else:
                inc_vals = influx_client.query_latest_incubator_values(patient_id)
                temp = inc_vals.get("air_temp")

            if sim_state.simulated_humidity is not None:
                humidity = sim_state.simulated_humidity
            else:
                inc_vals = influx_client.query_latest_incubator_values(patient_id)
                humidity = inc_vals.get("humidity")

            # 2. Gather Vitals
            vitals = influx_client.query_latest_sensor_values(patient_id)
            hr = vitals.get("heart_rate")
            spo2 = vitals.get("spo2")

            # 3. Handle Breathing Pause (Simulated or InfluxDB fallback)
            if sim_state.simulated_apnea:
                sim_state.simulated_apnea_pause += interval_sec
                pause = sim_state.simulated_apnea_pause
                # Drop simulated vitals during active apnea to simulate brady/desat (ABH)
                if hr is not None:
                    hr = max(55.0, hr - 1.5 * pause)
                if spo2 is not None:
                    spo2 = max(75.0, spo2 - 0.4 * pause)
            else:
                sim_state.simulated_apnea_pause = 0.0
                rr = vitals.get("respiration_rate")
                if rr is not None and rr < 15:
                    pause = 15.0  # Moderate warning pause fallback
                else:
                    pause = 0.0

            # 4. Feed Respiration and Vitals into Breathing Monitor
            vibrator_is_on = prevention_manager.vibration_active
            breath_status = breathing_monitor.process_sample(
                timestamp=now,
                time_since_last_breath_sec=pause,
                heart_rate=hr,
                spo2=spo2,
                vibrator_is_on=vibrator_is_on,
            )

            # 5. Handle Confirmed Apnea or ML Predictions in Prevention Manager
            if breath_status["confirmed_apnea"]:
                # Immediately cancel active prevention session and stop
                if prevention_manager.state != "EMERGENCY_STOPPED":
                    prevention_manager.on_confirmed_apnea()
            else:
                # If not in apnea/emergency, check predictions to trigger prevention
                if sim_state.simulated_apnea and pause < 10.0:
                    # In simulation, trigger high risk immediately
                    if prevention_manager.state == "IDLE":
                        prevention_manager.on_apnea_prediction(
                            risk_level="high", probability=0.85
                        )
                else:
                    # Normal prediction path
                    preds = get_latest_predictions(patient_id)
                    apnea_pred = preds.get("apnea")
                    if apnea_pred and apnea_pred.get("success"):
                        prevention_manager.on_apnea_prediction(
                            risk_level=apnea_pred["status"],
                            probability=apnea_pred["probability"],
                        )

            # Tick prevention state machine
            prevention_manager.tick()

            # 6. Run Hysteresis Thermal Control
            thermal_status = thermal_controller.process_temperature(now, temp)
            temp_status = thermal_status["temperature_status"]

            # Log temperature status changes on transition
            if temp_status != prev_temp_status:
                severity = (
                    "Critical"
                    if "Critical" in temp_status
                    else ("Warning" if "Warning" in temp_status else "Normal")
                )
                log_system_event(
                    patient_id=patient_id,
                    event_type=f"TEMP_{temp_status.upper().replace(' ', '_')}",
                    severity=severity,
                    message=f"Incubator temperature status changed to {temp_status} ({temp:.1f} °C).",
                    details={"temperature_c": temp},
                )
                prev_temp_status = temp_status

            # 7. Run Humidity Monitor
            humidity_status = humidity_monitor.process_humidity(humidity)
            hum_status = humidity_status["humidity_status"]

            # Log humidity status changes on transition
            if hum_status != prev_humidity_status:
                severity = "Warning" if "Warning" in hum_status else "Normal"
                log_system_event(
                    patient_id=patient_id,
                    event_type=f"HUMIDITY_{hum_status.upper().replace(' ', '_')}",
                    severity=severity,
                    message=f"Incubator humidity status changed to {hum_status} ({humidity:.1f}%).",
                    details={"humidity_pct": humidity},
                )
                prev_humidity_status = hum_status

        except Exception as e:
            logger.error(f"[SYSTEM-LOOP] Loop iteration error: {e}", exc_info=True)

        await asyncio.sleep(interval_sec)
