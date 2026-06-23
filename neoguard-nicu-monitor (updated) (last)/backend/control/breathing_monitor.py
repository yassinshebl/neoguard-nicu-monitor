"""
NeoGuard Real-Time Breathing Monitor & Confirmed Apnea Detector
==============================================================

Implements rule-based active event detection using a rolling window of
camera-derived breathing data. It handles motion artifacts caused by the bed
vibrator to prevent false positive apnea alarms.

CAMERA-ONLY: apnea is classified solely from the breathing pause. PPG heart
rate and SpO2 are tracked for display/storage but are NOT used to classify
apnea (bradycardia / desaturation / ABH rules removed).
"""

import logging
from typing import Optional, List, Dict, Any
from backend.neoguard_config import NeoGuardConfig

logger = logging.getLogger(__name__)


class BreathingMonitor:
    """
    Monitors infant respiration signals and PPG vitals in real-time.
    Manages a rolling window buffer of the last 4 seconds of samples.
    """

    def __init__(self, config: NeoGuardConfig, window_size_sec: float = 4.0):
        self._cfg = config
        self._window_size_sec = window_size_sec
        self._buffer: List[Dict[str, Any]] = []
        self._last_vibrator_on_time: Optional[float] = None

    def process_sample(
        self,
        timestamp: float,
        time_since_last_breath_sec: Optional[float],
        heart_rate: Optional[float],
        spo2: Optional[float],
        vibrator_is_on: bool,
    ) -> Dict[str, Any]:
        """
        Processes a single live sample, updates the rolling window buffer,
        and returns the active clinical status of the baby.

        Args:
            timestamp: The sample timestamp (float seconds).
            time_since_last_breath_sec: Respiration pause duration from sensor.
            heart_rate: Current heart rate in bpm.
            spo2: Current SpO2 percentage.
            vibrator_is_on: Whether the mattress vibrator is currently active.
        """
        # Track vibrator activity time
        if vibrator_is_on:
            self._last_vibrator_on_time = timestamp

        # Determine if the camera respiration signal is reliable.
        # After vibrator is on, the mattress movement can cause marker
        # motion artifacts; wait RESPIRATION_SETTLING_DELAY_SEC before trusting again.
        is_settling = False
        if self._last_vibrator_on_time is not None:
            time_since_vibrator = timestamp - self._last_vibrator_on_time
            if 0 <= time_since_vibrator < self._cfg.RESPIRATION_SETTLING_DELAY_SEC:
                is_settling = True

        respiration_signal_reliable = not (vibrator_is_on or is_settling)
        motion_artifact_present = not respiration_signal_reliable

        # Append current sample to buffer
        self._buffer.append({
            "timestamp": timestamp,
            "heart_rate": heart_rate,
            "spo2": spo2,
            "time_since_last_breath_sec": time_since_last_breath_sec,
            "respiration_signal_reliable": respiration_signal_reliable,
        })

        # Remove samples older than window size
        limit = timestamp - self._window_size_sec
        self._buffer = [s for s in self._buffer if s["timestamp"] >= limit]

        # Extract values for threshold checks
        reliable_pauses = [
            s["time_since_last_breath_sec"]
            for s in self._buffer
            if s["respiration_signal_reliable"] and s["time_since_last_breath_sec"] is not None
        ]

        current_pause = (
            time_since_last_breath_sec
            if (respiration_signal_reliable and time_since_last_breath_sec is not None)
            else 0.0
        )

        all_pauses = reliable_pauses + [current_pause]
        max_pause_sec = max(all_pauses) if all_pauses else 0.0

        # HR/SpO2 are tracked for display/storage only — CAMERA-ONLY detection
        # does NOT use them to classify apnea.
        hrs = [s["heart_rate"] for s in self._buffer if s["heart_rate"] is not None]
        sp_v = [s["spo2"] for s in self._buffer if s["spo2"] is not None]

        min_hr = min(hrs) if hrs else None
        min_spo2 = min(sp_v) if sp_v else None

        # Clinical rules — CAMERA-ONLY (pause based). Bradycardia/desaturation
        # and the short-pause ABH combo have been removed; apnea is classified
        # solely from the breathing pause.
        t_warning_pause = max_pause_sec >= 10
        t_confirmed_apnea = max_pause_sec >= 20
        t_critical_long_pause = max_pause_sec >= 30

        # Classification logic (pause-only priority)
        reasons: List[str] = []

        is_critical = t_critical_long_pause
        is_apnea = t_confirmed_apnea

        if is_critical:
            detection_class = "critical_event"
            severity = "Critical"
            recommended_action = "CRITICAL ALERT: Immediate clinical response required."
            requires_recheck = True
            recheck_recommended_after_sec = 10
            reasons.append(f"Critical long pause: pause {max_pause_sec:.1f} sec (>=30 sec)")

        elif is_apnea:
            detection_class = "apnea_event"
            severity = "High"
            recommended_action = "Trigger apnea alert/action and recheck after intervention."
            requires_recheck = True
            recheck_recommended_after_sec = 10
            reasons.append(f"Confirmed apnea: breathing pause {max_pause_sec:.1f} sec (>=20 sec)")

        elif t_warning_pause:
            detection_class = "warning_pause"
            severity = "Warning"
            recommended_action = (
                "Warning pause detected. Continue close monitoring and recheck breathing pattern."
            )
            requires_recheck = True
            recheck_recommended_after_sec = 15
            reasons.append(f"Warning pause detected: pause {max_pause_sec:.1f} sec (>=10 sec)")

        else:
            detection_class = "no_apnea"
            severity = "Normal"
            recommended_action = "Continue routine monitoring."
            requires_recheck = False
            recheck_recommended_after_sec = None
            reasons.append("Continue routine monitoring.")

        # Event trigger boolean indicators
        confirmed_apnea_bool = is_critical or is_apnea

        return {
            "detection_class": detection_class,
            "severity": severity,
            "warning_pause": t_warning_pause,
            "confirmed_apnea": confirmed_apnea_bool,
            "critical_event": is_critical,
            # Camera-only: HR/SpO2 cardiorespiratory warnings are not produced.
            "cardiorespiratory_warning": False,
            "warning_type": [],
            "reasons": reasons,
            "thresholds_triggered": {
                "warning_pause": t_warning_pause,
                "confirmed_apnea": t_confirmed_apnea,
                "critical_long_pause": t_critical_long_pause,
            },
            "key_values": {
                "max_pause_sec": max_pause_sec,
                "min_hr": min_hr,
                "min_spo2": min_spo2,
            },
            "recommended_action": recommended_action,
            "requires_recheck": requires_recheck,
            "recheck_recommended_after_sec": recheck_recommended_after_sec,
            "escalation_rule": "If apnea persists after action/recheck, escalate to critical_event.",
            "respiration_signal_reliable": respiration_signal_reliable,
            "motion_artifact_present": motion_artifact_present,
        }
