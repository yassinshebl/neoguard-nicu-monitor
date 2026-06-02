"""
Tests for Apnea Prevention State Machine
==========================================

Uses a FakeClock to accelerate time so we don't wait 10 real minutes.

Required tests:
  1. Low risk does not activate vibration.
  2. Medium risk activates one 10-minute prevention session.
  3. High risk activates one 10-minute prevention session.
  4. Repeated predictions do not restart the timer.
  5. Vibrators switch ON and OFF correctly.
  6. Vibrators are OFF after completion.
  7. Cooldown prevents immediate retriggering.
  8. Session state is exposed through the API.
  9. Simulation mode logs all changes correctly.
"""

import pytest
from backend.actuators.driver import SimulationActuatorDriver
from backend.neoguard_config import NeoGuardConfig
from backend.control.apnea_prevention import ApneaPreventionManager, PreventionState


class FakeClock:
    """Fake clock for testing. Advance time instantly."""

    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_manager(
    session_sec: int = 60,
    on_sec: int = 5,
    off_sec: int = 10,
    cooldown_sec: int = 20,
    enabled: bool = True,
) -> tuple[ApneaPreventionManager, SimulationActuatorDriver, FakeClock, list]:
    """Create a manager with short timers for fast testing."""
    cfg = NeoGuardConfig()
    cfg.PREVENTION_ENABLED = enabled
    cfg.PREVENTION_SESSION_DURATION_SEC = session_sec
    cfg.VIBRATION_ON_SEC = on_sec
    cfg.VIBRATION_OFF_SEC = off_sec
    cfg.PREVENTION_COOLDOWN_SEC = cooldown_sec
    cfg.APNEA_MEDIUM_RISK_THRESHOLD = 0.30
    cfg.APNEA_HIGH_RISK_THRESHOLD = 0.70

    driver = SimulationActuatorDriver()
    clock = FakeClock()
    events: list[tuple[str, dict]] = []

    def on_event(event_type, details):
        events.append((event_type, details))

    mgr = ApneaPreventionManager(driver, cfg, clock=clock, on_event=on_event)
    return mgr, driver, clock, events


class TestLowRiskDoesNotActivate:
    """Test 1: Low risk does not activate vibration."""

    def test_low_risk_stays_idle(self):
        mgr, driver, clock, events = make_manager()
        mgr.on_apnea_prediction("low", 0.15)
        mgr.tick()
        assert mgr.state == PreventionState.IDLE
        assert driver.get_state().vibrators is False

    def test_low_probability_classified_as_low(self):
        """Even if label says 'medium', probability below threshold → low."""
        mgr, driver, clock, events = make_manager()
        mgr.on_apnea_prediction("medium", 0.10)  # Below 0.30 threshold
        mgr.tick()
        assert mgr.state == PreventionState.IDLE


class TestMediumRiskActivatesSession:
    """Test 2: Medium risk activates one 10-minute prevention session."""

    def test_medium_risk_starts_session(self):
        mgr, driver, clock, events = make_manager()
        mgr.on_apnea_prediction("medium", 0.50)
        assert mgr.state == PreventionState.PREVENTION_ACTIVE
        assert driver.get_state().vibrators is True

    def test_session_started_event_logged(self):
        mgr, driver, clock, events = make_manager()
        mgr.on_apnea_prediction("medium", 0.50)
        event_types = [e[0] for e in events]
        assert "PREVENTION_SESSION_STARTED" in event_types
        assert "VIBRATION_ON" in event_types


class TestHighRiskActivatesSession:
    """Test 3: High risk activates one 10-minute prevention session."""

    def test_high_risk_starts_session(self):
        mgr, driver, clock, events = make_manager()
        mgr.on_apnea_prediction("high", 0.85)
        assert mgr.state == PreventionState.PREVENTION_ACTIVE
        assert driver.get_state().vibrators is True

    def test_trigger_stored_as_high(self):
        mgr, driver, clock, events = make_manager()
        mgr.on_apnea_prediction("high", 0.85)
        status = mgr.get_status()
        assert status["trigger_risk_level"] == "high"
        assert status["trigger_probability"] == 0.85


