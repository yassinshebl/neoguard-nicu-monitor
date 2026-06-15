"""
NeoGuard Central Control System State Singletons
================================================

All shared stateful objects (actuator driver, prevention manager,
breathing monitor, thermal controller, humidity monitor, sepsis advisory,
Arduino vibration client) are instantiated here as module-level singletons.

Import these directly where needed:
  from backend.control.system_state import prevention_manager, driver
"""

import logging
from typing import Optional, Dict, Any
from backend import config
from backend.neoguard_config import cfg
from backend.actuators.driver import create_actuator_driver
from backend.actuators.arduino_vibration_client import ArduinoVibrationClient
from backend.control.apnea_prevention import ApneaPreventionManager
from backend.control.breathing_monitor import BreathingMonitor
from backend.control.thermal_controller import ThermalController
from backend.control.humidity_monitor import HumidityMonitor
from backend.control.sepsis_advisory import SepsisAdvisoryManager
from backend.db.event_logger import log_system_event

logger = logging.getLogger(__name__)


class SystemSimulationState:
    """Holds developer simulation overrides for demonstrating system behaviors."""

    def __init__(self):
        self.simulated_apnea = False
        self.simulated_apnea_pause = 0.0
        self.simulated_sepsis_pct = None
        self.simulated_temp = None
        self.simulated_humidity = None

    def reset(self):
        self.simulated_apnea = False
        self.simulated_apnea_pause = 0.0
        self.simulated_sepsis_pct = None
        self.simulated_temp = None
        self.simulated_humidity = None


# State instances
sim_state = SystemSimulationState()
driver = create_actuator_driver(cfg)
arduino_client = ArduinoVibrationClient(cfg)


def handle_prevention_event(event_type: str, details: dict):
    """Callback triggered by the ApneaPreventionManager on state change."""
    message = f"Apnea prevention system event: {event_type}"

    # SVS events
    if event_type == "SVS_SESSION_STARTED":
        message = f"SVS prevention session started (risk={details.get('risk_level')}, prob={details.get('probability', 0.0):.2f})"
    elif event_type == "SVS_VIBRATION_ON":
        message = "SVS mattress vibration activated (stimulation ON)"
    elif event_type == "SVS_VIBRATION_OFF":
        message = "SVS mattress vibration deactivated (stimulation OFF)"
    elif event_type == "SVS_SESSION_COMPLETED":
        message = "SVS prevention session completed successfully"
    elif event_type == "SVS_SESSION_CANCELLED":
        message = f"SVS prevention session cancelled. Reason: {details.get('reason')}"
    elif event_type == "SVS_COOLDOWN_STARTED":
        message = "SVS prevention cooldown started (duration 5 min)"
    elif event_type == "SVS_COOLDOWN_COMPLETED":
        message = "SVS prevention cooldown completed, returning to IDLE"

    # Rescue events
    elif event_type == "RESCUE_STARTED":
        message = f"RESCUE vibration started — confirmed apnea (duration {details.get('rescue_duration_sec', 20)}s)"
    elif event_type == "RESCUE_COMPLETED":
        message = "RESCUE vibration completed — recheck breathing"
    elif event_type == "RESCUE_RECHECK_NEEDED":
        message = "RESCUE: Recheck breathing status after vibration"
    elif event_type == "RESCUE_BREATHING_RESTORED":
        message = "Breathing restored after rescue vibration"
    elif event_type == "RESCUE_BREATHING_NOT_RESTORED":
        message = "WARNING: Breathing NOT restored after rescue — immediate intervention required"

    # Legacy compatibility
    elif event_type == "PREVENTION_SESSION_STARTED":
        message = f"Apnea prevention session started (risk={details.get('risk_level')}, prob={details.get('probability', 0.0):.2f})"
    elif event_type == "VIBRATION_ON":
        message = "Mattress vibration activated (stimulation ON)"
    elif event_type == "VIBRATION_OFF":
        message = "Mattress vibration deactivated (stimulation OFF)"
    elif event_type == "PREVENTION_SESSION_COMPLETED":
        message = "Apnea prevention session completed successfully"
    elif event_type == "PREVENTION_SESSION_CANCELLED":
        message = f"Apnea prevention session cancelled. Reason: {details.get('reason')}"
    elif event_type == "PREVENTION_COOLDOWN_STARTED":
        message = "Apnea prevention cooldown started (duration 5 min)"
    elif event_type == "PREVENTION_COOLDOWN_COMPLETED":
        message = "Apnea prevention cooldown completed, returning to IDLE"

    # Determine severity
    severity = "Normal"
    if "CANCELLED" in event_type and details.get("reason") == "confirmed_apnea_override":
        severity = "High"
    elif "RESCUE" in event_type:
        severity = "High"
    elif "NOT_RESTORED" in event_type:
        severity = "Critical"

    log_system_event(
        patient_id=config.PATIENT_ID,
        event_type=event_type,
        severity=severity,
        message=message,
        details=details,
    )


prevention_manager = ApneaPreventionManager(
    driver, cfg,
    arduino_client=arduino_client,
    on_event=handle_prevention_event,
)
breathing_monitor = BreathingMonitor(cfg)
thermal_controller = ThermalController(driver, cfg)
humidity_monitor = HumidityMonitor(cfg, actuator_driver=driver)
sepsis_advisory = SepsisAdvisoryManager(cfg)
