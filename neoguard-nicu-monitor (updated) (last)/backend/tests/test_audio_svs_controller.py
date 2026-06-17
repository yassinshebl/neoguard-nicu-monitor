"""
Tests for AudioSVSController (MAX98357A I2S Amplifier Driver)
===============================================================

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

    def test_start_rescue_is_noop(self, disabled_controller):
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
        assert status["mode"] is None
        assert "freq_min" in status
        assert "amp_min" in status


class TestRescueAmplitudeProfile:
    """Rescue mode reuses the prevention LRAs at a stronger amplitude (Option A)."""

    def test_rescue_amplitude_stronger_than_prevention(self, disabled_controller):
        amp_min_prev, amp_max_prev = disabled_controller._amplitude_range_for("prevention")
        amp_min_rescue, amp_max_rescue = disabled_controller._amplitude_range_for("rescue")
        assert amp_min_rescue >= amp_min_prev
        assert amp_max_rescue >= amp_max_prev

    def test_rescue_amplitude_capped_at_one(self, disabled_controller):
        disabled_controller.set_amplitude_range(0.9, 0.99)
        _, amp_max_rescue = disabled_controller._amplitude_range_for("rescue")
        assert amp_max_rescue <= 1.0