class TestRepeatedPredictionsDoNotRestart:
    """Test 4: Repeated predictions do not restart the timer."""

    def test_repeated_medium_does_not_restart(self):
        mgr, driver, clock, events = make_manager(session_sec=60)
        mgr.on_apnea_prediction("medium", 0.50)
        status1 = mgr.get_status()

        # Advance 30 seconds into the session
        clock.advance(30)
        mgr.tick()

        # Another prediction arrives
        mgr.on_apnea_prediction("high", 0.80)
        status2 = mgr.get_status()

        # Session remaining should be ~30s, NOT reset to 60s
        assert status2["session_remaining_sec"] <= 31.0
        assert status2["session_remaining_sec"] >= 28.0

    def test_repeated_high_during_session(self):
        mgr, driver, clock, events = make_manager(session_sec=100)
        mgr.on_apnea_prediction("high", 0.85)

        clock.advance(50)
        mgr.tick()
        mgr.on_apnea_prediction("high", 0.90)

        # Still active, remaining ~50s
        assert mgr.state == PreventionState.PREVENTION_ACTIVE
        status = mgr.get_status()
        assert 48.0 <= status["session_remaining_sec"] <= 52.0


class TestVibrationOnOffCycling:
    """Test 5: Vibrators switch ON and OFF correctly during session."""

    def test_vibration_cycles(self):
        # 5s ON, 10s OFF, 60s total
        mgr, driver, clock, events = make_manager(
            session_sec=60, on_sec=5, off_sec=10
        )
        mgr.on_apnea_prediction("high", 0.80)
        assert mgr.vibration_active is True  # Starts ON

        # Advance into OFF phase (at 5s, should be OFF)
        clock.advance(6)
        mgr.tick()
        assert mgr.vibration_active is False

        # Advance into next ON phase (at 15s = start of next cycle)
        clock.advance(9)
        mgr.tick()
        assert mgr.vibration_active is True

        # Advance into next OFF phase (at 20s)
        clock.advance(5)
        mgr.tick()
        assert mgr.vibration_active is False

    def test_vibration_events_logged(self):
        mgr, driver, clock, events = make_manager(
            session_sec=60, on_sec=5, off_sec=10
        )
        mgr.on_apnea_prediction("high", 0.80)
        clock.advance(6)
        mgr.tick()  # Should log VIBRATION_OFF
        clock.advance(9)
        mgr.tick()  # Should log VIBRATION_ON

        event_types = [e[0] for e in events]
        assert event_types.count("VIBRATION_ON") >= 2
        assert event_types.count("VIBRATION_OFF") >= 1


class TestVibratorsOffAfterCompletion:
    """Test 6: Vibrators are OFF after session completion."""

    def test_vibrators_off_after_session_end(self):
        mgr, driver, clock, events = make_manager(session_sec=30)
        mgr.on_apnea_prediction("high", 0.80)

        # Advance past the session
        clock.advance(31)
        mgr.tick()

        assert driver.get_state().vibrators is False
        assert mgr.vibration_active is False

    def test_session_completed_event(self):
        mgr, driver, clock, events = make_manager(session_sec=30)
        mgr.on_apnea_prediction("high", 0.80)
        clock.advance(31)
        mgr.tick()

        event_types = [e[0] for e in events]
        assert "PREVENTION_SESSION_COMPLETED" in event_types


class TestCooldownPreventsRetriggering:
    """Test 7: Cooldown prevents immediate retriggering."""

    def test_cooldown_state_after_session(self):
        mgr, driver, clock, events = make_manager(session_sec=30, cooldown_sec=20)
        mgr.on_apnea_prediction("high", 0.80)
        clock.advance(31)
        mgr.tick()

        assert mgr.state == PreventionState.COOLDOWN

    def test_prediction_during_cooldown_does_not_start_session(self):
        mgr, driver, clock, events = make_manager(session_sec=30, cooldown_sec=20)
        mgr.on_apnea_prediction("high", 0.80)
        clock.advance(31)
        mgr.tick()  # Enters cooldown

        # New prediction during cooldown
        mgr.on_apnea_prediction("high", 0.90)
        assert mgr.state == PreventionState.COOLDOWN  # Still in cooldown

    def test_returns_to_idle_after_cooldown(self):
        mgr, driver, clock, events = make_manager(session_sec=30, cooldown_sec=20)
        mgr.on_apnea_prediction("high", 0.80)
        clock.advance(31)
        mgr.tick()  # Session ends → cooldown

        clock.advance(21)
        mgr.tick()  # Cooldown ends → IDLE

        assert mgr.state == PreventionState.IDLE

    def test_can_retrigger_after_cooldown(self):
        mgr, driver, clock, events = make_manager(session_sec=30, cooldown_sec=20)
        mgr.on_apnea_prediction("high", 0.80)
        clock.advance(31)
        mgr.tick()

        clock.advance(21)
        mgr.tick()
        assert mgr.state == PreventionState.IDLE

        # Now we can trigger again
        mgr.on_apnea_prediction("medium", 0.55)
        assert mgr.state == PreventionState.PREVENTION_ACTIVE


