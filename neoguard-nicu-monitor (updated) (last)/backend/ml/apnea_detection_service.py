"""
NeoGuard Apnea Detection Service — Rule-Based v3
=================================================

Implements the clinical threshold detection rules for real-time apnea
event identification. This is SEPARATE from the ML-based apnea prediction
service (apnea_service.py) which handles early warning via 7.5-min windows.

Detection operates on 1-minute windows of live sensor data and classifies
the infant's current state into 5 levels:

    1. critical_event  — Life-threatening (pause ≥30s, HR <60, SpO₂ <80)
    2. apnea_event     — Confirmed apnea (pause ≥20s, or ABH combo)
    3. warning_pause   — Breathing pause ≥10s without apnea criteria
    4. cardiorespiratory_warning — HR/SpO₂ abnormal without pause
    5. no_apnea        — All readings within normal range

IMPORTANT — PROTOTYPE ONLY
---------------------------
This is an MVP proof-of-concept. It does NOT provide a clinically confirmed
diagnosis of neonatal apnea. All clinical decisions must be made by qualified
medical personnel.
"""

import math
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

from backend.threshold_profiles import ThresholdProfile

logger = logging.getLogger(__name__)


def _profile_kwargs(profile: Optional[ThresholdProfile]) -> Dict[str, float]:
    """
    Build the apply_apnea_detection_rules() threshold kwargs from a
    ThresholdProfile. Returns {} (i.e. use apply_apnea_detection_rules'
    clinical_neonatal-equivalent defaults) when profile is None, so direct/
    test callers that don't pass a profile keep their existing behaviour.
    """
    if profile is None:
        return {}
    return {
        "pause_warning_sec": profile.pause_warning_sec,
        "pause_confirmed_sec": profile.pause_confirmed_sec,
        "pause_critical_sec": profile.pause_critical_sec,
        "hr_bradycardia": profile.hr_bradycardia,
        "hr_moderate_bradycardia": profile.hr_moderate_bradycardia,
        "hr_severe_bradycardia": profile.hr_severe_bradycardia,
        "spo2_desaturation": profile.spo2_desaturation,
        "spo2_high_desaturation": profile.spo2_high_desaturation,
        "spo2_critical_desaturation": profile.spo2_critical_desaturation,
    }


# ------------------------------------------------------------------
# Core Rule Engine
# ------------------------------------------------------------------

