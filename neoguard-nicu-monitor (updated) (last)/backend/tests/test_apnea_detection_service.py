"""
Tests for the Apnea Detection Service (Rule-Based v3)
=====================================================
"""

import pytest
from backend.ml.apnea_detection_service import (
    apply_apnea_detection_rules,
    detect_apnea_live,
)


class TestApneaDetectionRules:
    """Test the core rule engine classification logic."""

    # ----- Step 5: no_apnea -----
    def test_no_apnea_all_normal(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=140.0, min_spo2=96.0
        )
        assert result["detection_class"] == "no_apnea"
        assert result["severity"] == "Normal"
        assert result["confirmed_apnea"] is False
        assert result["critical_event"] is False

    def test_no_apnea_missing_vitals(self):
        result = apply_apnea_detection_rules(max_pause_sec=5.0)
        assert result["detection_class"] == "no_apnea"

    # ----- CAMERA-ONLY: HR/SpO2 alone never trigger detection -----
    def test_bradycardia_only_ignored(self):
        """Low HR with no pause is ignored — detection is camera-only."""
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=90.0, min_spo2=95.0
        )
        assert result["detection_class"] == "no_apnea"
        assert result["cardiorespiratory_warning"] is False
        assert result["warning_type"] == []
        assert result["confirmed_apnea"] is False

    def test_desaturation_only_ignored(self):
        """Low SpO2 with no pause is ignored — detection is camera-only."""
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=120.0, min_spo2=85.0
        )
        assert result["detection_class"] == "no_apnea"
        assert result["cardiorespiratory_warning"] is False

    def test_low_hr_and_spo2_ignored(self):
        """Both HR and SpO2 abnormal but no pause → still no_apnea."""
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=90.0, min_spo2=85.0
        )
        assert result["detection_class"] == "no_apnea"
        assert result["cardiorespiratory_warning"] is False
        # HR/SpO2 still surfaced for display/storage.
        assert result["key_values"]["min_hr"] == 90.0
        assert result["key_values"]["min_spo2"] == 85.0

    # ----- Step 3: warning_pause -----
    def test_warning_pause_10s(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=10.0, min_hr=120.0, min_spo2=96.0
        )
        assert result["detection_class"] == "warning_pause"
        assert result["severity"] == "Warning"
        assert result["warning_pause"] is True
        assert result["confirmed_apnea"] is False

    def test_warning_pause_15s_no_vitals_issue(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=15.0, min_hr=120.0, min_spo2=95.0
        )
        assert result["detection_class"] == "warning_pause"

    # ----- Step 2: apnea_event -----
    def test_apnea_event_confirmed_20s(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=20.0, min_hr=120.0, min_spo2=95.0
        )
        assert result["detection_class"] == "apnea_event"
        assert result["severity"] == "High"
        assert result["confirmed_apnea"] is True
        assert result["thresholds_triggered"]["confirmed_apnea"] is True

    def test_apnea_event_25s_pause(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=25.0, min_hr=120.0, min_spo2=95.0
        )
        assert result["detection_class"] == "apnea_event"

    def test_short_pause_with_brady_is_warning_only(self):
        """CAMERA-ONLY: 10-20s pause + bradycardia → warning_pause (no ABH)."""
        result = apply_apnea_detection_rules(
            max_pause_sec=15.0, min_hr=92.0, min_spo2=95.0
        )
        assert result["detection_class"] == "warning_pause"
        assert "short_pause_abh" not in result["thresholds_triggered"]

    def test_short_pause_with_desat_is_warning_only(self):
        """CAMERA-ONLY: 10-20s pause + desaturation → warning_pause (no ABH)."""
        result = apply_apnea_detection_rules(
            max_pause_sec=12.0, min_hr=120.0, min_spo2=85.0
        )
        assert result["detection_class"] == "warning_pause"

    def test_short_pause_with_both_is_warning_only(self):
        """CAMERA-ONLY: 10-20s pause + brady + desat → warning_pause."""
        result = apply_apnea_detection_rules(
            max_pause_sec=14.0, min_hr=90.0, min_spo2=86.0
        )
        assert result["detection_class"] == "warning_pause"

    # ----- Step 1: critical_event -----
    def test_critical_long_pause_30s(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=30.0, min_hr=120.0, min_spo2=95.0
        )
        assert result["detection_class"] == "critical_event"
        assert result["severity"] == "Critical"
        assert result["critical_event"] is True
        assert result["confirmed_apnea"] is True
        assert result["thresholds_triggered"]["critical_long_pause"] is True

    def test_severe_bradycardia_ignored(self):
        """CAMERA-ONLY: severe bradycardia with no pause → no_apnea."""
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=55.0, min_spo2=95.0
        )
        assert result["detection_class"] == "no_apnea"

    def test_critical_desaturation_ignored(self):
        """CAMERA-ONLY: critical desaturation with no pause → no_apnea."""
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=120.0, min_spo2=78.0
        )
        assert result["detection_class"] == "no_apnea"

    def test_critical_long_pause_only_reason(self):
        """CAMERA-ONLY: critical is driven solely by the pause (one reason)."""
        result = apply_apnea_detection_rules(
            max_pause_sec=35.0, min_hr=50.0, min_spo2=75.0
        )
        assert result["detection_class"] == "critical_event"
        assert len(result["reasons"]) == 1

    # ----- Priority Order (pause only) -----
    def test_pause_22s_is_apnea_not_critical(self):
        """CAMERA-ONLY: 22s pause → apnea_event; low HR no longer escalates."""
        result = apply_apnea_detection_rules(
            max_pause_sec=22.0, min_hr=55.0, min_spo2=90.0
        )
        assert result["detection_class"] == "apnea_event"

    def test_apnea_overrides_warning_pause(self):
        """20s pause triggers apnea, not just warning."""
        result = apply_apnea_detection_rules(
            max_pause_sec=20.0, min_hr=120.0, min_spo2=95.0
        )
        assert result["detection_class"] == "apnea_event"

    # ----- Missing Value Safety -----
    def test_missing_hr(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=22.0, min_hr=None, min_spo2=95.0
        )
        assert result["detection_class"] == "apnea_event"

    def test_missing_spo2(self):
        """CAMERA-ONLY: short pause + low HR + missing SpO2 → no_apnea."""
        result = apply_apnea_detection_rules(
            max_pause_sec=5.0, min_hr=55.0, min_spo2=None
        )
        assert result["detection_class"] == "no_apnea"

    def test_all_missing(self):
        result = apply_apnea_detection_rules()
        assert result["detection_class"] == "no_apnea"

    # ----- brady_min_hr is contextual only (display/storage) -----
    def test_brady_min_hr_ignored_in_detection(self):
        """CAMERA-ONLY: brady_min_hr no longer escalates; kept in key_values."""
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=105.0, brady_min_hr=58.0
        )
        assert result["detection_class"] == "no_apnea"
        assert result["key_values"]["brady_min_hr"] == 58.0

    # ----- Output Structure -----
    def test_output_has_all_keys(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=15.0, min_hr=92.0, min_spo2=87.0
        )
        assert "detection_class" in result
        assert "severity" in result
        assert "reasons" in result
        assert "thresholds_triggered" in result
        assert "key_values" in result
        assert "recommended_action" in result
        assert "requires_recheck" in result
        assert "escalation_rule" in result

    def test_recheck_for_apnea(self):
        result = apply_apnea_detection_rules(max_pause_sec=20.0)
        assert result["requires_recheck"] is True
        assert result["recheck_recommended_after_sec"] == 10

    def test_no_recheck_for_normal(self):
        result = apply_apnea_detection_rules()
        assert result["requires_recheck"] is False