class TestSessionStateExposedThroughAPI:
    """Test 8: Session state is exposed through the API."""

    def test_idle_status(self):
        mgr, driver, clock, events = make_manager()
        status = mgr.get_status()
        assert status["prevention_state"] == "IDLE"
        assert status["vibration_active"] is False
        assert status["session_remaining_sec"] == 0.0
        assert status["cooldown_remaining_sec"] == 0.0

    def test_active_status(self):
        mgr, driver, clock, events = make_manager(session_sec=60)
        mgr.on_apnea_prediction("high", 0.80)
        clock.advance(10)
        mgr.tick()
        status = mgr.get_status()

        assert status["prevention_state"] == "PREVENTION_ACTIVE"
        assert 48.0 <= status["session_remaining_sec"] <= 52.0
        assert status["trigger_risk_level"] == "high"
        assert status["trigger_probability"] == 0.80

    def test_cooldown_status(self):
        mgr, driver, clock, events = make_manager(session_sec=30, cooldown_sec=20)
        mgr.on_apnea_prediction("high", 0.80)
        clock.advance(31)
        mgr.tick()
        clock.advance(5)
        mgr.tick()
        status = mgr.get_status()

        assert status["prevention_state"] == "COOLDOWN"
        assert 13.0 <= status["cooldown_remaining_sec"] <= 17.0

    def test_emergency_stopped_status(self):
        mgr, driver, clock, events = make_manager()
        mgr.on_apnea_prediction("high", 0.80)
        mgr.on_confirmed_apnea()
        status = mgr.get_status()

        assert status["prevention_state"] == "EMERGENCY_STOPPED"
        assert status["vibration_active"] is False

    def test_disabled_status(self):
        mgr, driver, clock, events = make_manager(enabled=False)
        status = mgr.get_status()
        assert status["prevention_state"] == "DISABLED"


class TestSimulationModeLogging:
    """Test 9: Simulation mode logs all changes correctly."""

    def test_full_session_logged(self):
        mgr, driver, clock, events = make_manager(
            session_sec=30, on_sec=5, off_sec=10, cooldown_sec=15
        )

        # Start session
        mgr.on_apnea_prediction("high", 0.85)

        # Run through the session with ticks
        for _ in range(35):
            clock.advance(1)
            mgr.tick()

        # Run through cooldown
        for _ in range(20):
            clock.advance(1)
            mgr.tick()

        event_types = [e[0] for e in events]

        # Must contain these events in order
        assert "APNEA_RISK_HIGH" in event_types
        assert "PREVENTION_SESSION_STARTED" in event_types
        assert "VIBRATION_ON" in event_types
        assert "VIBRATION_OFF" in event_types
        assert "PREVENTION_SESSION_COMPLETED" in event_types
        assert "PREVENTION_COOLDOWN_STARTED" in event_types
        assert "PREVENTION_COOLDOWN_COMPLETED" in event_types

        # Actuator change log should show vibrators toggling
        change_log = driver.get_change_log()
        vibrator_changes = [c for c in change_log if c["actuator"] == "vibrators"]
        assert len(vibrator_changes) >= 3  # At least: ON, OFF, ON/OFF...

    def test_confirmed_apnea_stops_session_and_logs(self):
        mgr, driver, clock, events = make_manager(session_sec=60)
        mgr.on_apnea_prediction("high", 0.85)

        clock.advance(10)
        mgr.tick()

        mgr.on_confirmed_apnea()

        event_types = [e[0] for e in events]
        assert "PREVENTION_SESSION_CANCELLED" in event_types
        assert mgr.state == PreventionState.EMERGENCY_STOPPED
        assert driver.get_state().vibrators is False

    def test_acknowledge_resets_to_idle(self):
        mgr, driver, clock, events = make_manager()
        mgr.on_apnea_prediction("high", 0.85)
        mgr.on_confirmed_apnea()
        assert mgr.state == PreventionState.EMERGENCY_STOPPED

        mgr.acknowledge_emergency()
        assert mgr.state == PreventionState.IDLE