def apply_apnea_detection_rules(
    max_pause_sec: float = 0.0,
    min_hr: Optional[float] = None,
    brady_min_hr: Optional[float] = None,
    min_spo2: Optional[float] = None,
    mean_rr: Optional[float] = None,
    min_rr: Optional[float] = None,
    max_rr: Optional[float] = None,
    mean_hr: Optional[float] = None,
    mean_spo2: Optional[float] = None,
    *,
    pause_warning_sec: float = 10.0,
    pause_confirmed_sec: float = 20.0,
    pause_critical_sec: float = 30.0,
    hr_bradycardia: float = 100.0,
    hr_moderate_bradycardia: float = 80.0,
    hr_severe_bradycardia: float = 60.0,
    spo2_desaturation: float = 88.0,
    spo2_high_desaturation: float = 85.0,
    spo2_critical_desaturation: float = 80.0,
) -> Dict[str, Any]:
    """
    Apply the v3 rule-based threshold detection logic.

    This function is the stateless core of the detection system.
    It takes aggregated feature values from a 1-minute window and
    returns a classification result with full clinical context.

    The threshold keyword-only arguments default to the clinical_neonatal
    profile values (backend/threshold_profiles.py) so existing callers that
    don't pass a profile keep the exact same behaviour. Production call sites
    (detect_apnea_live / detect_apnea_from_window) thread the ACTIVE profile's
    thresholds through instead of relying on these defaults — see their
    `profile` parameter.

    Args:
        max_pause_sec: Longest breathing pause in the window (seconds).
        min_hr: Minimum heart rate in the window (bpm). None if unavailable.
        brady_min_hr: Minimum HR during bradycardia episodes. May be lower
                      than min_hr. None if unavailable.
        min_spo2: Minimum SpO₂ in the window (%). None if unavailable.
        mean_rr: Mean respiratory rate. Contextual, not used in rules.
        min_rr: Min respiratory rate. Contextual.
        max_rr: Max respiratory rate. Contextual.
        mean_hr: Mean heart rate. Contextual.
        mean_spo2: Mean SpO₂. Contextual.
        pause_warning_sec / pause_confirmed_sec / pause_critical_sec: Apnea
            pause thresholds (seconds) — see ThresholdProfile.
        hr_bradycardia / hr_moderate_bradycardia / hr_severe_bradycardia:
            Heart rate thresholds (bpm) — see ThresholdProfile.
        spo2_desaturation / spo2_high_desaturation / spo2_critical_desaturation:
            SpO2 thresholds (%) — see ThresholdProfile.

    Returns:
        Detection result dictionary matching the documented output format.
    """
    # Effective HR for bradycardia checks — use lowest available
    effective_hr = None
    if min_hr is not None and brady_min_hr is not None:
        effective_hr = min(min_hr, brady_min_hr)
    elif min_hr is not None:
        effective_hr = min_hr
    elif brady_min_hr is not None:
        effective_hr = brady_min_hr

    # --- Threshold flags ---
    t_warning_pause = max_pause_sec >= pause_warning_sec
    t_confirmed_apnea = max_pause_sec >= pause_confirmed_sec
    t_critical_long_pause = max_pause_sec >= pause_critical_sec

    t_bradycardia = effective_hr is not None and effective_hr < hr_bradycardia
    t_moderate_bradycardia = effective_hr is not None and effective_hr < hr_moderate_bradycardia
    t_severe_bradycardia = effective_hr is not None and effective_hr < hr_severe_bradycardia

    t_desaturation = min_spo2 is not None and min_spo2 < spo2_desaturation
    t_high_desaturation = min_spo2 is not None and min_spo2 < spo2_high_desaturation
    t_critical_desaturation = min_spo2 is not None and min_spo2 < spo2_critical_desaturation

    t_short_pause_abh = (
        pause_warning_sec <= max_pause_sec < pause_confirmed_sec
        and (t_bradycardia or t_desaturation)
    )

    # --- Classification (Step 1 → Step 5 priority) ---
    reasons: List[str] = []
    warning_type: List[str] = []

    # Step 1: Critical event (highest priority)
    is_critical = t_critical_long_pause or t_severe_bradycardia or t_critical_desaturation

    if is_critical:
        detection_class = "critical_event"
        severity = "Critical"
        recommended_action = "CRITICAL ALERT: Immediate clinical response required."
        requires_recheck = True
        recheck_recommended_after_sec = 10

        if t_critical_long_pause:
            reasons.append(
                f"Critical long pause: pause {max_pause_sec:.0f} sec (>={pause_critical_sec:.0f} sec)"
            )
        if t_severe_bradycardia:
            reasons.append(
                f"Critical bradycardia: HR {effective_hr:.0f} bpm (<{hr_severe_bradycardia:.0f} bpm)"
            )
        if t_critical_desaturation:
            reasons.append(
                f"Critical desaturation: SpO₂ {min_spo2:.0f}% (<{spo2_critical_desaturation:.0f}%)"
            )

    # Step 2: Apnea event
    elif t_confirmed_apnea or t_short_pause_abh:
        detection_class = "apnea_event"
        severity = "High"
        recommended_action = "Trigger apnea alert/action and recheck after intervention."
        requires_recheck = True
        recheck_recommended_after_sec = 10

        if t_confirmed_apnea:
            reasons.append(
                f"Confirmed apnea: breathing pause {max_pause_sec:.0f} sec (>={pause_confirmed_sec:.0f} sec)"
            )
        elif t_short_pause_abh:
            abh_triggers = []
            if t_bradycardia:
                abh_triggers.append(f"HR {effective_hr:.0f} bpm (<{hr_bradycardia:.0f} bpm)")
            if t_desaturation:
                abh_triggers.append(f"SpO₂ {min_spo2:.0f}% (<{spo2_desaturation:.0f}%)")
            reasons.append(
                f"Short pause ABH detected: pause {max_pause_sec:.0f} sec "
                f"with {' and '.join(abh_triggers)}"
            )

    # Step 3: Warning pause
    elif t_warning_pause:
        detection_class = "warning_pause"
        severity = "Warning"
        recommended_action = (
            "Warning pause detected. Continue close monitoring and recheck breathing pattern."
        )
        requires_recheck = True
        recheck_recommended_after_sec = 15
        reasons.append(
            f"Warning pause detected: pause {max_pause_sec:.0f} sec (>={pause_warning_sec:.0f} sec)"
        )

    # Step 4: Cardiorespiratory warning
    elif t_bradycardia or t_desaturation:
        detection_class = "cardiorespiratory_warning"
        severity = "Warning"
        recommended_action = (
            "Cardiorespiratory warning detected. Review HR/SpO₂ and continue close monitoring."
        )
        requires_recheck = True
        recheck_recommended_after_sec = 15

        if t_bradycardia:
            warning_type.append("bradycardia")
            reasons.append(f"Bradycardia warning: HR {effective_hr:.0f} bpm (<{hr_bradycardia:.0f} bpm)")
        if t_desaturation:
            warning_type.append("desaturation")
            reasons.append(f"Desaturation warning: SpO₂ {min_spo2:.0f}% (<{spo2_desaturation:.0f}%)")

    # Step 5: No apnea
    else:
        detection_class = "no_apnea"
        severity = "Normal"
        recommended_action = "Continue routine monitoring."
        requires_recheck = False
        recheck_recommended_after_sec = None

    # --- Build output ---
    confirmed_apnea = is_critical or t_confirmed_apnea or t_short_pause_abh
    rescue_action_requested = detection_class in ("critical_event", "apnea_event")
    is_actionable = detection_class != "no_apnea"

    return {
        "detection_class": detection_class,
        "severity": severity,
        "warning_pause": t_warning_pause,
        "confirmed_apnea": confirmed_apnea,
        "critical_event": is_critical,
        "rescue_action_requested": rescue_action_requested,
        "is_actionable": is_actionable,
        "cardiorespiratory_warning": detection_class == "cardiorespiratory_warning",
        "warning_type": warning_type,
        "reasons": reasons,
        "thresholds_triggered": {
            "warning_pause": t_warning_pause,
            "confirmed_apnea": t_confirmed_apnea,
            "short_pause_abh": t_short_pause_abh,
            "bradycardia": t_bradycardia,
            "moderate_bradycardia": t_moderate_bradycardia,
            "severe_bradycardia": t_severe_bradycardia,
            "desaturation": t_desaturation,
            "high_desaturation": t_high_desaturation,
            "critical_desaturation": t_critical_desaturation,
            "critical_long_pause": t_critical_long_pause,
        },
        "key_values": {
            "max_pause_sec": max_pause_sec,
            "min_hr": effective_hr,
            "brady_min_hr": brady_min_hr,
            "min_spo2": min_spo2,
            "mean_spo2": mean_spo2,
            "mean_rr": mean_rr,
            "min_rr": min_rr,
            "max_rr": max_rr,
        },
        "recommended_action": recommended_action,
        "requires_recheck": requires_recheck,
        "recheck_recommended_after_sec": recheck_recommended_after_sec,
        "escalation_rule": (
            "If apnea persists after action/recheck, escalate to critical_event."
        ),
    }

