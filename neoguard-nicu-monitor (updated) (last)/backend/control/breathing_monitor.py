"""
NeoGuard Real-Time Breathing Monitor & Confirmed Apnea Detector
==============================================================

Implements rule-based active event detection (v3 rules) using a rolling
window of clinical data. It handles motion artifacts caused by the bed
vibrator to prevent false positive apnea alarms, while still validating
PPG heart rate and SpO2 vitals.
"""

import logging
from typing import Optional, List, Dict, Any
from backend.neoguard_config import NeoGuardConfig

logger = logging.getLogger(__name__)


class BreathingMonitor:
    """
    Monitors infant respiration signals and PPG vitals in real-time.
    Manages a rolling window buffer of the last 60 seconds of samples.
    """

    def __init__(self, config: NeoGuardConfig, window_size_sec: float = 60.0):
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

        hrs = [s["heart_rate"] for s in self._buffer if s["heart_rate"] is not None]
        sp_v = [s["spo2"] for s in self._buffer if s["spo2"] is not None]

        min_hr = min(hrs) if hrs else None
        min_spo2 = min(sp_v) if sp_v else None

        # Clinical rules
        t_warning_pause = max_pause_sec >= 10
        t_confirmed_apnea = max_pause_sec >= 20
        t_critical_long_pause = max_pause_sec >= 30

        t_bradycardia = min_hr is not None and min_hr < 100
        t_moderate_bradycardia = min_hr is not None and min_hr < 80
        t_severe_bradycardia = min_hr is not None and min_hr < 60

        t_desaturation = min_spo2 is not None and min_spo2 < 88
        t_high_desaturation = min_spo2 is not None and min_spo2 < 85
        t_critical_desaturation = min_spo2 is not None and min_spo2 < 80

        t_short_pause_abh = 10 <= max_pause_sec < 20 and (t_bradycardia or t_desaturation)

        # Classification logic (Step 1 -> Step 5 priority)
        reasons: List[str] = []
        warning_type: List[str] = []

        is_critical = t_critical_long_pause or t_severe_bradycardia or t_critical_desaturation
        is_apnea = t_confirmed_apnea or t_short_pause_abh

        if is_critical:
            detection_class = "critical_event"
            severity = "Critical"
            recommended_action = "CRITICAL ALERT: Immediate clinical response required."
            requires_recheck = True
            recheck_recommended_after_sec = 10

            if t_critical_long_pause:
                reasons.append(f"Critical long pause: pause {max_pause_sec:.1f} sec (>=30 sec)")
            if t_severe_bradycardia:
                reasons.append(f"Critical bradycardia: HR {min_hr:.1f} bpm (<60 bpm)")
            if t_critical_desaturation:
                reasons.append(f"Critical desaturation: SpO2 {min_spo2:.1f}% (<80%)")

        elif is_apnea:
            detection_class = "apnea_event"
            severity = "High"
            recommended_action = "Trigger apnea alert/action and recheck after intervention."
            requires_recheck = True
            recheck_recommended_after_sec = 10

            if t_confirmed_apnea:
                reasons.append(f"Confirmed apnea: breathing pause {max_pause_sec:.1f} sec (>=20 sec)")
            elif t_short_pause_abh:
                abh_triggers = []
                if t_bradycardia:
                    abh_triggers.append(f"HR {min_hr:.1f} bpm (<100 bpm)")
                if t_desaturation:
                    abh_triggers.append(f"SpO2 {min_spo2:.1f}% (<88%)")
                reasons.append(
                    f"Short pause ABH detected: pause {max_pause_sec:.1f} sec with {' and '.join(abh_triggers)}"
                )

        elif t_warning_pause:
            detection_class = "warning_pause"
            severity = "Warning"
            recommended_action = (
                "Warning pause detected. Continue close monitoring and recheck breathing pattern."
            )
            requires_recheck = True
            recheck_recommended_after_sec = 15
            reasons.append(f"Warning pause detected: pause {max_pause_sec:.1f} sec (>=10 sec)")

        elif t_bradycardia or t_desaturation:
            detection_class = "cardiorespiratory_warning"
            severity = "Warning"
            recommended_action = (
                "Cardiorespiratory warning detected. Review HR/SpO2 and continue close monitoring."
            )
            requires_recheck = True
            recheck_recommended_after_sec = 15

            if t_bradycardia:
                warning_type.append("bradycardia")
                reasons.append(f"Bradycardia warning: HR {min_hr:.1f} bpm (<100 bpm)")
            if t_desaturation:
                warning_type.append("desaturation")
                reasons.append(f"Desaturation warning: SpO2 {min_spo2:.1f}% (<88%)")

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
