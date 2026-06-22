"""
NeoGuard SVS Audio Controller — MAX98357A I2S Amplifier Driver
==============================================================

Controls 4 x MAX98357A I2S audio amplifier boards connected to Raspberry Pi 5
via I2S, each driving one LRA (Linear Resonant Actuator) prevention mattress pad.

This controller is PREVENTION-ONLY. SVS (Smart Vibratory Stimulation) is the
preventive stochastic vibration used when the ML model predicts medium/high
apnea risk. It is NOT used for confirmed apnea.

Confirmed apnea is handled by a separate, independent controller:
    pi_services/termination/termination_actuator_controller.py
        (MAX98357A + VLV101040A LRA, fixed-frequency burst)
See that module's docstring for the termination/"rescue" behaviour.
start_rescue()/stop_rescue() are kept here only as deprecated no-op shims for
backward compatibility — they do NOT drive any actuator.

Hardware:
    Raspberry Pi 5
      -> I2S audio (BCM GPIO 18/19/20/21)
      -> 4 x MAX98357A audio amplifier boards
      -> 4 x LRA prevention actuators in mattress

The waveform is stochastic: frequency and amplitude are randomised in short
chunks to produce a naturalistic, non-repetitive vibratory stimulus.

Waveform parameters (all env-configurable):
    FREQ_MIN / FREQ_MAX: 140 – 170 Hz (default)
    AMP_MIN  / AMP_MAX:  0.08 – 0.16  (default, fraction of full scale)
    SVS_AUDIO_DEVICE_ID: sounddevice output device index (default 1)

Usage:
    controller = AudioSVSController()
    controller.start_prevention()   # begins continuous stochastic vibration
    ...
    controller.stop_prevention()    # stops cleanly

Environment variables:
    SVS_AUDIO_ENABLED     true/false  (master switch, default false on server)
    SVS_AUDIO_DEVICE_ID   int         (sounddevice device index, default 1)
    SVS_FREQ_MIN          float       (min vibration frequency Hz, default 140)
    SVS_FREQ_MAX          float       (max vibration frequency Hz, default 170)
    SVS_AMP_MIN            float       (min amplitude 0–1, default 0.08)
    SVS_AMP_MAX            float       (max amplitude 0–1, default 0.16)
"""

import os
import time
import logging
import threading
import random

import numpy as np

logger = logging.getLogger(__name__)


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default


def _env_bool(key: str, default: bool) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


# ─── Default waveform parameters ────────────────────────────────────────────

_SAMPLE_RATE = 44100       # Hz — standard audio sample rate
_CHUNK_SEC = 0.05          # seconds per stochastic chunk (50 ms)
_CHUNK_SAMPLES = int(_SAMPLE_RATE * _CHUNK_SEC)