def _safe_float(val) -> Optional[float]:
    if val is None:
        return None
    try:
        f_val = float(val)
        import math
        if math.isnan(f_val) or math.isinf(f_val):
            return None
        return f_val
    except (ValueError, TypeError):
        return None


# ------------------------------------------------------------------
# Live Detection (Camera + PPG)
# ------------------------------------------------------------------

def detect_apnea_live(
    time_since_last_breath_sec: Optional[float] = None,
    max_pause_sec: Optional[float] = None,
    heart_rate: Optional[float] = None,
    spo2: Optional[float] = None,
    mean_rr: Optional[float] = None,
    min_rr: Optional[float] = None,
    max_rr: Optional[float] = None,
    profile: Optional[ThresholdProfile] = None,
    respiration_data_missing: bool = False,
) -> Dict[str, Any]:
    """
    Perform live apnea detection using the current sensor readings.

    This function is called by the sensor writer or system loop every
    time a new sample arrives. It uses the rule-based engine to classify
    the infant's current breathing state.

    The effective pause is max(time_since_last_breath_sec, max_pause_sec).

    Args:
        time_since_last_breath_sec: Growing real-time pause value from camera.
        max_pause_sec: Longest completed pause in the rolling window.
        heart_rate: Current HR from PPG (optional).
        spo2: Current SpO₂ from PPG (optional).
        mean_rr, min_rr, max_rr: Respiratory rate statistics (contextual).
        profile: Active ThresholdProfile (backend.threshold_profiles). If
            None, falls back to apply_apnea_detection_rules' built-in
            clinical_neonatal-equivalent defaults (legacy/test behaviour).
            Production call sites should pass cfg.active_profile.
        respiration_data_missing: True when the camera/respiration source has
            no current data for this cycle (caller fell back to a 0.0 pause
            because there was nothing to measure, not because breathing was
            confirmed normal). Surfaced via data_quality so callers/UI can
            show "respiration data missing" instead of implying normal
            breathing — it does NOT change the rule classification itself.

    Returns:
        Detection result dictionary with classification and clinical context.
    """
    # Sanitize all inputs to protect against None, NaN, inf, or bad strings
    t_pause = _safe_float(time_since_last_breath_sec)
    m_pause = _safe_float(max_pause_sec)
    hr = _safe_float(heart_rate)
    sp = _safe_float(spo2)
    m_rr = _safe_float(mean_rr)
    mn_rr = _safe_float(min_rr)
    mx_rr = _safe_float(max_rr)

    # Compute effective pause safely
    if t_pause is not None and m_pause is not None:
        effective_pause = max(t_pause, m_pause)
    elif t_pause is not None:
        effective_pause = t_pause
    elif m_pause is not None:
        effective_pause = m_pause
    else:
        effective_pause = 0.0

    result = apply_apnea_detection_rules(
        max_pause_sec=effective_pause,
        min_hr=hr,
        brady_min_hr=hr,
        min_spo2=sp,
        mean_rr=m_rr,
        min_rr=mn_rr,
        max_rr=mx_rr,
        mean_hr=hr,
        mean_spo2=sp,
        **_profile_kwargs(profile),
    )

    result["detection_method"] = "rule_based_live"
    result["timestamp"] = datetime.now(timezone.utc).isoformat()
    result["live_pause_sec"] = t_pause
    result["window_max_pause_sec"] = m_pause
    result["threshold_profile"] = profile.name if profile is not None else "clinical_neonatal"
    result["data_quality"] = {
        "has_heart_rate": hr is not None,
        "has_spo2": sp is not None,
        "has_respiration_rate": m_rr is not None,
        "pause_source": (
            "missing" if respiration_data_missing
            else "live" if (t_pause is not None and t_pause > 0)
            else "window"
        ),
        "respiration_data_missing": respiration_data_missing,
    }

    return result

