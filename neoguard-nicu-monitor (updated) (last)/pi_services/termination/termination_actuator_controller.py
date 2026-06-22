"""
NeoGuard Termination Actuator Controller — MAX98357A + VLV101040A LRA
========================================================================

Drives the confirmed-apnea TERMINATION burst. This is NOT SVS.

SVS (AudioSVSController, pi_services/svs/audio_svs_controller.py) is the
PREVENTIVE stochastic vibration used when the ML model predicts medium/high
apnea risk. Termination is the REACTIVE actuator burst fired when apnea is
already confirmed (rule-based detection), independent of SVS.

Hardware:
    Raspberry Pi 5
      -> I2S / ALSA audio output (default device: plughw:2,0)
      -> MAX98357A I2S audio amplifier
      -> OUT+ / OUT- -> VLV101040A LRA actuator (mattress)

Hardware safety constraints (see also docs/run_raspberry_pi.md):
    - The LRA is NEVER wired to Raspberry Pi GPIO directly.
    - The LRA is NEVER driven with DC. The waveform generated here is a pure
      AC sine wave with a ramp-up/ramp-down envelope (no DC offset).
    - Software amplitude is hard-capped at 0.20 (see AMPLITUDE_HARD_CAP).
      Anything above that is rejected before a WAV file is ever written.

How it plays audio:
    A short mono 16-bit PCM WAV file containing the AC sine burst is written
    to a temp file, played with the system `aplay` ALSA CLI tool, and deleted
    afterwards. Playback runs in a daemon thread so start_termination() never
    blocks the caller (the apnea prevention/rescue state machine).

Defaults (all env-configurable, mirrored in backend/neoguard_config.py):
    TERMINATION_ENABLED          false  (master switch — must be true on the Pi)
    TERMINATION_ALSA_DEVICE      plughw:2,0
    TERMINATION_FREQUENCY_HZ     250.0
    TERMINATION_DURATION_SEC     4.0
    TERMINATION_AMPLITUDE        0.18   (hard cap: 0.20)
    TERMINATION_SAMPLE_RATE      48000
    TERMINATION_RAMP_MS          100.0

CLI usage (manual hardware test on the Pi):
    TERMINATION_ENABLED=true python -m pi_services.termination.termination_actuator_controller \\
        --device plughw:2,0 --freq 250 --amp 0.15 --duration 4

HARDWARE HONESTY NOTE:
    This software assumes the termination amplifier is routed to the selected
    ALSA device or is otherwise physically isolated/enabled. If all MAX98357A
    amplifiers share the same I2S bus without channel/enable separation, all
    connected LRAs — prevention AND termination — may receive the same burst.
    Selecting a different ALSA device here does NOT guarantee electrical
    isolation unless the hardware actually provides it.
"""

import os
import sys
import time
import math
import wave
import struct
import logging
import tempfile
import threading
import subprocess

logger = logging.getLogger(__name__)


def _env_bool(key: str, default: bool) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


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


def _env_str(key: str, default: str) -> str:
    val = os.getenv(key)
    return val.strip() if val else default


# ─── Hard safety limits ──────────────────────────────────────────────────────

AMPLITUDE_HARD_CAP = 0.20


def validate_termination_params(freq_hz: float, amplitude: float, duration_sec: float) -> None:
    """
    Validate termination waveform parameters. Raises ValueError on any
    violation. Used both at config load time and before every playback.
    """
    if freq_hz is None or freq_hz <= 0:
        raise ValueError(f"Termination frequency must be > 0 Hz (got {freq_hz})")
    if duration_sec is None or duration_sec <= 0:
        raise ValueError(f"Termination duration must be > 0 sec (got {duration_sec})")
    if amplitude is None or amplitude <= 0:
        raise ValueError(f"Termination amplitude must be > 0 (got {amplitude})")
    if amplitude > AMPLITUDE_HARD_CAP:
        raise ValueError(
            f"Termination amplitude {amplitude} exceeds hard safety cap "
            f"{AMPLITUDE_HARD_CAP} — refusing to generate waveform."
        )


def generate_termination_wav(
    path: str,
    freq_hz: float,
    amplitude: float,
    duration_sec: float,
    sample_rate: int,
    ramp_ms: float,
) -> None:
    """
    Generate a mono 16-bit PCM WAV file containing a pure AC sine burst with
    a linear ramp-up/ramp-down envelope (no DC offset, no DC bias).

    Raises ValueError if any parameter fails validate_termination_params().
    """
    validate_termination_params(freq_hz, amplitude, duration_sec)

    n_samples = max(1, int(sample_rate * duration_sec))
    ramp_samples = int(sample_rate * (max(ramp_ms, 0.0) / 1000.0))
    ramp_samples = min(ramp_samples, n_samples // 2)

    scale = amplitude * 32767.0
    frames = bytearray()

    for i in range(n_samples):
        t = i / sample_rate
        value = math.sin(2 * math.pi * freq_hz * t)

        if ramp_samples > 0:
            if i < ramp_samples:
                env = i / ramp_samples
            elif i >= n_samples - ramp_samples:
                env = (n_samples - 1 - i) / ramp_samples
            else:
                env = 1.0
        else:
            env = 1.0

        sample = value * env * scale
        sample = max(-32768.0, min(32767.0, sample))
        frames += struct.pack("<h", int(sample))

    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))


