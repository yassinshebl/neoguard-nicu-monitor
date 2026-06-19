"""
Tests for the Humidity Monitor & Humidifier Controller
=====================================================
"""

import pytest
from backend.neoguard_config import NeoGuardConfig
from backend.actuators.driver import SimulationActuatorDriver
from backend.control.humidity_monitor import HumidityMonitor


@pytest.fixture
def make_monitor():
    """Factory to create a humidity monitor with driver."""
    def _make(**cfg_overrides):
        config = NeoGuardConfig()
        config.HUMIDITY_LOW_THRESHOLD = 40.0
        config.HUMIDITY_HIGH_THRESHOLD = 70.0
        config.HUMIDIFIER_ON_BELOW_PCT = 40.0
        config.HUMIDIFIER_OFF_ABOVE_PCT = 60.0
        for k, v in cfg_overrides.items():
            setattr(config, k, v)

        driver = SimulationActuatorDriver()
        monitor = HumidityMonitor(config, actuator_driver=driver)
        return monitor, driver, config

    return _make


class TestHumidityStatus:
    """Test humidity status classification."""

    def test_normal_humidity(self, make_monitor):
        mon, _, _ = make_monitor()
        result = mon.process_humidity(50.0)
        assert result["humidity_status"] == "Normal"
        assert result["alarm_active"] is False

    def test_low_humidity_warning(self, make_monitor):
        mon, _, _ = make_monitor()
        result = mon.process_humidity(35.0)
        assert result["humidity_status"] == "Warning Low"
        assert result["alarm_active"] is True

    def test_high_humidity_warning(self, make_monitor):
        mon, _, _ = make_monitor()
        result = mon.process_humidity(75.0)
        assert result["humidity_status"] == "Warning High"
        assert result["alarm_active"] is True

    def test_none_humidity(self, make_monitor):
        mon, _, _ = make_monitor()
        result = mon.process_humidity(None)
        assert result["humidity_status"] == "Error"


class TestHumidifierActuator:
    """Test humidifier relay control via driver."""

    def test_humidifier_on_when_low(self, make_monitor):
        mon, driver, _ = make_monitor()
        mon.process_humidity(35.0)
        assert mon.humidifier_active is True
        assert driver.get_state().humidifier is True

    def test_humidifier_off_when_high(self, make_monitor):
        mon, driver, _ = make_monitor()
        # First turn it on
        mon.process_humidity(35.0)
        assert mon.humidifier_active is True

        # Then raise humidity above OFF threshold
        mon.process_humidity(65.0)
        assert mon.humidifier_active is False
        assert driver.get_state().humidifier is False

    def test_hysteresis_deadband(self, make_monitor):
        """In the deadband (40-60%), humidifier maintains current state."""
        mon, driver, _ = make_monitor()

        # Start with low humidity → humidifier ON
        mon.process_humidity(35.0)
        assert mon.humidifier_active is True

        # Rise to 50% (in deadband) → should stay ON
        mon.process_humidity(50.0)
        assert mon.humidifier_active is True

    def test_hysteresis_deadband_from_off(self, make_monitor):
        """If humidifier was OFF and humidity is in deadband, stays OFF."""
        mon, driver, _ = make_monitor()

        # Start with high humidity → humidifier OFF
        mon.process_humidity(65.0)
        assert mon.humidifier_active is False

        # Drop to 50% (in deadband) → should stay OFF
        mon.process_humidity(50.0)
        assert mon.humidifier_active is False

    def test_no_driver_monitoring_only(self):
        """Without a driver, the monitor just classifies status."""
        config = NeoGuardConfig()
        config.HUMIDITY_LOW_THRESHOLD = 40.0
        config.HUMIDITY_HIGH_THRESHOLD = 70.0
        monitor = HumidityMonitor(config, actuator_driver=None)
        result = monitor.process_humidity(35.0)
        assert result["humidity_status"] == "Warning Low"
        assert monitor.humidifier_active is False  # No driver → stays False

    def test_output_includes_humidifier_state(self, make_monitor):
        mon, _, _ = make_monitor()
        result = mon.process_humidity(35.0)
        assert "humidifier_active" in result
        assert result["humidifier_active"] is True
