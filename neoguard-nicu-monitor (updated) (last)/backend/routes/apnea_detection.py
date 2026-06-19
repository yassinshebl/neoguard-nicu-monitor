"""
NeoGuard Apnea Detection API Routes
====================================

REST endpoints for real-time apnea detection (rule-based v3).
These are SEPARATE from the apnea prediction endpoints in predictions.py.
"""

import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional
from backend.ml.apnea_detection_service import detect_apnea_live, detect_apnea_from_window
from backend.neoguard_config import cfg

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/patients", tags=["Apnea Detection"])


# ------------------------------------------------------------------
# Request / Response Models
# ------------------------------------------------------------------

class LiveDetectionRequest(BaseModel):
    """Request body for live apnea detection from camera + PPG."""
    # Camera respiratory fields
    time_since_last_breath_sec: Optional[float] = Field(
        default=None,
        description="Growing real-time pause value from camera (seconds)."
    )
    max_pause_sec: Optional[float] = Field(
        default=None,
        description="Longest completed pause in the rolling window (seconds)."
    )
    mean_rr: Optional[float] = Field(
        default=None,
        description="Mean respiratory rate from camera (breaths/min)."
    )
    min_rr: Optional[float] = Field(default=None)
    max_rr: Optional[float] = Field(default=None)
    signal_quality: Optional[str] = Field(
        default=None,
        description="Camera signal quality: good / moderate / bad."
    )
    breathing_detected: Optional[bool] = Field(
        default=None,
        description="Whether the camera module detected active breathing."
    )
    motion_artifact_flag: Optional[bool] = Field(
        default=None,
        description="True if the camera signal has motion artifacts."
    )
    # PPG vital signs (from sensor_writer_influx.py — optional, may arrive separately)
    heart_rate: Optional[float] = Field(
        default=None,
        description="Current heart rate from PPG sensor (bpm)."
    )
    spo2: Optional[float] = Field(
        default=None,
        description="Current SpO2 from PPG sensor (%)."
    )
    store_result: bool = Field(default=True)


# ------------------------------------------------------------------
# In-memory latest detection result (for status polling)
# ------------------------------------------------------------------

_latest_detection: dict = {}

# Structured placeholder returned whenever no real detection result exists
# yet (e.g. right after backend startup, before the first system_loop tick).
# Every consumer (this route, /api/patients, /api/system/status) must use
# this same shape — never an empty dict — so the frontend can render a
# clear "No Data" state instead of "Detection status unavailable".
NO_DATA_DETECTION: dict = {
    "detection_class": "no_data",
    "severity": "Unknown",
    "confirmed_apnea": False,
    "critical_event": False,
    "rescue_action_requested": False,
    "reasons": [],
    "recommended_action": "No detection data available yet.",
    "key_values": {},
    "live_pause_sec": None,
    "window_max_pause_sec": None,
}


def get_latest_detection() -> dict:
    """
    Return the latest detection result (thread-safe read).

    Returns NO_DATA_DETECTION (never an empty dict) until the first real
    detection result has been recorded via update_latest_detection().
    """
    if not _latest_detection:
        return dict(NO_DATA_DETECTION)
    return dict(_latest_detection)


def update_latest_detection(result: dict) -> None:
    """Update the latest detection result (called by system loop)."""
    global _latest_detection
    _latest_detection = result


# ------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------

@router.post("/{patient_id}/apnea-detection/live")
async def live_apnea_detection(patient_id: str, body: LiveDetectionRequest):
    """
    Process a live sensor sample through the rule-based apnea detection engine.

    Called by the sensor writer or system loop whenever new readings arrive.
    Returns the detection classification with full clinical context.
    """
    try:
        result = detect_apnea_live(
            time_since_last_breath_sec=body.time_since_last_breath_sec,
            max_pause_sec=body.max_pause_sec,
            heart_rate=body.heart_rate,
            spo2=body.spo2,
            mean_rr=body.mean_rr,
            min_rr=body.min_rr,
            max_rr=body.max_rr,
            profile=cfg.active_profile,
        )
        result["patient_id"] = patient_id

        # Store latest for status polling
        update_latest_detection(result)

        return result

    except Exception as e:
        logger.error(f"[APNEA-DETECTION-API] Live detection error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Detection error: {str(e)}")


@router.get("/{patient_id}/apnea-detection/status")
async def get_apnea_detection_status(patient_id: str):
    """
    Return the latest apnea detection result.

    This is a READ-ONLY endpoint — it does NOT trigger a new detection.
    Useful for dashboard polling. Returns the structured NO_DATA_DETECTION
    placeholder (never an empty dict) if no detection has run yet.
    """
    latest = get_latest_detection()
    latest["patient_id"] = patient_id
    return latest


@router.get("/{patient_id}/apnea-detection/window")
async def window_apnea_detection(
    patient_id: str,
    window_minutes: float = 1.0,
):
    """
    Run apnea detection on the last N minutes of historical InfluxDB data.

    This queries InfluxDB for the specified window and applies the
    rule-based detection engine on the aggregated features.
    """
    try:
        result = detect_apnea_from_window(
            patient_id=patient_id,
            window_minutes=window_minutes,
            profile=cfg.active_profile,
        )
        return result

    except Exception as e:
        logger.error(f"[APNEA-DETECTION-API] Window detection error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Detection error: {str(e)}")