class TerminationActuatorController:
    """
    Confirmed-apnea TERMINATION burst controller (MAX98357A + VLV101040A LRA).

    Thread-safe: start_termination()/stop_termination() can be called from
    any thread. Playback runs in a dedicated daemon thread via an `aplay`
    subprocess so the caller (apnea prevention state machine) never blocks.
    """

    def __init__(self):
        self.enabled: bool = _env_bool("TERMINATION_ENABLED", False)
        self.alsa_device: str = _env_str("TERMINATION_ALSA_DEVICE", "plughw:2,0")
        self.frequency_hz: float = _env_float("TERMINATION_FREQUENCY_HZ", 250.0)
        self.duration_sec: float = _env_float("TERMINATION_DURATION_SEC", 4.0)
        self.amplitude: float = _env_float("TERMINATION_AMPLITUDE", 0.18)
        self.sample_rate: int = _env_int("TERMINATION_SAMPLE_RATE", 48000)
        self.ramp_ms: float = _env_float("TERMINATION_RAMP_MS", 100.0)
        physical_pin = _env_int("GPIO_PIN_TERMINATION_ENABLE", 22)
        self.gpio_pin: int = 25 if physical_pin == 22 else physical_pin
        svs_physical_pin = _env_int("GPIO_PIN_SVS_ENABLE", 15)
        self.svs_gpio_pin: int = 22 if svs_physical_pin == 15 else svs_physical_pin

        self._running: bool = False
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()

        if not self.enabled:
            logger.info(
                "[TERMINATION] TERMINATION_ENABLED=false — controller is in safe no-op mode."
            )

    # ── Public API ───────────────────────────────────────────────────────────

    def start_termination(
        self,
        freq_hz: float | None = None,
        amplitude: float | None = None,
        duration_sec: float | None = None,
    ) -> None:
        """
        Start a termination burst. Non-blocking — generates the WAV and
        launches `aplay` in a daemon thread, then returns immediately.
        """
        if not self.enabled:
            logger.info(
                "[TERMINATION] start_termination() called but TERMINATION_ENABLED=false — skipping."
            )
            return

        freq_hz = self.frequency_hz if freq_hz is None else freq_hz
        amplitude = self.amplitude if amplitude is None else amplitude
        duration_sec = self.duration_sec if duration_sec is None else duration_sec

        try:
            validate_termination_params(freq_hz, amplitude, duration_sec)
        except ValueError as e:
            logger.error(f"[TERMINATION] Refusing to start — invalid parameters: {e}")
            return

        with self._lock:
            if self._running:
                logger.warning("[TERMINATION] Already running, ignoring start_termination().")
                return
            self._running = True

        self._thread = threading.Thread(
            target=self._playback_thread,
            args=(freq_hz, amplitude, duration_sec),
            daemon=True,
            name="termination-actuator",
        )
        self._thread.start()
        logger.warning(
            f"[TERMINATION] Termination burst started — device={self.alsa_device}, "
            f"freq={freq_hz} Hz, amp={amplitude}, duration={duration_sec}s"
        )

    def stop_termination(self) -> None:
        """Stop a running termination burst, if any. Idempotent."""
        with self._lock:
            if not self._running:
                return
            self._running = False
            process = self._process

        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=2.0)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass

        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

        logger.info("[TERMINATION] Termination burst stopped.")

    def stop_all(self) -> None:
        """Emergency stop — alias for stop_termination()."""
        self.stop_termination()

    def shutdown(self) -> None:
        """Safe shutdown: stop any active burst. Idempotent."""
        logger.info("[TERMINATION] Shutdown requested")
        self.stop_all()
        logger.info("[TERMINATION] Shutdown complete")

    def is_running(self) -> bool:
        """Return True if a termination burst is currently playing."""
        return self._running

    # ── Internal playback thread ────────────────────────────────────────────

    def _playback_thread(self, freq_hz: float, amplitude: float, duration_sec: float) -> None:
        wav_path = None
        try:
            fd, wav_path = tempfile.mkstemp(prefix="neoguard_termination_", suffix=".wav")
            os.close(fd)

            generate_termination_wav(
                wav_path, freq_hz, amplitude, duration_sec, self.sample_rate, self.ramp_ms
            )

            # Enable the termination amplifier via GPIO, and ensure SVS amplifiers are disabled
            try:
                import RPi.GPIO as GPIO
                try:
                    GPIO.setmode(GPIO.BCM)
                except Exception:
                    pass
                # Disable SVS
                GPIO.setup(self.svs_gpio_pin, GPIO.OUT)
                GPIO.output(self.svs_gpio_pin, GPIO.LOW)
                
                # Enable termination
                GPIO.setup(self.gpio_pin, GPIO.OUT)
                GPIO.output(self.gpio_pin, GPIO.HIGH)
                logger.info(
                    f"[TERMINATION] Enabled termination amplifier via GPIO {self.gpio_pin} "
                    f"and forced SVS BCM {self.svs_gpio_pin} LOW"
                )
            except Exception as e:
                logger.error(f"[TERMINATION] Failed to set termination enable pin {self.gpio_pin} HIGH or SVS LOW: {e}")

            cmd = ["aplay", "-q", "-D", self.alsa_device, wav_path]
            logger.info(f"[TERMINATION] Playing: {' '.join(cmd)}")

            with self._lock:
                self._process = subprocess.Popen(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
                )
            process = self._process

            _, stderr = process.communicate()
            if process.returncode not in (0, None) and self._running:
                logger.error(
                    f"[TERMINATION] aplay exited with code {process.returncode}: "
                    f"{stderr.decode(errors='replace') if stderr else ''}"
                )
            else:
                logger.info("[TERMINATION] Termination burst playback completed.")

        except FileNotFoundError:
            logger.error(
                "[TERMINATION] 'aplay' not found. Install ALSA tools: "
                "sudo apt install -y alsa-utils"
            )
        except Exception as e:
            logger.error(f"[TERMINATION] Playback error: {e}")
        finally:
            # Disable the termination amplifier via GPIO
            try:
                import RPi.GPIO as GPIO
                try:
                    GPIO.setmode(GPIO.BCM)
                except Exception:
                    pass
                GPIO.setup(self.gpio_pin, GPIO.OUT)
                GPIO.output(self.gpio_pin, GPIO.LOW)
                logger.info(f"[TERMINATION] Disabled termination amplifier via GPIO {self.gpio_pin}")
            except Exception as e:
                logger.error(f"[TERMINATION] Failed to set termination enable pin {self.gpio_pin} LOW: {e}")

            with self._lock:
                self._running = False
                self._process = None
            if wav_path is not None:
                try:
                    os.remove(wav_path)
                except OSError:
                    pass

    # ── Status / diagnostics ────────────────────────────────────────────────

    def status(self) -> dict:
        """Return a status dict for logging / system health endpoint."""
        return {
            "termination_enabled": self.enabled,
            "running": self._running,
            "alsa_device": self.alsa_device,
            "frequency_hz": self.frequency_hz,
            "duration_sec": self.duration_sec,
            "amplitude": self.amplitude,
            "ramp_ms": self.ramp_ms,
        }


