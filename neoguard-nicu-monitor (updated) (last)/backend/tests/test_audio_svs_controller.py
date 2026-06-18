"""
Tests for AudioSVSController (MAX98357A I2S Amplifier Driver)
===============================================================

This controller is PREVENTION ONLY. Confirmed apnea is handled by the
separate TerminationActuatorController (see
test_termination_actuator_controller.py) — start_rescue()/stop_rescue() here
are deprecated no-op shims kept only for backward compatibility.

These tests run with SVS_AUDIO_ENABLED unset/false (the safe default in CI
and on the server), so no real audio device is ever opened. They verify the
controller's public interface and no-op safety behaviour.
"""

import pytest
from pi_services.svs.audio_svs_controller import AudioSVSController


@pytest.fixture
def disabled_controller(monkeypatch):
    """Controller in safe no-op mode (SVS_AUDIO_ENABLED=false)."""
    monkeypatch.delenv("SVS_AUDIO_ENABLED", raising=False)
    return AudioSVSController()


class TestSafeNoOpMode:
    """When SVS_AUDIO_ENABLED is not set, the controller must never touch audio hardware."""

    def test_disabled_by_default(self, disabled_controller):
        assert disabled_controller.enabled is False

    def test_start_prevention_is_noop(self, disabled_controller):
        disabled_controller.start_prevention()
        assert disabled_controller.is_running() is False

    def test_start_rescue_is_deprecated_noop(self, disabled_controller):
        """start_rescue() is deprecated — termination now owns confirmed apnea."""
        disabled_controller.start_rescue()
        assert disabled_controller.is_running() is False

    def test_stop_all_safe_when_idle(self, disabled_controller):
        disabled_controller.stop_all()
        assert disabled_controller.is_running() is False

    def test_shutdown_safe_when_idle(self, disabled_controller):
        disabled_controller.shutdown()
        assert disabled_controller.is_running() is False

    def test_stop_prevention_safe_when_idle(self, disabled_controller):
        disabled_controller.stop_prevention()
        assert disabled_controller.is_running() is False

    def test_stop_rescue_safe_when_idle(self, disabled_controller):
        disabled_controller.stop_rescue()
        assert disabled_controller.is_running() is False


class TestConfiguration:
    """Test default waveform parameters and env overrides."""

    def test_default_frequency_range(self, disabled_controller):
        assert disabled_controller.freq_min == 140.0
        assert disabled_controller.freq_max == 170.0

    def test_default_amplitude_range(self, disabled_controller):
        assert disabled_controller.amp_min == 0.08
        assert disabled_controller.amp_max == 0.16

    def test_default_device_id(self, disabled_controller):
        assert disabled_controller.device_id == 1

    def test_set_amplitude_range(self, disabled_controller):
        disabled_controller.set_amplitude_range(0.1, 0.2)
        assert disabled_controller.amp_min == 0.1
        assert disabled_controller.amp_max == 0.2

    def test_set_frequency_range(self, disabled_controller):
        disabled_controller.set_frequency_range(100.0, 200.0)
        assert disabled_controller.freq_min == 100.0
        assert disabled_controller.freq_max == 200.0

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("SVS_AUDIO_ENABLED", "false")
        monkeypatch.setenv("SVS_FREQ_MIN", "100")
        monkeypatch.setenv("SVS_FREQ_MAX", "200")
        monkeypatch.setenv("SVS_AMP_MIN", "0.05")
        monkeypatch.setenv("SVS_AMP_MAX", "0.25")
        monkeypatch.setenv("SVS_AUDIO_DEVICE_ID", "3")
        ctrl = AudioSVSController()
        assert ctrl.freq_min == 100.0
        assert ctrl.freq_max == 200.0
        assert ctrl.amp_min == 0.05
        assert ctrl.amp_max == 0.25
        assert ctrl.device_id == 3


class TestStatus:
    """Test the status() diagnostics dict."""

    def test_status_keys(self, disabled_controller):
        status = disabled_controller.status()
        assert status["svs_audio_enabled"] is False
        assert status["running"] is False
        assert "freq_min" in status
        assert "amp_min" in status


class TestRescueDeprecated:
    """
    start_rescue()/stop_rescue() are deprecated no-op shims. Confirmed apnea
    is handled by TerminationActuatorController, NOT by reusing SVS at a
    stronger amplitude — that previous "Option A" behaviour has been removed.
    """

    def test_start_rescue_does_not_start_audio_thread_even_when_enabled(self, monkeypatch):
        monkeypatch.setenv("SVS_AUDIO_ENABLED", "true")
        ctrl = AudioSVSController()
        ctrl.start_rescue()
        assert ctrl.is_running() is False

    def test_stop_rescue_does_not_affect_running_prevention(self, monkeypatch):
        """stop_rescue() must never stop an active SVS prevention session."""
        monkeypatch.setenv("SVS_AUDIO_ENABLED", "true")
        ctrl = AudioSVSController()
        ctrl._running = True  # simulate an active prevention session
        ctrl.stop_rescue()
        assert ctrl.is_running() is True
        ctrl._running = False  # cleanup (no real thread was started)
