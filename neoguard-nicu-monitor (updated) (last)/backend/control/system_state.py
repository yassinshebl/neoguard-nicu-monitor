"""
NeoGuard Central Control System State Singletons
================================================

All shared stateful objects (actuator driver, prevention manager,
breathing monitor, thermal controller, humidity monitor, sepsis advisory,
Arduino vibration client) are managed here.

DEPLOYMENT ROLE SAFETY
----------------------
On the SERVER, hardware singletons (driver, arduino_client, prevention_manager,
thermal_controller, humidity_monitor) default to safe simulation instances that
never touch GPIO or serial ports. The full hardware initialization only happens
when initialize_hardware() is explicitly called — which main.py only does when
DEPLOYMENT_ROLE=raspberry_pi AND ENABLE_CONTROL_LOOP=true.

Import these directly where needed:
  from backend.control.system_state import prevention_manager, driver
"""

import logging
from typing import Optional, Dict, Any
from backend import config
from backend.neoguard_config import cfg
from backend.actuators.driver import create_actuator_driver, SimulationActuatorDriver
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


# --------------------------------------------------------------------------
# Safe default instances — these are always available regardless of role.
# On the server, these simulation instances are the ONLY ones used.
# On the Pi, initialize_hardware() replaces them with real hardware drivers.
# --------------------------------------------------------------------------
sim_state = SystemSimulationState()

# Default: safe simulation driver (no GPIO, no serial, just logging)
driver = SimulationActuatorDriver()
arduino_client = ArduinoVibrationClient(cfg)  # Safe: SIMULATION_MODE=True on server → log-only

# Track whether hardware was initialized
_hardware_initialized = False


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


# Create control objects with safe defaults (simulation driver)
prevention_manager = ApneaPreventionManager(
    driver, cfg,
    arduino_client=arduino_client,
    on_event=handle_prevention_event,
)
breathing_monitor = BreathingMonitor(cfg)
thermal_controller = ThermalController(driver, cfg)
humidity_monitor = HumidityMonitor(cfg, actuator_driver=driver)
sepsis_advisory = SepsisAdvisoryManager(cfg)


def initialize_hardware():
    """
    Replace default simulation singletons with real hardware drivers.

    Called ONLY when DEPLOYMENT_ROLE=raspberry_pi AND ENABLE_CONTROL_LOOP=true.
    This is the only code path that can create a RaspberryPiGPIOActuatorDriver,
    open an Arduino serial connection (legacy), or start the AudioSVSController.

    Prevention vibration hardware (real deployment):
        Raspberry Pi 5 -> I2S -> 4 x MAX98357A -> 4 x LRA actuators
        Controlled by AudioSVSController (SVS_AUDIO_ENABLED=true in .env.pi)

    Arduino/DRV2605L is retained as a fallback but disabled by default.
    """
    global driver, arduino_client, prevention_manager, thermal_controller, humidity_monitor, _hardware_initialized

    if _hardware_initialized:
        logger.warning("[SYSTEM-STATE] initialize_hardware() called more than once — skipping")
        return

    logger.info("[SYSTEM-STATE] Initializing REAL hardware drivers (Raspberry Pi mode)")

    # Create real actuator driver (GPIO or simulation based on SIMULATION_MODE/GPIO_ENABLED)
    driver = create_actuator_driver(cfg)

    # Arduino client (legacy — disabled unless ARDUINO_SERIAL_ENABLED=true in .env.pi)
    arduino_client = ArduinoVibrationClient(cfg)

    # AudioSVSController — primary prevention vibration driver on Pi
    if cfg.SVS_AUDIO_ENABLED:
        try:
            from pi_services.svs.audio_svs_controller import AudioSVSController
            svs_audio = AudioSVSController()
            logger.info(
                f"[SYSTEM-STATE] AudioSVSController initialised "
                f"(device={svs_audio.device_id}, "
                f"freq=[{svs_audio.freq_min},{svs_audio.freq_max}] Hz)"
            )
            # Wire into prevention manager if it supports an audio controller
            # (ApneaPreventionManager uses arduino_client for vibration commands;
            #  swap it for the audio controller when SVS_AUDIO_ENABLED=True)
            arduino_client = svs_audio  # duck-typed: start/stop prevention
        except Exception as e:
            logger.error(f"[SYSTEM-STATE] AudioSVSController init failed: {e}")
            logger.warning("[SYSTEM-STATE] Falling back to Arduino/simulation client.")
    else:
        logger.info(
            "[SYSTEM-STATE] SVS_AUDIO_ENABLED=false — using Arduino client "
            "(ARDUINO_SERIAL_ENABLED controls whether it opens a real serial port)."
        )

    # Rebuild control objects with the real driver
    prevention_manager = ApneaPreventionManager(
        driver, cfg,
        arduino_client=arduino_client,
        on_event=handle_prevention_event,
    )
    thermal_controller = ThermalController(driver, cfg)
    humidity_monitor = HumidityMonitor(cfg, actuator_driver=driver)

    _hardware_initialized = True
    logger.info("[SYSTEM-STATE] Hardware initialization complete")


def is_hardware_initialized() -> bool:
    """Check if real hardware drivers have been initialized."""
    return _hardware_initialized