class AudioSVSController:
    """
    Stochastic vibratory stimulation via MAX98357A I2S audio amplifiers.

    PREVENTION ONLY. Confirmed apnea is handled by the separate
    TerminationActuatorController (pi_services/termination/), not by this
    class — see the module docstring.

    Thread-safe: start_prevention() and stop_prevention() can be called from
    any thread. The audio output runs in a dedicated daemon thread.
    """

    def __init__(self):
        self.enabled: bool = _env_bool("SVS_AUDIO_ENABLED", False)
        self.device_id: int = _env_int("SVS_AUDIO_DEVICE_ID", 1)
        physical_pin = _env_int("GPIO_PIN_SVS_ENABLE", 15)
        self.gpio_pin: int = 22 if physical_pin == 15 else physical_pin
        term_physical_pin = _env_int("GPIO_PIN_TERMINATION_ENABLE", 22)
        self.term_gpio_pin: int = 25 if term_physical_pin == 22 else term_physical_pin

        self.freq_min: float = _env_float("SVS_FREQ_MIN", 140.0)
        self.freq_max: float = _env_float("SVS_FREQ_MAX", 170.0)
        self.amp_min: float = _env_float("SVS_AMP_MIN", 0.08)
        self.amp_max: float = _env_float("SVS_AMP_MAX", 0.16)

        self._running: bool = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

        # Current waveform state (updated by _audio_thread)
        self._current_freq: float = (self.freq_min + self.freq_max) / 2
        self._current_amp: float = (self.amp_min + self.amp_max) / 2
        self._phase: float = 0.0

        if not self.enabled:
            logger.info(
                "[SVS-AUDIO] SVS_AUDIO_ENABLED=false — controller is in safe no-op mode."
            )

    # ── Public API ────────────────────────────────────────────────────────────

    def start_prevention(self):
        """Start continuous stochastic vibration output on all LRA channels."""
        if not self.enabled:
            logger.info("[SVS-AUDIO] start_prevention() called but SVS_AUDIO_ENABLED=false — skipping.")
            return

        # Enable the SVS amplifiers via GPIO, and ensure termination amplifier is disabled
        try:
            import RPi.GPIO as GPIO
            try:
                GPIO.setmode(GPIO.BCM)
            except Exception:
                pass
            # Disable termination
            GPIO.setup(self.term_gpio_pin, GPIO.OUT)
            GPIO.output(self.term_gpio_pin, GPIO.LOW)
            
            # Enable SVS
            GPIO.setup(self.gpio_pin, GPIO.OUT)
            GPIO.output(self.gpio_pin, GPIO.HIGH)
            logger.info(
                f"[SVS-AUDIO] Enabled SVS amplifiers via GPIO {self.gpio_pin} "
                f"and forced termination BCM {self.term_gpio_pin} LOW"
            )
        except Exception as e:
            logger.error(f"[SVS-AUDIO] Failed to set SVS enable pin {self.gpio_pin} HIGH or termination LOW: {e}")

        with self._lock:
            if self._running:
                logger.warning("[SVS-AUDIO] Already running, ignoring start_prevention().")
                return
            self._running = True

        self._thread = threading.Thread(
            target=self._audio_thread, daemon=True, name="svs-audio"
        )
        self._thread.start()
        logger.info(
            f"[SVS-AUDIO] Prevention started — device={self.device_id}, "
            f"freq=[{self.freq_min},{self.freq_max}] Hz, "
            f"amp=[{self.amp_min},{self.amp_max}]"
        )

    def stop_prevention(self):
        """Stop the vibration output cleanly."""
        with self._lock:
            if not self._running:
                return
            self._running = False

        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

        # Disable the SVS amplifiers via GPIO
        try:
            import RPi.GPIO as GPIO
            try:
                GPIO.setmode(GPIO.BCM)
            except Exception:
                pass
            GPIO.setup(self.gpio_pin, GPIO.OUT)
            GPIO.output(self.gpio_pin, GPIO.LOW)
            logger.info(f"[SVS-AUDIO] Disabled SVS amplifiers via GPIO {self.gpio_pin}")
        except Exception as e:
            logger.error(f"[SVS-AUDIO] Failed to set SVS enable pin {self.gpio_pin} LOW: {e}")

        logger.info("[SVS-AUDIO] Prevention stopped.")

    def start_rescue(self):
        """
        DEPRECATED no-op. Confirmed-apnea response is no longer handled by
        AudioSVSController — use
        pi_services.termination.termination_actuator_controller.TerminationActuatorController.start_termination()
        instead. Kept only so old callers don't hard-crash.
        """
        logger.warning(
            "[SVS-AUDIO] start_rescue() is deprecated and is now a no-op. "
            "Confirmed apnea is handled by TerminationActuatorController, not SVS."
        )

    def stop_rescue(self):
        """DEPRECATED no-op — see start_rescue()."""
        logger.warning(
            "[SVS-AUDIO] stop_rescue() is deprecated and is now a no-op. "
            "Confirmed apnea is handled by TerminationActuatorController, not SVS."
        )

    def stop_all(self):
        """Emergency stop: halt prevention output."""
        self.stop_prevention()

    def shutdown(self):
        """Safe shutdown: stop any active output. Idempotent."""
        logger.info("[SVS-AUDIO] Shutdown requested")
        self.stop_all()
        logger.info("[SVS-AUDIO] Shutdown complete")

    def is_running(self) -> bool:
        """Return True if prevention vibration output is currently active."""
        return self._running

    def set_amplitude_range(self, amp_min: float, amp_max: float):
        """Update the prevention amplitude range at runtime (takes effect on next chunk)."""
        self.amp_min = float(amp_min)
        self.amp_max = float(amp_max)
        logger.info(f"[SVS-AUDIO] Amplitude range updated: [{self.amp_min}, {self.amp_max}]")

    def set_frequency_range(self, freq_min: float, freq_max: float):
        """Update the frequency range at runtime (takes effect on next chunk)."""
        self.freq_min = float(freq_min)
        self.freq_max = float(freq_max)
        logger.info(f"[SVS-AUDIO] Frequency range updated: [{self.freq_min}, {self.freq_max}] Hz")

    # ── Internal audio thread ─────────────────────────────────────────────────

    def _audio_thread(self):
        """
        Runs in a daemon thread while _running is True.

        Generates short stochastic sinusoidal chunks and writes them to
        the sounddevice output stream.  Frequency and amplitude are
        randomised each chunk to produce naturalistic SVS stimulation.
        """
        try:
            import sounddevice as sd
        except ImportError:
            logger.error(
                "[SVS-AUDIO] sounddevice not installed. "
                "Run: sudo apt install portaudio19-dev && pip install sounddevice"
            )
            self._running = False
            return

        try:
            stream = sd.OutputStream(
                samplerate=_SAMPLE_RATE,
                channels=1,
                dtype="float32",
                device=self.device_id,
                blocksize=_CHUNK_SAMPLES,
            )
            stream.start()
            logger.info(f"[SVS-AUDIO] Audio stream opened on device {self.device_id}")
        except Exception as e:
            logger.error(f"[SVS-AUDIO] Failed to open audio stream: {e}")
            self._running = False
            return

        t_index = np.arange(_CHUNK_SAMPLES, dtype=np.float64)

        try:
            while self._running:
                # Randomise frequency and amplitude for each chunk
                freq = random.uniform(self.freq_min, self.freq_max)
                amp = random.uniform(self.amp_min, self.amp_max)

                # Generate sinusoidal chunk with phase continuity (avoids clicks)
                chunk = amp * np.sin(
                    2 * np.pi * freq * t_index / _SAMPLE_RATE + self._phase
                ).astype(np.float32)

                # Advance phase to avoid discontinuity at chunk boundary
                self._phase += 2 * np.pi * freq * _CHUNK_SAMPLES / _SAMPLE_RATE
                self._phase %= 2 * np.pi

                self._current_freq = freq
                self._current_amp = amp

                stream.write(chunk)

        except Exception as e:
            logger.error(f"[SVS-AUDIO] Stream error: {e}")
        finally:
            try:
                # Write a short silence buffer before stopping to avoid pops
                silence = np.zeros(_CHUNK_SAMPLES, dtype=np.float32)
                stream.write(silence)
                stream.stop()
                stream.close()
            except Exception:
                pass
            logger.info("[SVS-AUDIO] Audio stream closed.")
            self._running = False

    # ── Status / diagnostics ─────────────────────────────────────────────────

    def status(self) -> dict:
        """Return a status dict for logging / system health endpoint."""
        return {
            "svs_audio_enabled": self.enabled,
            "running": self._running,
            "device_id": self.device_id,
            "freq_min": self.freq_min,
            "freq_max": self.freq_max,
            "amp_min": self.amp_min,
            "amp_max": self.amp_max,
            "current_freq": round(self._current_freq, 1),
            "current_amp": round(self._current_amp, 4),
        }


# ── Convenience singleton ────────────────────────────────────────────────────

_svs_controller: AudioSVSController | None = None


def get_svs_controller() -> AudioSVSController:
    """Return the module-level singleton (lazily created)."""
    global _svs_controller
    if _svs_controller is None:
        _svs_controller = AudioSVSController()
    return _svs_controller


# ── Quick self-test ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    print(f"[SVS-AUDIO] Self-test: playing stochastic SVS for {duration}s ...")

    ctrl = AudioSVSController()
    ctrl.enabled = True  # Override for test
    ctrl.start_prevention()
    time.sleep(duration)
    ctrl.stop_prevention()
    print("[SVS-AUDIO] Self-test complete.")
