"""
Tests for the central threshold-profile resolver
==================================================
"""

import pytest
from backend.threshold_profiles import (
    resolve_profile_name,
    get_profile,
    BENCH_23YO_SERVO,
    CLINICAL_NEONATAL,
    DEFAULT_PROFILE,
    VALID_PROFILES,
)
from backend.neoguard_config import NeoGuardConfig
from backend.ml.apnea_detection_service import detect_apnea_live


class TestResolveProfileName:
    def test_missing_defaults_silently(self):
        assert resolve_profile_name(None) == DEFAULT_PROFILE
        assert resolve_profile_name("") == DEFAULT_PROFILE

    def test_valid_passthrough(self):
        assert resolve_profile_name("clinical_neonatal") == "clinical_neonatal"
        assert resolve_profile_name("bench_23yo_servo") == "bench_23yo_servo"

    def test_invalid_falls_back_with_warning(self, caplog):
        import logging
        with caplog.at_level(logging.WARNING):
            result = resolve_profile_name("not_a_real_profile")
        assert result == DEFAULT_PROFILE
        assert any("Invalid THRESHOLD_PROFILE" in r.message for r in caplog.records)

    def test_clinical_neonatal_never_removed(self):
        assert "clinical_neonatal" in VALID_PROFILES
        assert get_profile("clinical_neonatal") is CLINICAL_NEONATAL


class TestGetProfile:
    def test_bench_is_not_clinical_grade(self):
        assert BENCH_23YO_SERVO.clinical_grade is False

    def test_clinical_is_clinical_grade(self):
        assert CLINICAL_NEONATAL.clinical_grade is True

    def test_pause_thresholds_identical_across_profiles(self):
        assert BENCH_23YO_SERVO.pause_warning_sec == CLINICAL_NEONATAL.pause_warning_sec
        assert BENCH_23YO_SERVO.pause_confirmed_sec == CLINICAL_NEONATAL.pause_confirmed_sec
        assert BENCH_23YO_SERVO.pause_critical_sec == CLINICAL_NEONATAL.pause_critical_sec

    def test_thermal_thresholds_differ_across_profiles(self):
        # Camera-only detection removed HR/SpO2 from profiles; thermal/humidity
        # are now what distinguishes a bench rig (~23 °C) from a neonate (~36.5 °C).
        assert BENCH_23YO_SERVO.target_air_temp_c != CLINICAL_NEONATAL.target_air_temp_c
        assert BENCH_23YO_SERVO.humidity_low_threshold != CLINICAL_NEONATAL.humidity_low_threshold

    def test_profiles_have_no_hr_spo2_thresholds(self):
        # HR/SpO2 thresholds were removed — detection is camera/pause-only.
        assert not hasattr(BENCH_23YO_SERVO, "hr_bradycardia")
        assert not hasattr(BENCH_23YO_SERVO, "spo2_desaturation")


class TestNeoGuardConfigIntegration:
    def test_default_profile_is_bench(self, monkeypatch):
        monkeypatch.delenv("THRESHOLD_PROFILE", raising=False)
        cfg = NeoGuardConfig()
        assert cfg.THRESHOLD_PROFILE == "bench_23yo_servo"
        assert cfg.active_profile is BENCH_23YO_SERVO

    def test_scenario_testing_defaults_true(self, monkeypatch):
        monkeypatch.delenv("ENABLE_SCENARIO_TESTING", raising=False)
        cfg = NeoGuardConfig()
        assert cfg.ENABLE_SCENARIO_TESTING is True

    def test_explicit_clinical_profile(self, monkeypatch):
        monkeypatch.setenv("THRESHOLD_PROFILE", "clinical_neonatal")
        cfg = NeoGuardConfig()
        assert cfg.THRESHOLD_PROFILE == "clinical_neonatal"
        assert cfg.active_profile is CLINICAL_NEONATAL

    def test_invalid_profile_falls_back(self, monkeypatch):
        monkeypatch.setenv("THRESHOLD_PROFILE", "garbage_value")
        cfg = NeoGuardConfig()
        assert cfg.THRESHOLD_PROFILE == "bench_23yo_servo"

    def test_thermal_fields_follow_active_profile_by_default(self, monkeypatch):
        monkeypatch.delenv("THRESHOLD_PROFILE", raising=False)
        monkeypatch.delenv("TARGET_AIR_TEMP_C", raising=False)
        cfg = NeoGuardConfig()
        assert cfg.TARGET_AIR_TEMP_C == BENCH_23YO_SERVO.target_air_temp_c

    def test_explicit_env_overrides_profile(self, monkeypatch):
        monkeypatch.setenv("THRESHOLD_PROFILE", "clinical_neonatal")
        monkeypatch.setenv("HEATER_ON_BELOW_C", "99.0")
        cfg = NeoGuardConfig()
        assert cfg.HEATER_ON_BELOW_C == 99.0


class TestDetectApneaLiveWithProfile:
    """Confirms the false-positive scenario this feature was built to fix."""

    def test_hr_never_flags_under_any_profile_camera_only(self):
        """CAMERA-ONLY: HR is not used for detection, so a low HR (58bpm) with no
        breathing pause is no_apnea under BOTH profiles — the HR bradycardia
        threshold difference between profiles no longer affects detection."""
        bench_result = detect_apnea_live(
            time_since_last_breath_sec=0.0, heart_rate=58.0, spo2=97.0,
            profile=BENCH_23YO_SERVO,
        )
        assert bench_result["detection_class"] == "no_apnea"

        clinical_result = detect_apnea_live(
            time_since_last_breath_sec=0.0, heart_rate=58.0, spo2=97.0,
            profile=CLINICAL_NEONATAL,
        )
        assert clinical_result["detection_class"] == "no_apnea"

    def test_profile_name_tagged_on_result(self):
        result = detect_apnea_live(profile=BENCH_23YO_SERVO)
        assert result["threshold_profile"] == "bench_23yo_servo"

    def test_no_profile_uses_legacy_default(self):
        """No profile passed -> profile tag falls back to clinical_neonatal.
        CAMERA-ONLY: HR/SpO2 alone (no pause) never flag, so this is no_apnea."""
        result = detect_apnea_live(heart_rate=55.0, spo2=95.0)
        assert result["detection_class"] == "no_apnea"
        assert result["threshold_profile"] == "clinical_neonatal"
