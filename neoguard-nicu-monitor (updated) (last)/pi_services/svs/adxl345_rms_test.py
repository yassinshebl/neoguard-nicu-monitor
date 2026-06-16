"""
ADXL345 Accelerometer — RMS_Z Verification Test
================================================

Reads the ADXL345 accelerometer over I2C (bus 3, address 0x53) and prints:
    - Live RMS_Z value (real-time Z-axis acceleration RMS)
    - Windowed RMS_Z (rolling 1-second window)
    - Estimated dominant frequency (FFT of windowed samples, if enough data)

Hardware:
    ADXL345 accelerometer on I2C bus 3, address 0x53 (AD0 pulled high)
    Connected to the SVS mattress pad to verify vibration delivery.

Usage:
    python adxl345_rms_test.py

Verify first:
    i2cdetect -y 3   → should show 0x53

Dependencies:
    pip install smbus2
"""

import os
import sys
import time
import math
import struct
import logging
from collections import deque

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ── Hardware constants ──────────────────────────────────────────────────────

I2C_BUS = int(os.getenv("ADXL_I2C_BUS", "3"))
ADXL_ADDR = int(os.getenv("ADXL_ADDR", "0x53"), 16)

# ADXL345 register map
_REG_POWER_CTL = 0x2D
_REG_DATA_FORMAT = 0x31
_REG_BW_RATE = 0x2C
_REG_DATAX0 = 0x32     # First of 6 data bytes (X, Y, Z, each 2 bytes LE)

_SCALE_G = 0.004       # 4 mg/LSB in ±16g mode (DATA_FORMAT: full-res, ±16g)

# Sampling
_SAMPLE_RATE_HZ = 100  # ADXL345 output data rate setting (100 Hz = 0x0A)
_WINDOW_SEC = 1.0      # RMS window duration
_WINDOW_SAMPLES = int(_SAMPLE_RATE_HZ * _WINDOW_SEC)
_FFT_MIN_SAMPLES = 64  # Minimum samples before attempting FFT


# ── ADXL345 Driver ──────────────────────────────────────────────────────────

class ADXL345:
    """Minimal ADXL345 driver over smbus2."""

    def __init__(self, bus: int = I2C_BUS, addr: int = ADXL_ADDR):
        self.bus_num = bus
        self.addr = addr
        self._bus = None

    def connect(self) -> bool:
        """Open I2C bus and initialise the sensor. Returns True on success."""
        try:
            import smbus2
            self._bus = smbus2.SMBus(self.bus_num)
        except ImportError:
            logger.error("smbus2 not installed. Run: pip install smbus2")
            return False
        except Exception as e:
            logger.error(f"Cannot open I2C bus {self.bus_num}: {e}")
            return False

        try:
            # Wake sensor (clear sleep bit in POWER_CTL)
            self._bus.write_byte_data(self.addr, _REG_POWER_CTL, 0x08)
            # Set output data rate to 100 Hz
            self._bus.write_byte_data(self.addr, _REG_BW_RATE, 0x0A)
            # Full resolution, ±16g range
            self._bus.write_byte_data(self.addr, _REG_DATA_FORMAT, 0x0B)
            logger.info(
                f"ADXL345 initialised on I2C bus {self.bus_num} addr 0x{self.addr:02X}"
            )
            return True
        except Exception as e:
            logger.error(f"ADXL345 init failed: {e}")
            return False

    def read_xyz(self):
        """
        Read a single XYZ sample.
        Returns (x_g, y_g, z_g) in g, or None on error.
        """
        try:
            data = self._bus.read_i2c_block_data(self.addr, _REG_DATAX0, 6)
            x = struct.unpack("<h", bytes(data[0:2]))[0] * _SCALE_G
            y = struct.unpack("<h", bytes(data[2:4]))[0] * _SCALE_G
            z = struct.unpack("<h", bytes(data[4:6]))[0] * _SCALE_G
            return x, y, z
        except Exception as e:
            logger.error(f"ADXL345 read error: {e}")
            return None

    def close(self):
        if self._bus is not None:
            try:
                self._bus.close()
            except Exception:
                pass
            self._bus = None


# ── RMS calculation ──────────────────────────────────────────────────────────

def _rms(samples: list) -> float:
    """Compute RMS of a list of float values."""
    if not samples:
        return 0.0
    return math.sqrt(sum(v * v for v in samples) / len(samples))


def _dominant_frequency(samples: list, sample_rate: float) -> float | None:
    """
    Estimate dominant frequency using FFT on the Z-axis window.
    Returns the dominant frequency in Hz, or None if too few samples.
    """
    if len(samples) < _FFT_MIN_SAMPLES:
        return None

    try:
        import numpy as np
        arr = np.array(samples, dtype=np.float64)
        arr -= np.mean(arr)  # Remove DC offset
        fft_mag = np.abs(np.fft.rfft(arr))
        freqs = np.fft.rfftfreq(len(arr), d=1.0 / sample_rate)
        # Ignore DC (index 0) and very low frequencies (< 5 Hz)
        valid = freqs >= 5.0
        if not np.any(valid):
            return None
        peak_idx = np.argmax(fft_mag[valid])
        return float(freqs[valid][peak_idx])
    except ImportError:
        return None


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    print()
    print("=" * 60)
    print("  ADXL345 RMS_Z Verification Test")
    print(f"  I2C bus {I2C_BUS}, address 0x{ADXL_ADDR:02X}")
    print("=" * 60)
    print("  Press Ctrl+C to stop.\n")

    sensor = ADXL345(bus=I2C_BUS, addr=ADXL_ADDR)
    if not sensor.connect():
        print(
            f"\n[ERROR] Cannot connect to ADXL345 on bus {I2C_BUS} addr 0x{ADXL_ADDR:02X}.\n"
            f"  Verify with: i2cdetect -y {I2C_BUS}\n"
            f"  Expected: 0x{ADXL_ADDR:02X} should appear in the grid.\n"
        )
        sys.exit(1)

    z_window = deque(maxlen=_WINDOW_SAMPLES)
    sample_times = deque(maxlen=_WINDOW_SAMPLES)
    interval = 1.0 / _SAMPLE_RATE_HZ

    print(f"Sampling at {_SAMPLE_RATE_HZ} Hz (window = {_WINDOW_SEC}s = {_WINDOW_SAMPLES} samples)\n")

    last_print = time.monotonic()

    try:
        while True:
            t_start = time.monotonic()

            xyz = sensor.read_xyz()
            if xyz is not None:
                x_g, y_g, z_g = xyz
                z_window.append(z_g)
                sample_times.append(t_start)

            now = time.monotonic()
            if now - last_print >= _WINDOW_SEC:
                z_list = list(z_window)
                rms_z_instant = abs(z_g) if xyz else 0.0
                rms_z_window = _rms(z_list)
                dom_freq = _dominant_frequency(z_list, _SAMPLE_RATE_HZ)

                print(
                    f"  RMS_Z instant:  {rms_z_instant:.4f} g  |  "
                    f"windowed ({_WINDOW_SEC}s): {rms_z_window:.4f} g  |  "
                    f"dominant freq: {'%.1f Hz' % dom_freq if dom_freq else 'n/a (need more data)'}"
                )
                last_print = now

            # Rate limiting
            elapsed = time.monotonic() - t_start
            sleep_for = interval - elapsed
            if sleep_for > 0:
                time.sleep(sleep_for)

    except KeyboardInterrupt:
        print("\n[STOP] Test stopped by user.")
    finally:
        sensor.close()
        print("[DONE] ADXL345 connection closed.")


if __name__ == "__main__":
    main()
