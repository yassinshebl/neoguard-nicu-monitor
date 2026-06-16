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


def get_latest_detection() -> dict:
    """Return the latest detection result (thread-safe read)."""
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
    Useful for dashboard polling.
    """
    latest = get_latest_detection()

    if not latest:
        return {
            "detection_class": "no_data",
            "severity": "Unknown",
            "patient_id": patient_id,
            "message": "No detection data available yet.",
            "confirmed_apnea": False,
            "critical_event": False,
        }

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
        )
        return result

    except Exception as e:
        logger.error(f"[APNEA-DETECTION-API] Window detection error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Detection error: {str(e)}")