# ------------------------------------------------------------------
# Historical Detection (InfluxDB Window Query)
# ------------------------------------------------------------------

def detect_apnea_from_window(
    patient_id: str,
    window_minutes: float = 0.15, 
    profile: Optional[ThresholdProfile] = None,
) -> Dict[str, Any]:
    """
    Run apnea detection on historical InfluxDB data for a patient.

    Queries the last `window_minutes` of:
      - camera_respiration (primary respiratory source)
      - sensor_data / physiological_vitals (HR, SpO2, temp)

    Camera data is the authoritative source for pause/respiration features.
    If camera data is absent, the result includes a warning and detection
    accuracy is limited to HR/SpO2 based rules only.

    Args:
        patient_id: The patient identifier.
        window_minutes: Detection window duration in minutes (default 1.0).
        profile: Active ThresholdProfile. If None, falls back to
            apply_apnea_detection_rules' built-in clinical_neonatal-
            equivalent defaults (legacy/test behaviour).

    Returns:
        Detection result dictionary.
    """
    try:
        from backend.db import influx_client
        from backend.ml import feature_extraction

        window_ceil = math.ceil(window_minutes)

        # 1. Camera respiration (primary respiratory source)
        camera_points = influx_client.query_camera_respiration_window(
            patient_id, window_ceil
        )

        # 2. Vital signs (HR, SpO2, temp)
        vital_points = influx_client.query_sensor_window(
            patient_id, window_ceil
        )

        # 3. Extract camera respiratory features
        camera_data_available = len(camera_points) > 0
        if camera_data_available:
            resp_features = feature_extraction.extract_camera_respiratory_features_for_detection(
                camera_points
            )
        else:
            resp_features = {}

        # 4. Extract vital features (HR, SpO2)
        vital_features = feature_extraction.extract_apnea_features(vital_points)

        # 5. Determine effective pause from camera
        if camera_data_available:
            max_pause_sec = max(
                resp_features.get("time_since_last_breath_sec", 0.0) or 0.0,
                resp_features.get("max_pause_sec", 0.0) or 0.0,
            )
        else:
            # No camera data — cannot detect respiratory pauses
            max_pause_sec = 0.0

        result = apply_apnea_detection_rules(
            max_pause_sec=max_pause_sec,
            min_hr=vital_features.get("min_hr"),
            brady_min_hr=vital_features.get("brady_min_hr"),
            min_spo2=vital_features.get("min_spo2"),
            mean_rr=resp_features.get("mean_rr") if camera_data_available else vital_features.get("mean_rr"),
            min_rr=resp_features.get("min_rr") if camera_data_available else vital_features.get("min_rr"),
            max_rr=resp_features.get("max_rr") if camera_data_available else vital_features.get("max_rr"),
            mean_hr=vital_features.get("mean_hr"),
            mean_spo2=vital_features.get("mean_spo2"),
            **_profile_kwargs(profile),
        )

        result["success"] = True
        result["patient_id"] = patient_id
        result["detection_method"] = "rule_based_window"
        result["timestamp"] = datetime.now(timezone.utc).isoformat()
        result["detection_window_minutes"] = window_minutes
        result["camera_data_available"] = camera_data_available
        result["threshold_profile"] = profile.name if profile is not None else "clinical_neonatal"

        if not camera_data_available:
            result["warnings"] = result.get("warnings", []) + [
                "camera_respiration_missing: Pause-based detection unavailable. "
                "Only HR/SpO2 rules are active. Ensure camera_respiration_service is running."
            ]

        return result

    except Exception as e:
        logger.error(f"[APNEA-DETECTION] Window detection error: {e}", exc_info=True)
        return {
            "success": False,
            "patient_id": patient_id,
            "error": f"Detection error: {str(e)}",
            "detection_method": "rule_based_window",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
