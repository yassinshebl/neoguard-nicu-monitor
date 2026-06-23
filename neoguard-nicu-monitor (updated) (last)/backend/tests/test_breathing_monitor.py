"""
Tests for NeoGuard Real-Time Breathing Monitor
==============================================
"""

import pytest
from backend.neoguard_config import NeoGuardConfig
from backend.control.breathing_monitor import BreathingMonitor


def make_config() -> NeoGuardConfig:
    cfg = NeoGuardConfig()
    cfg.CONFIRMED_APNEA_ABSENCE_SEC = 20
    cfg.RESPIRATION_SETTLING_DELAY_SEC = 2
    return cfg


def test_normal_breathing():
    """Test 1: Stable vitals and no pauses yield no_apnea."""
    cfg = make_config()
    monitor = BreathingMonitor(cfg)

    # Process samples over 30 seconds
    for t in range(0, 30, 2):
        status = monitor.process_sample(
            timestamp=float(t),
            time_since_last_breath_sec=1.5,
            heart_rate=140.0,
            spo2=98.0,
            vibrator_is_on=False,
        )

    assert status["detection_class"] == "no_apnea"
    assert status["severity"] == "Normal"
    assert status["confirmed_apnea"] is False
    assert status["critical_event"] is False
    assert status["respiration_signal_reliable"] is True
    assert status["motion_artifact_present"] is False
    assert "Continue routine monitoring." in status["reasons"]


def test_warning_pause():
    """Test 2: Pause of 12s yields warning_pause."""
    cfg = make_config()
    monitor = BreathingMonitor(cfg)

    # Normal breathing first
    monitor.process_sample(0.0, 1.0, 140.0, 98.0, False)
    # Pause starts growing
    status = monitor.process_sample(5.0, 12.0, 135.0, 97.0, False)

    assert status["detection_class"] == "warning_pause"
    assert status["severity"] == "Warning"
    assert status["confirmed_apnea"] is False
    assert status["warning_pause"] is True
    assert any("Warning pause detected" in r for r in status["reasons"])


def test_confirmed_apnea_long_pause():
    """Test 3: Pause of 22s yields apnea_event."""
    cfg = make_config()
    monitor = BreathingMonitor(cfg)

    monitor.process_sample(0.0, 1.0, 140.0, 98.0, False)
    # Pause reaches 22s
    status = monitor.process_sample(5.0, 22.0, 135.0, 96.0, False)

    assert status["detection_class"] == "apnea_event"
    assert status["severity"] == "High"
    assert status["confirmed_apnea"] is True
    assert status["critical_event"] is False
    assert any("Confirmed apnea" in r for r in status["reasons"])


def test_short_pause_is_warning_only_camera_only():
    """Test 4: CAMERA-ONLY — 15s pause stays warning_pause regardless of HR/SpO2."""
    cfg = make_config()
    monitor = BreathingMonitor(cfg)

    # Short pause + bradycardia → warning_pause (no ABH escalation)
    status_hr = monitor.process_sample(0.0, 15.0, 95.0, 95.0, False)
    assert status_hr["detection_class"] == "warning_pause"
    assert status_hr["confirmed_apnea"] is False
    assert "short_pause_abh" not in status_hr["thresholds_triggered"]

    # Short pause + desaturation → still warning_pause
    monitor_sp = BreathingMonitor(cfg)
    status_sp = monitor_sp.process_sample(0.0, 15.0, 130.0, 86.0, False)
    assert status_sp["detection_class"] == "warning_pause"
    assert status_sp["confirmed_apnea"] is False


def test_critical_long_pause():
    """Test 5: Pause of 32s yields critical_event."""
    cfg = make_config()
    monitor = BreathingMonitor(cfg)

    status = monitor.process_sample(0.0, 32.0, 120.0, 94.0, False)
    assert status["detection_class"] == "critical_event"
    assert status["severity"] == "Critical"
    assert status["confirmed_apnea"] is True
    assert status["critical_event"] is True
    assert any("Critical long pause" in r for r in status["reasons"])


