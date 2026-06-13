"""
NeoGuard Apnea Prevention System API Routes
===========================================
"""

import logging
from fastapi import APIRouter
from backend import config
from backend.control.system_state import prevention_manager
from backend.db.event_logger import log_system_event

router = APIRouter()
logger = logging.getLogger(__name__)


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

    prevention_manager.acknowledge_emergency()
    return {"success": True, "status": prevention_manager.get_status()}


@router.post("/api/prevention/disable")
def disable_prevention():
    """Disables the mattress vibration prevention state machine."""
    prevention_manager.disable()
    return {"success": True, "status": prevention_manager.get_status()}


@router.post("/api/prevention/enable")
def enable_prevention():
    """Enables the mattress vibration prevention state machine."""
    prevention_manager.enable()
    return {"success": True, "status": prevention_manager.get_status()}
