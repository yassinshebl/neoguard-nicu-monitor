"""
Tests for NeoGuard Actuator Hardware Abstraction Layer
=======================================================
Validates that:
  - All actuators start OFF at initialisation
  - All actuators are OFF after shutdown
  - State transitions are logged correctly
  - Factory creates the correct driver based on config
  - Duplicate state changes are not logged
"""

import pytest
from backend.actuators.driver import (
    SimulationActuatorDriver,
    ActuatorState,
    create_actuator_driver,
)
from backend.neoguard_config import NeoGuardConfig


class TestSimulationDriverStartup:
    """All actuators must be OFF at startup."""

    def test_vibrators_off_at_startup(self):
        driver = SimulationActuatorDriver()
        state = driver.get_state()
        assert state.vibrators is False

    def test_heater_off_at_startup(self):
        driver = SimulationActuatorDriver()
        state = driver.get_state()
        assert state.heater is False

    def test_fan_off_at_startup(self):
        driver = SimulationActuatorDriver()
        state = driver.get_state()
        assert state.fan is False

    def test_buzzer_off_at_startup(self):
        driver = SimulationActuatorDriver()
        state = driver.get_state()
        assert state.buzzer is False

    def test_no_changes_at_startup(self):
        driver = SimulationActuatorDriver()
        assert driver.get_change_log() == []
        assert driver.get_state().last_change_time is None


class TestSimulationDriverShutdown:
    """All actuators must be OFF after shutdown."""

    def test_all_off_after_shutdown_from_idle(self):
        driver = SimulationActuatorDriver()
        driver.shutdown()
        state = driver.get_state()
        assert state.vibrators is False
        assert state.heater is False
        assert state.fan is False
        assert state.buzzer is False

    def test_all_off_after_shutdown_from_active(self):
        driver = SimulationActuatorDriver()
        driver.set_vibrators(True)
        driver.set_heater(True)
        driver.set_fan(True)
        driver.set_buzzer(True)
        driver.shutdown()
        state = driver.get_state()
        assert state.vibrators is False
        assert state.heater is False
        assert state.fan is False
        assert state.buzzer is False


class TestSimulationDriverStateTransitions:
    """Test individual actuator ON/OFF transitions."""

    def test_vibrators_on_off(self):
        driver = SimulationActuatorDriver()
        driver.set_vibrators(True)
        assert driver.get_state().vibrators is True
        driver.set_vibrators(False)
        assert driver.get_state().vibrators is False

    def test_heater_on_off(self):
        driver = SimulationActuatorDriver()
        driver.set_heater(True)
        assert driver.get_state().heater is True
        driver.set_heater(False)
        assert driver.get_state().heater is False

    def test_fan_on_off(self):
        driver = SimulationActuatorDriver()
        driver.set_fan(True)
        assert driver.get_state().fan is True
        driver.set_fan(False)
        assert driver.get_state().fan is False

    def test_buzzer_on_off(self):
        driver = SimulationActuatorDriver()
        driver.set_buzzer(True)
        assert driver.get_state().buzzer is True
        driver.set_buzzer(False)
        assert driver.get_state().buzzer is False

    def test_all_off_turns_everything_off(self):
        driver = SimulationActuatorDriver()
        driver.set_vibrators(True)
        driver.set_heater(True)
        driver.set_fan(True)
        driver.set_buzzer(True)
        driver.all_off()
        state = driver.get_state()
        assert state.vibrators is False
        assert state.heater is False
        assert state.fan is False
        assert state.buzzer is False


class TestSimulationDriverLogging:
    """Test that state changes are logged correctly."""

    def test_change_log_records_on(self):
        driver = SimulationActuatorDriver()
        driver.set_vibrators(True)
        log = driver.get_change_log()
        assert len(log) == 1
        assert log[0]["actuator"] == "vibrators"
        assert log[0]["state"] == "ON"
        assert "timestamp" in log[0]

    def test_change_log_records_off(self):
        driver = SimulationActuatorDriver()
        driver.set_heater(True)
        driver.set_heater(False)
        log = driver.get_change_log()
        assert len(log) == 2
        assert log[1]["actuator"] == "heater"
        assert log[1]["state"] == "OFF"

    def test_duplicate_state_not_logged(self):
        """Setting the same state twice should NOT create a duplicate log entry."""
        driver = SimulationActuatorDriver()
        driver.set_fan(True)
        driver.set_fan(True)  # Duplicate
        log = driver.get_change_log()
        assert len(log) == 1  # Only one entry

    def test_last_change_time_updated(self):
        driver = SimulationActuatorDriver()
        assert driver.get_state().last_change_time is None
        driver.set_buzzer(True)
        assert driver.get_state().last_change_time is not None

    def test_multiple_actuators_logged_independently(self):
        driver = SimulationActuatorDriver()
        driver.set_vibrators(True)
        driver.set_heater(True)
        driver.set_fan(True)
        log = driver.get_change_log()
        assert len(log) == 3
        actuators_logged = [entry["actuator"] for entry in log]
        assert "vibrators" in actuators_logged
        assert "heater" in actuators_logged
        assert "fan" in actuators_logged


class TestActuatorStateSnapshot:
    """Test the ActuatorState dataclass."""

    def test_to_dict(self):
        state = ActuatorState(vibrators=True, heater=False, fan=True, buzzer=False)
        d = state.to_dict()
        assert d["vibrators"] is True
        assert d["heater"] is False
        assert d["fan"] is True
        assert d["buzzer"] is False

    def test_defaults_all_false(self):
        state = ActuatorState()
        assert state.vibrators is False
        assert state.heater is False
        assert state.fan is False
        assert state.buzzer is False


class TestActuatorFactory:
    """Test the create_actuator_driver factory method."""

    def test_simulation_mode_creates_sim_driver(self):
        config = NeoGuardConfig()
        config.SIMULATION_MODE = True
        driver = create_actuator_driver(config)
        assert isinstance(driver, SimulationActuatorDriver)

    def test_gpio_disabled_creates_sim_driver(self):
        config = NeoGuardConfig()
        config.SIMULATION_MODE = False
        config.GPIO_ENABLED = False
        driver = create_actuator_driver(config)
        assert isinstance(driver, SimulationActuatorDriver)

    def test_gpio_enabled_without_rpi_raises(self):
        """On a non-RPi machine, enabling GPIO should raise RuntimeError."""
        config = NeoGuardConfig()
        config.SIMULATION_MODE = False
        config.GPIO_ENABLED = True
        # On a Windows/Linux dev machine, RPi.GPIO won't be installed
        with pytest.raises(RuntimeError, match="RPi.GPIO"):
            create_actuator_driver(config)

    def test_factory_default_config_uses_simulation(self):
        """Default config should always create a simulation driver."""
        driver = create_actuator_driver()
        assert isinstance(driver, SimulationActuatorDriver)