class TestDetectApneaLive:
    """Test the live detection wrapper."""

    def test_live_uses_max_of_pauses(self):
        """Effective pause is max(time_since_last_breath, max_pause_sec)."""
        result = detect_apnea_live(
            time_since_last_breath_sec=5.0,
            max_pause_sec=22.0,
        )
        assert result["detection_class"] == "apnea_event"

    def test_live_growing_pause(self):
        """time_since_last_breath_sec grows past 20s."""
        result = detect_apnea_live(
            time_since_last_breath_sec=25.0,
            max_pause_sec=5.0,
        )
        assert result["detection_class"] == "apnea_event"

    def test_live_has_method_tag(self):
        result = detect_apnea_live()
        assert result["detection_method"] == "rule_based_live"
        assert "timestamp" in result

    def test_live_with_vitals_only_is_no_apnea(self):
        """CAMERA-ONLY: abnormal HR/SpO2 with no pause → no_apnea."""
        result = detect_apnea_live(
            time_since_last_breath_sec=0.0,
            heart_rate=55.0,
            spo2=78.0,
        )
        assert result["detection_class"] == "no_apnea"
        # HR/SpO2 still surfaced for display.
        assert result["key_values"]["min_hr"] == 55.0
        assert result["key_values"]["min_spo2"] == 78.0