# ── Convenience singleton ────────────────────────────────────────────────────

_termination_controller: TerminationActuatorController | None = None


def get_termination_controller() -> TerminationActuatorController:
    """Return the module-level singleton (lazily created)."""
    global _termination_controller
    if _termination_controller is None:
        _termination_controller = TerminationActuatorController()
    return _termination_controller


# ── CLI entry point ──────────────────────────────────────────────────────────

def _main():
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    parser = argparse.ArgumentParser(
        description="NeoGuard termination actuator manual test (MAX98357A + VLV101040A LRA)"
    )
    parser.add_argument("--device", default=None, help="ALSA device (default: TERMINATION_ALSA_DEVICE env or plughw:2,0)")
    parser.add_argument("--freq", type=float, default=None, help="Frequency in Hz")
    parser.add_argument("--amp", type=float, default=None, help="Amplitude (0-0.20)")
    parser.add_argument("--duration", type=float, default=None, help="Duration in seconds")
    args = parser.parse_args()

    ctrl = TerminationActuatorController()

    if not ctrl.enabled:
        print(
            "[TERMINATION] TERMINATION_ENABLED is not set to true — refusing to play. "
            "Run with: TERMINATION_ENABLED=true python -m "
            "pi_services.termination.termination_actuator_controller ..."
        )
        sys.exit(1)

    if args.device:
        ctrl.alsa_device = args.device
    freq = args.freq if args.freq is not None else ctrl.frequency_hz
    amp = args.amp if args.amp is not None else ctrl.amplitude
    duration = args.duration if args.duration is not None else ctrl.duration_sec

    try:
        validate_termination_params(freq, amp, duration)
    except ValueError as e:
        print(f"[TERMINATION] Invalid parameters: {e}")
        sys.exit(1)

    print(
        f"[TERMINATION] Playing termination burst: device={ctrl.alsa_device}, "
        f"freq={freq} Hz, amp={amp}, duration={duration}s"
    )
    ctrl.start_termination(freq_hz=freq, amplitude=amp, duration_sec=duration)
    time.sleep(duration + 0.5)
    ctrl.stop_termination()
    print("[TERMINATION] Done.")


if __name__ == "__main__":
    _main()
