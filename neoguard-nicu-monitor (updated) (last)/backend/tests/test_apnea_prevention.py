"""
Tests for the Apnea Prevention State Machine (v2 — SVS + Rescue)
=================================================================
"""

import pytest
from backend.neoguard_config import NeoGuardConfig
from backend.actuators.driver import SimulationActuatorDriver
from backend.control.apnea_prevention import ApneaPreventionManager, PreventionState


class FakeVibrationController:
    """Spy double for AudioSVSController used to verify call sequencing."""

    def __init__(self):
        self.calls: list[str] = []

    def start_prevention(self):
        self.calls.append("start_prevention")

    def stop_prevention(self):
        self.calls.append("stop_prevention")

    def start_rescue(self):
        self.calls.append("start_rescue")

    def stop_rescue(self):
        self.calls.append("stop_rescue")

    def stop_all(self):
        self.calls.append("stop_all")


@pytest.fixture
def make_manager():
    """Factory fixture for creating managers with configurable fake time."""
    def _make(clock_start=0.0, **cfg_overrides):
        config = NeoGuardConfig()
        config.PREVENTION_ENABLED = True
        config.PREVENTION_SESSION_DURATION_SEC = 600
        config.PREVENTION_COOLDOWN_SEC = 300
        config.RESCUE_VIBRATION_DURATION_SEC = 20
        config.VIBRATION_ON_SEC = 10
        config.VIBRATION_OFF_SEC = 20
        config.APNEA_MEDIUM_RISK_THRESHOLD = 0.30
        config.APNEA_HIGH_RISK_THRESHOLD = 0.70

        for k, v in cfg_overrides.items():
            setattr(config, k, v)

        driver = SimulationActuatorDriver()
        vibration_controller = FakeVibrationController()
        fake_time = [clock_start]

        events = []
        def on_event(event_type, details):
            events.append((event_type, details))

        manager = ApneaPreventionManager(
            driver, config,
            vibration_controller=vibration_controller,
            clock=lambda: fake_time[0],
            on_event=on_event,
        )
        return manager, driver, fake_time, events

    return _make


