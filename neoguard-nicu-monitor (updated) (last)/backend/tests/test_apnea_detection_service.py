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

    # ----- Step 4: cardiorespiratory_warning -----
    def test_cr_warning_bradycardia_only(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=90.0, min_spo2=95.0
        )
        assert result["detection_class"] == "cardiorespiratory_warning"
        assert result["severity"] == "Warning"
        assert "bradycardia" in result["warning_type"]
        assert result["confirmed_apnea"] is False

    def test_cr_warning_desaturation_only(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=120.0, min_spo2=85.0
        )
        assert result["detection_class"] == "cardiorespiratory_warning"
        assert "desaturation" in result["warning_type"]

    def test_cr_warning_both_hr_and_spo2(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=90.0, min_spo2=85.0
        )
        assert result["detection_class"] == "cardiorespiratory_warning"
        assert "bradycardia" in result["warning_type"]
        assert "desaturation" in result["warning_type"]
        assert len(result["reasons"]) == 2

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

    def test_apnea_event_short_pause_abh_brady(self):
        """10-20s pause + bradycardia = ABH apnea event."""
        result = apply_apnea_detection_rules(
            max_pause_sec=15.0, min_hr=92.0, min_spo2=95.0
        )
        assert result["detection_class"] == "apnea_event"
        assert result["thresholds_triggered"]["short_pause_abh"] is True
        assert "ABH" in result["reasons"][0]

    def test_apnea_event_short_pause_abh_desat(self):
        """10-20s pause + desaturation = ABH apnea event."""
        result = apply_apnea_detection_rules(
            max_pause_sec=12.0, min_hr=120.0, min_spo2=85.0
        )
        assert result["detection_class"] == "apnea_event"
        assert result["thresholds_triggered"]["short_pause_abh"] is True

    def test_apnea_event_short_pause_abh_both(self):
        """10-20s pause + both brady and desat = ABH."""
        result = apply_apnea_detection_rules(
            max_pause_sec=14.0, min_hr=90.0, min_spo2=86.0
        )
        assert result["detection_class"] == "apnea_event"
        assert "and" in result["reasons"][0]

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

    def test_critical_severe_bradycardia(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=55.0, min_spo2=95.0
        )
        assert result["detection_class"] == "critical_event"
        assert result["thresholds_triggered"]["severe_bradycardia"] is True

    def test_critical_desaturation(self):
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=120.0, min_spo2=78.0
        )
        assert result["detection_class"] == "critical_event"
        assert result["thresholds_triggered"]["critical_desaturation"] is True

    def test_critical_multiple_triggers(self):
        """Multiple critical triggers at once."""
        result = apply_apnea_detection_rules(
            max_pause_sec=35.0, min_hr=50.0, min_spo2=75.0
        )
        assert result["detection_class"] == "critical_event"
        assert len(result["reasons"]) == 3

    # ----- Priority Order -----
    def test_critical_overrides_apnea(self):
        """HR < 60 triggers critical even if pause is only 22s (apnea level)."""
        result = apply_apnea_detection_rules(
            max_pause_sec=22.0, min_hr=55.0, min_spo2=90.0
        )
        assert result["detection_class"] == "critical_event"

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
        result = apply_apnea_detection_rules(
            max_pause_sec=5.0, min_hr=55.0, min_spo2=None
        )
        assert result["detection_class"] == "critical_event"

    def test_all_missing(self):
        result = apply_apnea_detection_rules()
        assert result["detection_class"] == "no_apnea"

    # ----- brady_min_hr vs min_hr -----
    def test_brady_min_hr_lower(self):
        """brady_min_hr < min_hr — should use the lower value."""
        result = apply_apnea_detection_rules(
            max_pause_sec=0.0, min_hr=105.0, brady_min_hr=58.0
        )
        assert result["detection_class"] == "critical_event"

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

    def test_live_with_vitals(self):
        result = detect_apnea_live(
            time_since_last_breath_sec=0.0,
            heart_rate=55.0,
            spo2=78.0,
        )
        assert result["detection_class"] == "critical_event"
