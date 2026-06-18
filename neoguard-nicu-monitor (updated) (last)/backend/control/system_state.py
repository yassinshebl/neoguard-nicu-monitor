"""
NeoGuard Central Control System State Singletons
================================================

All shared stateful objects (actuator driver, prevention manager,
breathing monitor, thermal controller, humidity monitor, sepsis advisory,
SVS audio vibration controller, termination actuator controller) are
managed here.

SVS (svs_controller) is PREVENTION ONLY. Termination (termination_controller)
is the separate, independent confirmed-apnea actuator path. They are never
the same object and never substitute for each other.

DEPLOYMENT ROLE SAFETY
----------------------
On the SERVER, hardware singletons (driver, svs_controller,
termination_controller, prevention_manager, thermal_controller,
humidity_monitor) default to safe simulation/no-op instances that never
touch GPIO or audio devices. The full hardware initialization only happens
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
from pi_services.svs.audio_svs_controller import AudioSVSController
from pi_services.termination.termination_actuator_controller import TerminationActuatorController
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

# Default: safe simulation driver (no GPIO, just logging)
driver = SimulationActuatorDriver()
# Safe by construction: AudioSVSController is a no-op unless SVS_AUDIO_ENABLED=true,
# which is only set on the Raspberry Pi (.env.pi.example), never on the server.
svs_controller = AudioSVSController()
# Safe by construction: TerminationActuatorController is a no-op unless
# TERMINATION_ENABLED=true, which is only set on the Raspberry Pi, never on
# the server. This is a separate object from svs_controller — it drives the
# confirmed-apnea burst, not SVS prevention.
termination_controller = TerminationActuatorController()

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

    # Termination events (confirmed apnea — NOT SVS; state names kept as
    # RESCUE_* for backward compatibility with frontend/tests)
    elif event_type == "RESCUE_STARTED":
        message = f"TERMINATION burst started — confirmed apnea (duration {details.get('rescue_duration_sec', 4)}s)"
    elif event_type == "RESCUE_COMPLETED":
        message = "TERMINATION burst completed — recheck breathing"
    elif event_type == "RESCUE_RECHECK_NEEDED":
        message = "TERMINATION: Recheck breathing status after burst"
    elif event_type == "RESCUE_BREATHING_RESTORED":
        message = "Breathing restored after termination burst"
    elif event_type == "RESCUE_BREATHING_NOT_RESTORED":
        message = "WARNING: Breathing NOT restored after termination — immediate intervention required"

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
    vibration_controller=svs_controller,
    termination_controller=termination_controller,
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
    start real audio output via AudioSVSController, or play a real termination
    burst via TerminationActuatorController.

    Prevention vibration hardware (real deployment):
        Raspberry Pi 5 -> I2S -> 4 x MAX98357A -> 4 x LRA actuators
        Controlled by AudioSVSController (SVS_AUDIO_ENABLED=true in .env.pi)

    Termination hardware (confirmed apnea, real deployment):
        Raspberry Pi 5 -> ALSA/I2S -> MAX98357A -> VLV101040A LRA actuator
        Controlled by TerminationActuatorController (TERMINATION_ENABLED=true
        in .env.pi). This is independent of AudioSVSController/SVS.
    """
    global driver, svs_controller, termination_controller, prevention_manager, thermal_controller, humidity_monitor, _hardware_initialized

    if _hardware_initialized:
        logger.warning("[SYSTEM-STATE] initialize_hardware() called more than once — skipping")
        return

    logger.info("[SYSTEM-STATE] Initializing REAL hardware drivers (Raspberry Pi mode)")

    # Create real actuator driver (GPIO or simulation based on SIMULATION_MODE/GPIO_ENABLED)
    driver = create_actuator_driver(cfg)

    # AudioSVSController — the only PREVENTION vibration driver on the Pi.
    # It is a safe no-op internally unless SVS_AUDIO_ENABLED=true.
    svs_controller = AudioSVSController()
    logger.info(
        f"[SYSTEM-STATE] AudioSVSController initialised "
        f"(enabled={svs_controller.enabled}, device={svs_controller.device_id}, "
        f"freq=[{svs_controller.freq_min},{svs_controller.freq_max}] Hz)"
    )

    # TerminationActuatorController — the only confirmed-apnea TERMINATION
    # driver on the Pi. It is a safe no-op internally unless
    # TERMINATION_ENABLED=true. Independent of svs_controller.
    termination_controller = TerminationActuatorController()
    logger.info(
        f"[SYSTEM-STATE] TerminationActuatorController initialised "
        f"(enabled={termination_controller.enabled}, device={termination_controller.alsa_device}, "
        f"freq={termination_controller.frequency_hz} Hz, "
        f"amp={termination_controller.amplitude})"
    )

    # Rebuild control objects with the real driver
    prevention_manager = ApneaPreventionManager(
        driver, cfg,
        vibration_controller=svs_controller,
        termination_controller=termination_controller,
        on_event=handle_prevention_event,
    )
    thermal_controller = ThermalController(driver, cfg)
    humidity_monitor = HumidityMonitor(cfg, actuator_driver=driver)

    _hardware_initialized = True
    logger.info("[SYSTEM-STATE] Hardware initialization complete")


def is_hardware_initialized() -> bool:
    """Check if real hardware drivers have been initialized."""
    return _hardware_initialized
