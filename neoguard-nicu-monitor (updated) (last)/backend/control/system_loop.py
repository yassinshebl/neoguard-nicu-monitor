"""
NeoGuard Background Control Loop (v2)
======================================

Executes the central decision loop at a regular interval (3 seconds) to:
1. Read sensor telemetry (InfluxDB or simulation overrides).
2. Feed live readings into the breathing monitor (rule-based detection).
3. Feed detection results into the prevention/rescue state machine.
4. Run hysteresis thermal control (heater + fan).
5. Run humidity control (humidifier relay).
6. Schedule ML prediction jobs on separate intervals:
   - Apnea prediction: every 60s (configurable).
   - Sepsis prediction: every 5m (configurable).
7. Log actuator state changes and detection events to InfluxDB.
"""

import asyncio
import time
import logging
from datetime import datetime, timezone
from backend import config
from backend.neoguard_config import cfg
from backend.db import influx_client
from backend.db.event_logger import log_system_event
from backend.ml.apnea_detection_service import detect_apnea_live
from backend.ml import apnea_service, sepsis_service
from backend.routes.predictions import store_prediction_in_influx
from backend.routes.apnea_detection import update_latest_detection
from backend.control import system_state
from backend.control.apnea_prevention import PreventionState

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
    prev_detection_class = None
    prev_env_status_stale = False

    # Prediction scheduling counters
    last_apnea_prediction_time = 0.0
    last_sepsis_prediction_time = 0.0

    while True:
        try:
            now = time.time()

            # 1. Gather Temperature and Humidity (Simulated or InfluxDB)
            inc_vals = None
            if system_state.sim_state.simulated_temp is not None:
                temp = system_state.sim_state.simulated_temp
            else:
                inc_vals = influx_client.query_latest_incubator_values(patient_id)
                status = inc_vals.get("data_status", "missing")
                if status in ("stale", "missing"):
                    temp = None
                else:
                    temp = inc_vals.get("air_temp")

            if system_state.sim_state.simulated_humidity is not None:
                humidity = system_state.sim_state.simulated_humidity
            else:
                if inc_vals is None:
                    inc_vals = influx_client.query_latest_incubator_values(patient_id)
                status = inc_vals.get("data_status", "missing")
                if status in ("stale", "missing"):
                    humidity = None
                else:
                    humidity = inc_vals.get("humidity")

            # Check and log stale/missing environment sensors
            if system_state.sim_state.simulated_temp is None and system_state.sim_state.simulated_humidity is None:
                if inc_vals is None:
                    inc_vals = influx_client.query_latest_incubator_values(patient_id)
                status = inc_vals.get("data_status", "missing")
                if status in ("stale", "missing"):
                    if not prev_env_status_stale:
                        event_type = "ENV_SENSOR_STALE" if status == "stale" else "ENV_SENSOR_FAILURE"
                        log_system_event(
                            patient_id=patient_id,
                            event_type=event_type,
                            severity="Warning",
                            message=f"Environment sensor data is {status}. Fail-safe active (heater & humidifier OFF).",
                            details={"status": status}
                        )
                        prev_env_status_stale = True
                else:
                    prev_env_status_stale = False

            # 2. Gather Vitals
            vitals = influx_client.query_latest_sensor_values(patient_id)
            hr = vitals.get("heart_rate")
            spo2 = vitals.get("spo2")

            # 3. Handle Breathing Pause (Simulated or camera respiration)
            respiration_data_missing = False
            if system_state.sim_state.simulated_apnea:
                system_state.sim_state.simulated_apnea_pause += interval_sec
                pause = system_state.sim_state.simulated_apnea_pause
                # Drop simulated vitals during active apnea to simulate brady/desat (ABH)
                if hr is not None:
                    hr = max(55.0, hr - 1.5 * pause)
                if spo2 is not None:
                    spo2 = max(75.0, spo2 - 0.4 * pause)
            else:
                system_state.sim_state.simulated_apnea_pause = 0.0

                # Camera respiration is the source of truth for apnea pause
                # duration. Do NOT infer a pause from a low respiration_rate
                # alone — that conflates "breathing slowly" with "not breathing".
                camera_breathing_detected = vitals.get("breathing_detected")
                respiration_data_missing = camera_breathing_detected is None
                if respiration_data_missing:
                    logger.warning(
                        "[SYSTEM-LOOP] camera_respiration_missing — no camera "
                        "respiration data available for this cycle. Apnea pause "
                        "cannot be reliably determined from camera data; "
                        "defaulting pause to 0.0 (surfaced via "
                        "data_quality.respiration_data_missing, NOT treated as "
                        "confirmed normal breathing)."
                    )
                    pause = 0.0
                else:
                    camera_live_pause = vitals.get("time_since_last_breath_sec") or 0.0
                    camera_max_pause = vitals.get("max_pause_sec") or 0.0
                    pause = max(camera_live_pause, camera_max_pause)

            # 4. Feed Respiration and Vitals into Breathing Monitor
            vibrator_is_on = system_state.prevention_manager.vibration_active
            breath_status = system_state.breathing_monitor.process_sample(
                timestamp=now,
                time_since_last_breath_sec=pause,
                heart_rate=hr,
                spo2=spo2,
                vibrator_is_on=vibrator_is_on,
            )

            # 4b. Run live apnea detection service (separate from breathing monitor)
            # Thresholds come from the active THRESHOLD_PROFILE (bench_23yo_servo
            # by default during lab testing, clinical_neonatal for the real
            # deployment) — see backend/threshold_profiles.py.
            detection_result = detect_apnea_live(
                time_since_last_breath_sec=pause,
                max_pause_sec=breath_status["key_values"].get("max_pause_sec", pause),
                heart_rate=hr,
                spo2=spo2,
                profile=cfg.active_profile,
                respiration_data_missing=respiration_data_missing,
            )
            detection_result["patient_id"] = patient_id
            update_latest_detection(detection_result)

            # Log detection class transitions
            current_detection = detection_result.get("detection_class", "no_apnea")
            if current_detection != prev_detection_class and current_detection != "no_apnea":
                severity_map = {
                    "warning_pause": "Warning",
                    "cardiorespiratory_warning": "Warning",
                    "apnea_event": "High",
                    "critical_event": "Critical",
                }
                log_system_event(
                    patient_id=patient_id,
                    event_type=f"DETECTION_{current_detection.upper()}",
                    severity=severity_map.get(current_detection, "Warning"),
                    message=f"Apnea detection: {current_detection} — {', '.join(detection_result.get('reasons', []))}",
                    details={
                        "detection_class": current_detection,
                        "key_values": detection_result.get("key_values", {}),
                    },
                )

                # Fix 5: Store detection events in InfluxDB
                try:
                    influx_client.write_apnea_detection_event(patient_id, detection_result)
                except Exception as e:
                    logger.debug(f"[SYSTEM-LOOP] Detection event write skipped: {e}")

            prev_detection_class = current_detection

            # 5. Handle Rescue via Detection Service (Fix 4)
            # Detection-driven rescue: use rescue_action_requested from detection service
            if detection_result.get("rescue_action_requested", False):
                if system_state.prevention_manager.state.value not in ("EMERGENCY_STOPPED", "RESCUE_ACTIVE"):
                    system_state.prevention_manager.on_confirmed_apnea()
            # Also respect breathing monitor for backward compatibility
            elif breath_status["confirmed_apnea"]:
                if system_state.prevention_manager.state.value not in ("EMERGENCY_STOPPED", "RESCUE_ACTIVE"):
                    system_state.prevention_manager.on_confirmed_apnea()
            elif system_state.sim_state.simulated_apnea and pause < 10.0:
                # In simulation, trigger high risk immediately (dev/test shortcut —
                # does not call the real ML model, so it's kept separate from the
                # scheduled prediction below).
                if system_state.prevention_manager.state.value == "IDLE":
                    system_state.prevention_manager.on_apnea_prediction(
                        risk_level="high", probability=0.85
                    )

            # Tick prevention state machine
            system_state.prevention_manager.tick()

            # 5a. Fix 6 / Fix 7: Scheduled apnea ML prediction — ACTUALLY RUN ML
            # inference. Runs independently of confirmed-apnea/rescue/emergency
            # state (previously this was nested inside the rescue if/elif/else
            # above and got skipped whenever apnea was confirmed — exactly when
            # you'd most want fresh predictions). apnea_service.predict_apnea()
            # itself refuses to run on missing/stale/insufficient data (Part 4),
            # so no extra staleness check is needed here. Skipped only during
            # the simulated-apnea dev/test shortcut above, to avoid the fake
            # simulated trigger and a real model call fighting each other.
            if not (system_state.sim_state.simulated_apnea and pause < 10.0):
                if now - last_apnea_prediction_time >= cfg.APNEA_PREDICTION_INTERVAL_SEC:
                    last_apnea_prediction_time = now
                    try:
                        # Committee demo: if an active demo context targets the
                        # apnea model for THIS patient, read only the seeded demo
                        # timeline (source + timeline_id). Otherwise run live with
                        # no filters (identical to normal operation).
                        demo_ctx = system_state.get_active_demo_context()
                        apnea_kwargs = {}
                        if (
                            demo_ctx
                            and "apnea" in demo_ctx["target_models"]
                            and demo_ctx["patient_id"] == patient_id
                        ):
                            apnea_kwargs = {
                                "source_filter": demo_ctx["source"],
                                "timeline_id": demo_ctx["timeline_id"],
                            }
                        apnea_pred = apnea_service.predict_apnea(
                            patient_id, window_minutes=7.5, **apnea_kwargs
                        )
                        if apnea_pred and apnea_pred.get("success"):
                            # Tag the stored result with the demo case name for
                            # readback/debug when this was a demo prediction.
                            if apnea_kwargs and demo_ctx:
                                apnea_pred["case_name"] = demo_ctx.get("case_name")
                            # Store in InfluxDB for dashboard/history
                            store_prediction_in_influx(patient_id, apnea_pred, None)
                            # Feed into prevention state machine (on_apnea_prediction
                            # itself ignores the trigger if RESCUE_ACTIVE/DISABLED/etc.)
                            system_state.prevention_manager.on_apnea_prediction(
                                risk_level=apnea_pred["status"],
                                probability=apnea_pred["probability"],
                            )
                            logger.info(
                                f"[SYSTEM-LOOP] Apnea prediction: "
                                f"{apnea_pred['status']} (prob={apnea_pred['probability']:.3f})"
                            )
                        else:
                            logger.debug(
                                f"[SYSTEM-LOOP] Apnea prediction skipped/failed: "
                                f"{apnea_pred.get('error') if apnea_pred else 'no result'}"
                            )
                    except Exception as e:
                        logger.debug(f"[SYSTEM-LOOP] Apnea prediction skipped: {e}")

            # 5c. Automatic post-termination breathing recheck (Fix: emergency
            # auto-reset). Once the termination burst completes, the manager
            # enters EMERGENCY_STOPPED awaiting recheck. Re-check automatically
            # every loop tick using the SAME detection signal that triggers
            # termination, so a caregiver does NOT have to click "Acknowledge"
            # before the system can recover and handle the next apnea event.
            # If apnea is still confirmed, this is a deliberate no-op (stays
            # EMERGENCY_STOPPED, still requires clinical attention).
            if system_state.prevention_manager.state == PreventionState.EMERGENCY_STOPPED:
                still_confirmed = (
                    detection_result.get("confirmed_apnea", False)
                    or breath_status["confirmed_apnea"]
                )
                system_state.prevention_manager.on_rescue_recheck(
                    breathing_restored=not still_confirmed
                )

            # 5b. Fix 6 / Fix 7: Scheduled sepsis prediction — ACTUALLY RUN ML
            # inference. Runs unconditionally at the top level of the loop
            # (NOT nested under any rescue/emergency/confirmed-apnea branch),
            # so it is never accidentally blocked by emergency state.
            # predict_sepsis() itself refuses to run on missing/stale data
            # (Part 4) and only stores a result when success=True.
            if now - last_sepsis_prediction_time >= cfg.SEPSIS_PREDICTION_INTERVAL_SEC:
                last_sepsis_prediction_time = now
                try:
                    # Committee demo: if an active demo context targets the
                    # sepsis model for THIS patient, read only the seeded demo
                    # timeline. Otherwise run live with no filters. Sepsis is
                    # advisory only and never drives any actuator.
                    demo_ctx = system_state.get_active_demo_context()
                    sepsis_kwargs = {}
                    if (
                        demo_ctx
                        and "sepsis" in demo_ctx["target_models"]
                        and demo_ctx["patient_id"] == patient_id
                    ):
                        sepsis_kwargs = {
                            "source_filter": demo_ctx["source"],
                            "timeline_id": demo_ctx["timeline_id"],
                        }
                    sepsis_pred = sepsis_service.predict_sepsis(
                        patient_id, window_minutes=360.0, **sepsis_kwargs
                    )
                    if sepsis_pred and sepsis_pred.get("success"):
                        if sepsis_kwargs and demo_ctx:
                            sepsis_pred["case_name"] = demo_ctx.get("case_name")
                        # Store in InfluxDB
                        store_prediction_in_influx(patient_id, None, sepsis_pred)
                        # Log the result (advisory is computed on-demand in GET endpoints)
                        logger.info(
                            f"[SYSTEM-LOOP] Sepsis prediction: "
                            f"{sepsis_pred.get('risk_level', 'unknown')} "
                            f"({sepsis_pred.get('physiological_deterioration_percentage', 0):.1f}%)"
                        )
                    else:
                        logger.debug(
                            f"[SYSTEM-LOOP] Sepsis prediction skipped/failed: "
                            f"{sepsis_pred.get('error') if sepsis_pred else 'no result'}"
                        )
                except Exception as e:
                    logger.debug(f"[SYSTEM-LOOP] Sepsis prediction update skipped: {e}")

            # 6. Run Hysteresis Thermal Control
            thermal_status = system_state.thermal_controller.process_temperature(now, temp)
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
                    message=f"Incubator temperature status changed to {temp_status} ({f'{temp:.1f}' if temp is not None else 'None'} °C).",
                    details={"temperature_c": temp},
                )
                prev_temp_status = temp_status

            # 7. Run Humidity Monitor with Humidifier Control
            humidity_status = system_state.humidity_monitor.process_humidity(humidity)
            hum_status = humidity_status["humidity_status"]

            # Log humidity status changes on transition
            if hum_status != prev_humidity_status:
                severity = "Warning" if "Warning" in hum_status else "Normal"
                log_system_event(
                    patient_id=patient_id,
                    event_type=f"HUMIDITY_{hum_status.upper().replace(' ', '_')}",
                    severity=severity,
                    message=f"Incubator humidity status changed to {hum_status} ({f'{humidity:.1f}' if humidity is not None else 'None'}%).",
                    details={
                        "humidity_pct": humidity,
                        "humidifier_active": humidity_status.get("humidifier_active", False),
                    },
                )
                prev_humidity_status = hum_status

        except Exception as e:
            logger.error(f"[SYSTEM-LOOP] Loop iteration error: {e}", exc_info=True)

        await asyncio.sleep(interval_sec)
