"""
Tests for NeoGuard Central Configuration
=========================================
Validates that configuration loads correctly, validates thresholds,
and respects environment variable overrides.
"""

import os
import pytest


class TestNeoGuardConfigDefaults:
    """Test that default values are loaded correctly."""

    def test_simulation_mode_defaults_true(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.SIMULATION_MODE is True

    def test_gpio_disabled_by_default(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.GPIO_ENABLED is False

    def test_prevention_enabled_by_default(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.PREVENTION_ENABLED is True

    def test_prevention_session_duration(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.PREVENTION_SESSION_DURATION_SEC == 600

    def test_vibration_on_off_defaults(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.VIBRATION_ON_SEC == 20
        assert cfg.VIBRATION_OFF_SEC == 20

    def test_vibration_cycle_property(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.vibration_cycle_sec == 40  # 20 + 20

    def test_cooldown_defaults(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.PREVENTION_COOLDOWN_SEC == 300

    def test_apnea_thresholds(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.APNEA_MEDIUM_RISK_THRESHOLD == 0.30
        assert cfg.APNEA_HIGH_RISK_THRESHOLD == 0.70
        assert cfg.APNEA_MEDIUM_RISK_THRESHOLD < cfg.APNEA_HIGH_RISK_THRESHOLD

    def test_confirmed_apnea_defaults(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.CONFIRMED_APNEA_ABSENCE_SEC == 20
        assert cfg.RESPIRATION_SETTLING_DELAY_SEC == 2

    def test_thermal_thresholds_ordered(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.LOW_TEMP_WARNING_C < cfg.HEATER_ON_BELOW_C
        assert cfg.HEATER_ON_BELOW_C < cfg.HEATER_OFF_ABOVE_C
        assert cfg.HEATER_OFF_ABOVE_C < cfg.HIGH_TEMP_WARNING_C
        assert cfg.HIGH_TEMP_WARNING_C < cfg.CRITICAL_HIGH_TEMP_C

    def test_thermal_default_values(self, monkeypatch):
        """
        Thermal defaults are neonatal-incubator values under the
        clinical_neonatal profile. THRESHOLD_PROFILE defaults to
        bench_23yo_servo (see test_threshold_profiles.py), which uses room-
        temperature bench values instead — set the profile explicitly here
        since this test is about the clinical incubator scenario.
        """
        monkeypatch.setenv("THRESHOLD_PROFILE", "clinical_neonatal")
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.TARGET_AIR_TEMP_C == 36.5
        assert cfg.HEATER_ON_BELOW_C == 36.2
        assert cfg.HEATER_OFF_ABOVE_C == 36.7
        assert cfg.HIGH_TEMP_WARNING_C == 37.5
        assert cfg.CRITICAL_HIGH_TEMP_C == 38.0
        assert cfg.LOW_TEMP_WARNING_C == 35.5
        assert cfg.FAN_POST_HEATER_RUN_SEC == 30

    def test_humidity_defaults(self, monkeypatch):
        """See test_thermal_default_values — clinical_neonatal profile values."""
        monkeypatch.setenv("THRESHOLD_PROFILE", "clinical_neonatal")
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.HUMIDITY_LOW_THRESHOLD == 40.0
        assert cfg.HUMIDITY_HIGH_THRESHOLD == 70.0

    def test_sepsis_thresholds(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.SEPSIS_MEDIUM_THRESHOLD_PCT == 30.0
        assert cfg.SEPSIS_HIGH_THRESHOLD_PCT == 60.0

    def test_gpio_pin_defaults(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.GPIO_PIN_HEATER == 12
        assert cfg.GPIO_PIN_FAN == 17
        assert cfg.GPIO_PIN_HUMIDIFIER == 27
        assert cfg.GPIO_PIN_BUZZER == 23
        assert cfg.GPIO_PIN_SVS_ENABLE == 15
        assert cfg.GPIO_PIN_TERMINATION_ENABLE == 22


class TestNeoGuardConfigValidation:
    """Test the validate() method catches inconsistencies."""

    def test_valid_defaults_produce_no_warnings(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        warnings = cfg.validate()
        assert warnings == [], f"Unexpected warnings: {warnings}"

    def test_invalid_heater_hysteresis(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        cfg.HEATER_ON_BELOW_C = 37.0
        cfg.HEATER_OFF_ABOVE_C = 36.5  # Invalid: ON >= OFF
        warnings = cfg.validate()
        assert any("HEATER_ON_BELOW_C" in w for w in warnings)

    def test_invalid_apnea_thresholds(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        cfg.APNEA_MEDIUM_RISK_THRESHOLD = 0.80
        cfg.APNEA_HIGH_RISK_THRESHOLD = 0.50  # Invalid: MEDIUM >= HIGH
        warnings = cfg.validate()
        assert any("APNEA_MEDIUM_RISK_THRESHOLD" in w for w in warnings)

    def test_invalid_humidity_thresholds(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        cfg.HUMIDITY_LOW_THRESHOLD = 80.0
        cfg.HUMIDITY_HIGH_THRESHOLD = 40.0  # Invalid: LOW >= HIGH
        warnings = cfg.validate()
        assert any("HUMIDITY_LOW_THRESHOLD" in w for w in warnings)

    def test_zero_vibration_duration(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        cfg.VIBRATION_ON_SEC = 0  # Invalid
        warnings = cfg.validate()
        assert any("VIBRATION_ON_SEC" in w for w in warnings)

    def test_zero_prevention_duration(self):
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        cfg.PREVENTION_SESSION_DURATION_SEC = 0  # Invalid
        warnings = cfg.validate()
        assert any("PREVENTION_SESSION_DURATION_SEC" in w for w in warnings)


class TestNeoGuardConfigEnvOverrides:
    """Test that environment variables override defaults."""

    def test_simulation_mode_env_override(self, monkeypatch):
        monkeypatch.setenv("SIMULATION_MODE", "false")
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.SIMULATION_MODE is False

    def test_gpio_enabled_env_override(self, monkeypatch):
        monkeypatch.setenv("GPIO_ENABLED", "true")
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.GPIO_ENABLED is True

    def test_prevention_duration_env_override(self, monkeypatch):
        monkeypatch.setenv("PREVENTION_SESSION_DURATION_SEC", "120")
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.PREVENTION_SESSION_DURATION_SEC == 120

    def test_float_env_override(self, monkeypatch):
        monkeypatch.setenv("APNEA_MEDIUM_RISK_THRESHOLD", "0.45")
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.APNEA_MEDIUM_RISK_THRESHOLD == 0.45

    def test_invalid_float_env_uses_default(self, monkeypatch):
        monkeypatch.setenv("TARGET_AIR_TEMP_C", "not_a_number")
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.TARGET_AIR_TEMP_C == 36.5  # Falls back to default

    def test_invalid_int_env_uses_default(self, monkeypatch):
        monkeypatch.setenv("VIBRATION_ON_SEC", "abc")
        from backend.neoguard_config import NeoGuardConfig
        cfg = NeoGuardConfig()
        assert cfg.VIBRATION_ON_SEC == 20  # Falls back to default


class TestModuleSingleton:
    """Test that the module-level singleton loads correctly."""

    def test_singleton_exists(self):
        from backend.neoguard_config import cfg
        assert cfg is not None
        assert cfg.SIMULATION_MODE is True
        assert cfg.PREVENTION_ENABLED is True