class TestSVSSession:
    """Test SVS (preventive) vibration sessions."""

    def test_idle_at_startup(self, make_manager):
        mgr, _, _, _ = make_manager()
        assert mgr.state == PreventionState.IDLE

    def test_low_risk_no_trigger(self, make_manager):
        mgr, _, _, _ = make_manager()
        mgr.on_apnea_prediction("low", 0.10)
        assert mgr.state == PreventionState.IDLE

    def test_medium_risk_starts_svs(self, make_manager):
        mgr, driver, _, events = make_manager()
        mgr.on_apnea_prediction("medium", 0.50)
        assert mgr.state == PreventionState.SVS_ACTIVE
        assert mgr.svs_active is True
        assert driver.get_state().vibrators is True

    def test_high_risk_starts_svs(self, make_manager):
        mgr, _, _, _ = make_manager()
        mgr.on_apnea_prediction("high", 0.85)
        assert mgr.state == PreventionState.SVS_ACTIVE

    def test_svs_no_restart_on_repeat(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_apnea_prediction("high", 0.85)

        # Advance 100 seconds and send another prediction
        fake_time[0] = 100.0
        mgr.tick()
        mgr.on_apnea_prediction("high", 0.90)

        # Should still have same end time (not restarted)
        status = mgr.get_status()
        assert status["svs_remaining_sec"] == pytest.approx(500.0, abs=1)

    def test_svs_vibration_cycle(self, make_manager):
        mgr, driver, fake_time, _ = make_manager()
        mgr.on_apnea_prediction("high", 0.85)

        # At t=0: should be ON
        assert driver.get_state().vibrators is True

        # At t=11: should be OFF (past ON period of 10s)
        fake_time[0] = 11.0
        mgr.tick()
        assert mgr.svs_active is False
        assert driver.get_state().vibrators is False

        # At t=30: should be ON again (new cycle)
        fake_time[0] = 30.0
        mgr.tick()
        assert mgr.svs_active is True

    def test_svs_completes_and_enters_cooldown(self, make_manager):
        mgr, driver, fake_time, events = make_manager()
        mgr.on_apnea_prediction("high", 0.85)

        # Advance to end of session
        fake_time[0] = 600.0
        mgr.tick()

        assert mgr.state == PreventionState.SVS_COOLDOWN
        assert driver.get_state().vibrators is False

    def test_cooldown_prevents_retrigger(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_apnea_prediction("high", 0.85)

        # Complete session
        fake_time[0] = 600.0
        mgr.tick()

        # Try to trigger again during cooldown
        mgr.on_apnea_prediction("high", 0.90)
        assert mgr.state == PreventionState.SVS_COOLDOWN

    def test_cooldown_completes_to_idle(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_apnea_prediction("high", 0.85)

        # Complete session
        fake_time[0] = 600.0
        mgr.tick()

        # Complete cooldown
        fake_time[0] = 900.0  # 600 + 300
        mgr.tick()
        assert mgr.state == PreventionState.IDLE


class TestVibrationControllerWiring:
    """Test that the prevention manager drives the AudioSVSController interface."""

    def test_svs_session_calls_start_prevention(self, make_manager):
        mgr, _, _, _ = make_manager()
        mgr.on_apnea_prediction("high", 0.85)
        assert "start_prevention" in mgr._vibration_controller.calls

    def test_confirmed_apnea_calls_start_rescue(self, make_manager):
        mgr, _, _, _ = make_manager()
        mgr.on_confirmed_apnea()
        assert "start_rescue" in mgr._vibration_controller.calls

    def test_rescue_completion_calls_stop_rescue(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_confirmed_apnea()
        fake_time[0] = 20.0
        mgr.tick()
        assert "stop_rescue" in mgr._vibration_controller.calls

    def test_init_calls_stop_all(self, make_manager):
        mgr, _, _, _ = make_manager()
        assert "stop_all" in mgr._vibration_controller.calls


class TestRescueVibration:
    """Test rescue vibration (confirmed apnea response)."""

    def test_confirmed_apnea_starts_rescue(self, make_manager):
        mgr, driver, _, events = make_manager()
        mgr.on_confirmed_apnea()

        assert mgr.state == PreventionState.RESCUE_ACTIVE
        assert mgr.rescue_active is True
        assert driver.get_state().vibrators is True

    def test_rescue_duration_20s(self, make_manager):
        mgr, driver, fake_time, _ = make_manager()
        mgr.on_confirmed_apnea()

        # After 20s, rescue should complete
        fake_time[0] = 20.0
        mgr.tick()

        assert mgr.rescue_active is False
        assert mgr.state == PreventionState.EMERGENCY_STOPPED
        assert driver.get_state().vibrators is False

    def test_rescue_not_done_at_19s(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_confirmed_apnea()

        fake_time[0] = 19.0
        mgr.tick()
        assert mgr.state == PreventionState.RESCUE_ACTIVE
        assert mgr.rescue_active is True


class TestDetectionOverridesPrediction:
    """Test that confirmed apnea (detection) overrides SVS (prediction)."""

    def test_svs_stopped_on_confirmed_apnea(self, make_manager):
        mgr, driver, fake_time, events = make_manager()

        # Start SVS
        mgr.on_apnea_prediction("high", 0.85)
        assert mgr.state == PreventionState.SVS_ACTIVE

        # Confirmed apnea should override
        fake_time[0] = 50.0
        mgr.on_confirmed_apnea()

        assert mgr.state == PreventionState.RESCUE_ACTIVE
        # SVS should have been stopped first
        event_types = [e[0] for e in events]
        assert "SVS_SESSION_CANCELLED" in event_types
        assert "RESCUE_STARTED" in event_types

    def test_prediction_ignored_during_rescue(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_confirmed_apnea()

        # Try to trigger SVS during rescue — should be ignored
        mgr.on_apnea_prediction("high", 0.90)
        assert mgr.state == PreventionState.RESCUE_ACTIVE


class TestRescueRecheck:
    """Test post-rescue breathing recheck logic."""

    def test_breathing_restored_returns_to_idle(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_confirmed_apnea()

        fake_time[0] = 20.0
        mgr.tick()  # rescue completes → EMERGENCY_STOPPED

        mgr.on_rescue_recheck(breathing_restored=True)
        assert mgr.state == PreventionState.IDLE

    def test_breathing_not_restored_stays_emergency(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_confirmed_apnea()

        fake_time[0] = 20.0
        mgr.tick()

        mgr.on_rescue_recheck(breathing_restored=False)
        assert mgr.state == PreventionState.EMERGENCY_STOPPED

    def test_acknowledge_emergency_returns_to_idle(self, make_manager):
        mgr, _, fake_time, _ = make_manager()
        mgr.on_confirmed_apnea()

        fake_time[0] = 20.0
        mgr.tick()

        mgr.acknowledge_emergency()
        assert mgr.state == PreventionState.IDLE


class TestDisableEnable:
    """Test enable/disable functionality."""

    def test_disabled_at_config(self, make_manager):
        mgr, _, _, _ = make_manager(PREVENTION_ENABLED=False)
        assert mgr.state == PreventionState.DISABLED

    def test_disable_stops_svs(self, make_manager):
        mgr, driver, _, _ = make_manager()
        mgr.on_apnea_prediction("high", 0.85)
        mgr.disable()
        assert mgr.state == PreventionState.DISABLED
        assert driver.get_state().vibrators is False

    def test_enable_from_disabled(self, make_manager):
        mgr, _, _, _ = make_manager(PREVENTION_ENABLED=False)
        mgr.enable()
        assert mgr.state == PreventionState.IDLE

    def test_disable_stops_rescue(self, make_manager):
        mgr, _, _, _ = make_manager()
        mgr.on_confirmed_apnea()
        mgr.disable()
        assert mgr.state == PreventionState.DISABLED


class TestStatusOutput:
    """Test get_status() output format."""

    def test_idle_status(self, make_manager):
        mgr, _, _, _ = make_manager()
        status = mgr.get_status()
        assert status["prevention_state"] == "IDLE"
        assert status["svs_active"] is False
        assert status["rescue_active"] is False
        assert status["vibration_active"] is False

    def test_svs_active_status(self, make_manager):
        mgr, _, _, _ = make_manager()
        mgr.on_apnea_prediction("high", 0.85)
        status = mgr.get_status()
        assert status["prevention_state"] == "SVS_ACTIVE"
        assert status["svs_active"] is True
        assert status["svs_remaining_sec"] > 0

    def test_rescue_active_status(self, make_manager):
        mgr, _, _, _ = make_manager()
        mgr.on_confirmed_apnea()
        status = mgr.get_status()
        assert status["prevention_state"] == "RESCUE_ACTIVE"
        assert status["rescue_active"] is True
        assert status["rescue_remaining_sec"] > 0
