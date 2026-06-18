"""
Tests for TerminationActuatorController (MAX98357A + VLV101040A LRA)
========================================================================

These tests run with TERMINATION_ENABLED unset/false (the safe default in CI
and on the server), so `aplay` is never actually invoked. They also test the
standalone WAV-generation helper directly, including the hard amplitude cap.
"""

import os
import wave
import struct

import pytest

from pi_services.termination.termination_actuator_controller import (
    TerminationActuatorController,
    generate_termination_wav,
    validate_termination_params,
    AMPLITUDE_HARD_CAP,
)


@pytest.fixture
def disabled_controller(monkeypatch):
    """Controller in safe no-op mode (TERMINATION_ENABLED=false)."""
    monkeypatch.delenv("TERMINATION_ENABLED", raising=False)
    return TerminationActuatorController()


class TestSafeNoOpMode:
    """When TERMINATION_ENABLED is not set, aplay must never be invoked."""

    def test_disabled_by_default(self, disabled_controller):
        assert disabled_controller.enabled is False

    def test_start_termination_does_not_call_aplay(self, disabled_controller, monkeypatch):
        called = {"popen": False}

        def fake_popen(*args, **kwargs):
            called["popen"] = True
            raise AssertionError("aplay should not be invoked when disabled")

        monkeypatch.setattr("subprocess.Popen", fake_popen)
        disabled_controller.start_termination()
        assert disabled_controller.is_running() is False
        assert called["popen"] is False

    def test_stop_termination_safe_when_idle(self, disabled_controller):
        disabled_controller.stop_termination()
        assert disabled_controller.is_running() is False

    def test_stop_all_safe_when_idle(self, disabled_controller):
        disabled_controller.stop_all()
        assert disabled_controller.is_running() is False

    def test_shutdown_safe_when_idle(self, disabled_controller):
        disabled_controller.shutdown()
        assert disabled_controller.is_running() is False


class TestConfiguration:
    """Test default waveform parameters and env overrides."""

    def test_default_alsa_device(self, disabled_controller):
        assert disabled_controller.alsa_device == "plughw:2,0"

    def test_default_frequency(self, disabled_controller):
        assert disabled_controller.frequency_hz == 250.0

    def test_default_duration(self, disabled_controller):
        assert disabled_controller.duration_sec == 4.0

    def test_default_amplitude(self, disabled_controller):
        assert disabled_controller.amplitude == 0.18

    def test_default_sample_rate(self, disabled_controller):
        assert disabled_controller.sample_rate == 48000

    def test_default_ramp_ms(self, disabled_controller):
        assert disabled_controller.ramp_ms == 100.0

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("TERMINATION_ENABLED", "false")
        monkeypatch.setenv("TERMINATION_ALSA_DEVICE", "plughw:1,0")
        monkeypatch.setenv("TERMINATION_FREQUENCY_HZ", "300")
        monkeypatch.setenv("TERMINATION_DURATION_SEC", "2")
        monkeypatch.setenv("TERMINATION_AMPLITUDE", "0.1")
        monkeypatch.setenv("TERMINATION_SAMPLE_RATE", "44100")
        monkeypatch.setenv("TERMINATION_RAMP_MS", "50")
        ctrl = TerminationActuatorController()
        assert ctrl.alsa_device == "plughw:1,0"
        assert ctrl.frequency_hz == 300.0
        assert ctrl.duration_sec == 2.0
        assert ctrl.amplitude == 0.1
        assert ctrl.sample_rate == 44100
        assert ctrl.ramp_ms == 50.0


class TestStatus:
    def test_status_keys(self, disabled_controller):
        status = disabled_controller.status()
        assert status["termination_enabled"] is False
        assert status["running"] is False
        assert status["alsa_device"] == "plughw:2,0"
        assert status["frequency_hz"] == 250.0
        assert status["duration_sec"] == 4.0
        assert status["amplitude"] == 0.18
        assert status["ramp_ms"] == 100.0


