"""
Tests for NeoGuard Thermal Controller
=====================================
"""

import pytest
from backend.neoguard_config import NeoGuardConfig
from backend.actuators.driver import SimulationActuatorDriver
from backend.control.thermal_controller import ThermalController


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_controller() -> tuple[ThermalController, SimulationActuatorDriver, FakeClock, NeoGuardConfig]:
    cfg = NeoGuardConfig()
    cfg.TARGET_AIR_TEMP_C = 36.5
    cfg.HEATER_ON_BELOW_C = 36.2
    cfg.HEATER_OFF_ABOVE_C = 36.7
    cfg.HIGH_TEMP_WARNING_C = 37.5
    cfg.CRITICAL_HIGH_TEMP_C = 38.0
    cfg.LOW_TEMP_WARNING_C = 35.5
    cfg.FAN_POST_HEATER_RUN_SEC = 30

    driver = SimulationActuatorDriver()
    clock = FakeClock()
    controller = ThermalController(driver, cfg, clock=clock)
    return controller, driver, clock, cfg


def test_startup_off():
    """Test 1: Verification that heater, fan, and buzzer are OFF when initialized."""
    controller, driver, clock, cfg = make_controller()
    state = driver.get_state()
    assert state.heater is False
    assert state.fan is False
    assert state.buzzer is False


def test_heater_on_below_limit():
    """Test 2: At temperature <= 36.2, heater and fan turn ON."""
    controller, driver, clock, cfg = make_controller()

    status = controller.process_temperature(100.0, 36.1)
    assert status["heater_active"] is True
    assert status["fan_active"] is True
    assert driver.get_state().heater is True
    assert driver.get_state().fan is True


def test_hysteresis_deadband():
    """Test 3: When temperature increases from 36.1 to 36.4, the heater remains ON."""
    controller, driver, clock, cfg = make_controller()

    # Turn heater ON first
    controller.process_temperature(100.0, 36.1)
    assert driver.get_state().heater is True

    # Temperature increases into deadband
    status = controller.process_temperature(105.0, 36.4)
    assert status["heater_active"] is True
    assert driver.get_state().heater is True


def test_heater_off_above_limit():
    """Test 4: At temperature >= 36.7, the heater turns OFF, but the fan stays ON (post-run)."""
    controller, driver, clock, cfg = make_controller()

    # Turn heater ON
    controller.process_temperature(100.0, 36.1)
    assert driver.get_state().heater is True

    # Temperature goes above limit
    status = controller.process_temperature(110.0, 36.8)
    assert status["heater_active"] is False
    assert status["fan_active"] is True
    assert status["post_run_active"] is True
    assert status["post_run_remaining_sec"] == 30.0

    assert driver.get_state().heater is False
    assert driver.get_state().fan is True


def test_fan_post_heater_run_timing():
    """Test 5: Fan turns OFF exactly after 30 seconds of post-heater-run duration."""
    controller, driver, clock, cfg = make_controller()

    # Heater ON then OFF at t=100.0
    controller.process_temperature(100.0, 36.1)
    controller.process_temperature(100.0, 36.8)

    # 15s elapsed
    status_mid = controller.process_temperature(115.0, 36.6)
    assert status_mid["heater_active"] is False
    assert status_mid["fan_active"] is True
    assert status_mid["post_run_active"] is True
    assert status_mid["post_run_remaining_sec"] == 15.0
    assert driver.get_state().fan is True

    # 30s elapsed (exactly boundary, should be OFF)
    status_end = controller.process_temperature(130.0, 36.6)
    assert status_end["heater_active"] is False
    assert status_end["fan_active"] is False
    assert status_end["post_run_active"] is False
    assert driver.get_state().fan is False


def test_heater_on_reentry_during_post_run():
    """Test 6: If temperature drops back <= 36.2 during post-run, heater turns ON and post-run resets."""
    controller, driver, clock, cfg = make_controller()

    # Heater ON then OFF at t=100.0
    controller.process_temperature(100.0, 36.1)
    controller.process_temperature(100.0, 36.8)
    assert driver.get_state().heater is False
    assert driver.get_state().fan is True

    # Temp drops back down at t=110.0
    status = controller.process_temperature(110.0, 36.1)
    assert status["heater_active"] is True
    assert status["fan_active"] is True
    assert status["post_run_active"] is False
    assert driver.get_state().heater is True


def test_critical_high_override():
    """Test 7: If temperature >= 38.0, the heater shuts OFF immediately, alarm is active, and buzzer turns ON."""
    controller, driver, clock, cfg = make_controller()

    # Heater ON
    controller.process_temperature(100.0, 36.1)
    assert driver.get_state().heater is True

    # Temp spikes to critical high
    status = controller.process_temperature(105.0, 38.1)
    assert status["heater_active"] is False
    assert status["temperature_status"] == "Critical High"
    assert status["alarm_active"] is True
    assert status["buzzer_active"] is True
    assert driver.get_state().heater is False
    assert driver.get_state().buzzer is True


def test_temperature_status_categorization():
    """Test 8: Categorizes Normal, Warning Low, Warning High, and Critical High correctly with appropriate alarms."""
    controller, driver, clock, cfg = make_controller()

    # Normal Range
    status_normal = controller.process_temperature(100.0, 36.5)
    assert status_normal["temperature_status"] == "Normal"
    assert status_normal["alarm_active"] is False
    assert driver.get_state().buzzer is False

    # Warning Low
    status_low = controller.process_temperature(105.0, 35.4)
    assert status_low["temperature_status"] == "Warning Low"
    assert status_low["alarm_active"] is True
    assert driver.get_state().buzzer is True

    # Warning High
    status_high = controller.process_temperature(110.0, 37.6)
    assert status_high["temperature_status"] == "Warning High"
    assert status_high["alarm_active"] is True
    assert driver.get_state().buzzer is True

    # Critical High
    status_critical = controller.process_temperature(115.0, 38.2)
    assert status_critical["temperature_status"] == "Critical High"
    assert status_critical["alarm_active"] is True
    assert driver.get_state().buzzer is True
