"""
NeoGuard Apnea Prevention System API Routes
===========================================

DEPLOYMENT SAFETY NOTE
----------------------
On the SERVER (DEPLOYMENT_ROLE=server), these routes update the in-memory
prevention_manager state which uses a SimulationActuatorDriver. This means:
  - No real actuators are ever triggered.
  - The dashboard state changes (e.g. "enabled" / "disabled") are reflected
    in the API response, but NO physical hardware is controlled.
  - Only the Raspberry Pi (DEPLOYMENT_ROLE=raspberry_pi) can control real
    GPIO pins, Arduino serial, and physical vibration motors.

Future: A server-to-Pi command bridge (MQTT, WebSocket, REST polling, or
InfluxDB command bucket) would allow the server frontend to send commands
to the Pi's actuators. This is NOT implemented yet.
"""

import logging
from fastapi import APIRouter
from backend import config
# NOTE: We import the module, NOT the singletons directly, so that when
# initialize_hardware() replaces the globals on the Pi, our code always
# accesses the CURRENT (possibly upgraded) objects via the module reference.
from backend.control import system_state
from backend.db.event_logger import log_system_event

router = APIRouter()
logger = logging.getLogger(__name__)


def _deployment_note() -> dict:
    """
    Return a deployment context note for API responses.
    Helps the frontend/caller understand if commands reach real hardware.
    """
    role = config.DEPLOYMENT_ROLE
    if role != "raspberry_pi":
        return {
            "deployment_role": role,
            "hardware_controlled": False,
            "note": (
                "This backend is running in server mode. Prevention state was "
                "updated locally but NO physical actuators were triggered. "
                "Only the Raspberry Pi backend controls real hardware."
            ),
        }
    return {
        "deployment_role": role,
        "hardware_controlled": True,
    }


@router.post("/api/prevention/acknowledge")
def acknowledge_prevention_emergency():
    """Caregiver acknowledges a confirmed apnea emergency. Resets system to IDLE."""
    patient_id = config.PATIENT_ID
    logger.info(f"[API] Caregiver acknowledged emergency for {patient_id}")

    # Log acknowledgment event
    log_system_event(
        patient_id=patient_id,
        event_type="ALARM_ACKNOWLEDGED",
        severity="Normal",
        message="Caregiver acknowledged apnea emergency. Alarms and overrides reset.",
    )

    # NOTE: On server, this only updates SimulationActuatorDriver state.
    # Real actuator control requires the Pi backend.
    system_state.prevention_manager.acknowledge_emergency()
    return {
        "success": True,
        "status": system_state.prevention_manager.get_status(),
        "deployment": _deployment_note(),
    }


@router.post("/api/prevention/disable")
def disable_prevention():
    """Disables the mattress vibration prevention state machine."""
    # NOTE: On server, this only updates SimulationActuatorDriver state.
    # Real actuator control requires the Pi backend.
    system_state.prevention_manager.disable()
    return {
        "success": True,
        "status": system_state.prevention_manager.get_status(),
        "deployment": _deployment_note(),
    }


@router.post("/api/prevention/enable")
def enable_prevention():
    """Enables the mattress vibration prevention state machine."""
    # NOTE: On server, this only updates SimulationActuatorDriver state.
    # Real actuator control requires the Pi backend.
    system_state.prevention_manager.enable()
    return {
        "success": True,
        "status": system_state.prevention_manager.get_status(),
        "deployment": _deployment_note(),
    }