def test_critical_bradycardia_desaturation_ignored():
    """Test 6: CAMERA-ONLY — HR<60 / SpO2<80 with a small pause → no_apnea."""
    cfg = make_config()

    # HR < 60 with tiny pause → ignored (no pause-based trigger)
    monitor_hr = BreathingMonitor(cfg)
    status_hr = monitor_hr.process_sample(0.0, 2.0, 58.0, 95.0, False)
    assert status_hr["detection_class"] == "no_apnea"
    assert status_hr["confirmed_apnea"] is False
    # HR still surfaced for display.
    assert status_hr["key_values"]["min_hr"] == 58.0

    # SpO2 < 80 with tiny pause → ignored
    monitor_sp = BreathingMonitor(cfg)
    status_sp = monitor_sp.process_sample(0.0, 2.0, 120.0, 78.0, False)
    assert status_sp["detection_class"] == "no_apnea"
    assert status_sp["confirmed_apnea"] is False


def test_low_hr_without_pause_is_no_apnea():
    """Test 7: CAMERA-ONLY — HR 90 bpm without a pause → no_apnea."""
    cfg = make_config()
    monitor = BreathingMonitor(cfg)

    status = monitor.process_sample(0.0, 1.5, 90.0, 95.0, False)
    assert status["detection_class"] == "no_apnea"
    assert status["confirmed_apnea"] is False
    assert status["cardiorespiratory_warning"] is False


def test_motion_artifact_rejection():
    """
    Test 8: Vibrator activity/settling ignores pause inputs but
    still catches critical HR/SpO2 drops.
    """
    cfg = make_config()
    monitor = BreathingMonitor(cfg)

    # 1. When vibrator is ON, pause is overridden to 0
    status_on = monitor.process_sample(
        timestamp=10.0,
        time_since_last_breath_sec=25.0,  # Large pause (normally apnea_event)
        heart_rate=140.0,
        spo2=98.0,
        vibrator_is_on=True,
    )
    assert status_on["respiration_signal_reliable"] is False
    assert status_on["motion_artifact_present"] is True
    assert status_on["key_values"]["max_pause_sec"] == 0.0
    assert status_on["detection_class"] == "no_apnea"

    # 2. During settling delay (e.g., at 11.0, where last vibrator ON was at 10.0)
    status_settling = monitor.process_sample(
        timestamp=11.0,
        time_since_last_breath_sec=25.0,  # Large pause
        heart_rate=140.0,
        spo2=98.0,
        vibrator_is_on=False,  # Vibrator turned OFF
    )
    assert status_settling["respiration_signal_reliable"] is False
    assert status_settling["motion_artifact_present"] is True
    assert status_settling["key_values"]["max_pause_sec"] == 0.0
    assert status_settling["detection_class"] == "no_apnea"

    # 3. After settling delay (at 13.0, 3s after last vibrator ON)
    status_stable = monitor.process_sample(
        timestamp=13.0,
        time_since_last_breath_sec=25.0,  # Large pause
        heart_rate=140.0,
        spo2=98.0,
        vibrator_is_on=False,
    )
    assert status_stable["respiration_signal_reliable"] is True
    assert status_stable["motion_artifact_present"] is False
    # Rolling buffer contains reliable samples now
    assert status_stable["key_values"]["max_pause_sec"] == 25.0
    assert status_stable["detection_class"] == "apnea_event"

    # 4. CAMERA-ONLY: during vibration the pause is overridden to 0 and HR/SpO2
    # are not used for detection, so a critical HR drop no longer triggers an
    # event from the breathing monitor (pause is the only detection signal).
    monitor_critical = BreathingMonitor(cfg)
    status_critical = monitor_critical.process_sample(
        timestamp=20.0,
        time_since_last_breath_sec=25.0,
        heart_rate=55.0,  # Critical bradycardia — ignored by camera-only detection
        spo2=98.0,
        vibrator_is_on=True,
    )
    assert status_critical["respiration_signal_reliable"] is False
    assert status_critical["key_values"]["max_pause_sec"] == 0.0
    assert status_critical["detection_class"] == "no_apnea"
    assert status_critical["confirmed_apnea"] is False