class TestAmplitudeValidation:
    """Hard safety cap: amplitude must be > 0 and <= 0.20."""

    def test_cap_value(self):
        assert AMPLITUDE_HARD_CAP == 0.20

    def test_valid_amplitude_passes(self):
        validate_termination_params(250.0, 0.18, 4.0)  # should not raise

    def test_amplitude_at_cap_passes(self):
        validate_termination_params(250.0, 0.20, 4.0)  # should not raise

    def test_amplitude_above_cap_rejected(self):
        with pytest.raises(ValueError):
            validate_termination_params(250.0, 0.21, 4.0)

    def test_zero_amplitude_rejected(self):
        with pytest.raises(ValueError):
            validate_termination_params(250.0, 0.0, 4.0)

    def test_negative_amplitude_rejected(self):
        with pytest.raises(ValueError):
            validate_termination_params(250.0, -0.1, 4.0)

    def test_zero_frequency_rejected(self):
        with pytest.raises(ValueError):
            validate_termination_params(0.0, 0.1, 4.0)

    def test_zero_duration_rejected(self):
        with pytest.raises(ValueError):
            validate_termination_params(250.0, 0.1, 0.0)

    def test_start_termination_refuses_excess_amplitude(self, monkeypatch):
        monkeypatch.setenv("TERMINATION_ENABLED", "true")
        ctrl = TerminationActuatorController()
        ctrl.amplitude = 0.5  # above hard cap
        ctrl.start_termination()
        assert ctrl.is_running() is False


class TestWavGeneration:
    """Test the generated WAV file: mono, 16-bit, correct sample rate, pure AC."""

    def test_creates_wav_file(self, tmp_path):
        path = str(tmp_path / "burst.wav")
        generate_termination_wav(path, 250.0, 0.18, 0.5, 48000, 100.0)
        assert os.path.exists(path)

    def test_mono_16bit_correct_rate(self, tmp_path):
        path = str(tmp_path / "burst.wav")
        generate_termination_wav(path, 250.0, 0.18, 0.5, 48000, 100.0)
        with wave.open(path, "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2  # 16-bit
            assert wf.getframerate() == 48000

    def test_correct_sample_count(self, tmp_path):
        path = str(tmp_path / "burst.wav")
        duration = 0.5
        sample_rate = 48000
        generate_termination_wav(path, 250.0, 0.18, duration, sample_rate, 100.0)
        with wave.open(path, "rb") as wf:
            assert wf.getnframes() == int(sample_rate * duration)

    def test_waveform_is_ac_not_dc_biased(self, tmp_path):
        """Mean of the waveform must be ~0 (AC), not offset (DC)."""
        path = str(tmp_path / "burst.wav")
        generate_termination_wav(path, 250.0, 0.18, 0.5, 48000, 0.0)
        with wave.open(path, "rb") as wf:
            n = wf.getnframes()
            raw = wf.readframes(n)
        samples = struct.unpack(f"<{n}h", raw)
        mean = sum(samples) / len(samples)
        # Mean should be close to zero relative to peak amplitude.
        peak = 0.18 * 32767.0
        assert abs(mean) < 0.05 * peak

    def test_waveform_amplitude_within_envelope(self, tmp_path):
        path = str(tmp_path / "burst.wav")
        amplitude = 0.18
        generate_termination_wav(path, 250.0, amplitude, 0.5, 48000, 100.0)
        with wave.open(path, "rb") as wf:
            n = wf.getnframes()
            raw = wf.readframes(n)
        samples = struct.unpack(f"<{n}h", raw)
        peak_expected = amplitude * 32767.0
        assert max(abs(s) for s in samples) <= peak_expected + 1  # rounding slack

    def test_generation_rejects_excess_amplitude(self, tmp_path):
        path = str(tmp_path / "burst.wav")
        with pytest.raises(ValueError):
            generate_termination_wav(path, 250.0, 0.5, 0.5, 48000, 100.0)
        assert not os.path.exists(path)

    def test_ramp_reduces_edge_amplitude(self, tmp_path):
        """With a ramp, the very first sample should be much quieter than the peak."""
        path = str(tmp_path / "burst.wav")
        generate_termination_wav(path, 250.0, 0.18, 1.0, 48000, 100.0)
        with wave.open(path, "rb") as wf:
            n = wf.getnframes()
            raw = wf.readframes(n)
        samples = struct.unpack(f"<{n}h", raw)
        peak = 0.18 * 32767.0
        assert abs(samples[0]) < 0.1 * peak
