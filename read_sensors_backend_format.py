import time
from datetime import datetime, timezone

import board
import busio
import adafruit_sht31d

from smbus2 import SMBus
import numpy as np


PATIENT_ID = "baby_001"

MAX30102_ADDRESS = 0x57


# =========================
# SHT31 SETUP
# =========================

def setup_sht31():
    i2c = busio.I2C(board.SCL, board.SDA)
    return adafruit_sht31d.SHT31D(i2c)


def read_sht31(sht31):
    temperature = float(sht31.temperature)
    humidity = float(sht31.relative_humidity)
    return temperature, humidity


# =========================
# MAX30102 BASIC DRIVER
# =========================

class MAX30102Reader:
    def __init__(self, bus_number=1, address=MAX30102_ADDRESS):
        self.bus = SMBus(bus_number)
        self.address = address
        self.setup_sensor()

    def write_register(self, register, value):
        self.bus.write_byte_data(self.address, register, value)

    def read_register(self, register):
        return self.bus.read_byte_data(self.address, register)

    def setup_sensor(self):
        # Reset sensor
        self.write_register(0x09, 0x40)
        time.sleep(0.1)

        # FIFO config
        self.write_register(0x08, 0x4F)

        # Mode config: SpO2 mode = Red + IR
        self.write_register(0x09, 0x03)

        # SpO2 config:
        # ADC range, sample rate, pulse width
        self.write_register(0x0A, 0x27)

        # LED pulse amplitudes
        self.write_register(0x0C, 0x24)  # Red LED
        self.write_register(0x0D, 0x24)  # IR LED

        # Clear FIFO pointers
        self.write_register(0x04, 0x00)  # FIFO write pointer
        self.write_register(0x05, 0x00)  # overflow counter
        self.write_register(0x06, 0x00)  # FIFO read pointer

    def read_fifo_sample(self):
        """
        Reads one RED + IR sample from MAX30102 FIFO.
        Each sample has 6 bytes:
        3 bytes RED, 3 bytes IR.
        """
        data = self.bus.read_i2c_block_data(self.address, 0x07, 6)

        red = ((data[0] << 16) | (data[1] << 8) | data[2]) & 0x3FFFF
        ir = ((data[3] << 16) | (data[4] << 8) | data[5]) & 0x3FFFF

        return red, ir

    def read_samples(self, sample_count=300, delay=0.01):
        red_values = []
        ir_values = []

        start_time = time.time()

        for _ in range(sample_count):
            red, ir = self.read_fifo_sample()
            red_values.append(red)
            ir_values.append(ir)
            time.sleep(delay)

        elapsed_time = time.time() - start_time

        # Real sample rate is not exactly 100 because I2C reading takes time
        actual_sample_rate = sample_count / elapsed_time

        return np.array(red_values), np.array(ir_values), actual_sample_rate

    def close(self):
        self.bus.close()


# =========================
# SIMPLE ESTIMATION FUNCTIONS
# =========================

def estimate_heart_rate(ir_values, sample_rate=100):
    """
    More stable prototype HR estimation.
    Not medical-grade.
    """
    ir = np.array(ir_values)

    if len(ir) < 150:
        return None

    signal = ir - np.mean(ir)

    signal_range = np.max(signal) - np.min(signal)

    # Weak signal: finger missing or poor contact
    if signal_range < 2000:
        return None

    # Very unstable / saturated signal
    if np.mean(ir) < 30000 or np.mean(ir) > 220000:
        return None

    threshold = np.mean(signal) + 0.7 * np.std(signal)

    peaks = []

    for i in range(1, len(signal) - 1):
        is_peak = (
            signal[i] > threshold
            and signal[i] > signal[i - 1]
            and signal[i] > signal[i + 1]
        )

        if is_peak:
            # Minimum distance between beats
            # 0.35 sec means max HR around 171 bpm
            if len(peaks) == 0 or (i - peaks[-1]) > int(0.35 * sample_rate):
                peaks.append(i)

    if len(peaks) < 3:
        return None

    intervals = np.diff(peaks) / sample_rate

    # Remove weird intervals
    intervals = intervals[(intervals > 0.35) & (intervals < 1.5)]

    if len(intervals) < 2:
        return None

    avg_interval = np.median(intervals)
    heart_rate = 60 / avg_interval

    if heart_rate < 45 or heart_rate > 180:
        return None

    return round(float(heart_rate), 1)


def estimate_spo2(red_values, ir_values):
    """
    More stable prototype SpO2 estimation.
    Not medical-grade.
    """
    red = np.array(red_values)
    ir = np.array(ir_values)

    red_dc = np.mean(red)
    ir_dc = np.mean(ir)

    red_ac = np.std(red)
    ir_ac = np.std(ir)

    if red_dc < 30000 or ir_dc < 30000:
        return None

    if red_dc > 220000 or ir_dc > 220000:
        return None

    if red_ac < 100 or ir_ac < 100:
        return None

    ratio = (red_ac / red_dc) / (ir_ac / ir_dc)

    if ratio <= 0 or ratio > 2:
        return None

    spo2 = 110 - 25 * ratio

    # For prototype: reject unrealistic values
    if spo2 < 85 or spo2 > 100:
        return None

    return round(float(spo2), 1)


# =========================
# BACKEND FORMAT
# =========================

def make_sensor_data(sensor_id, sensor_type, reading, unit, sensor_state="Active"):
    return {
        "measurement": "sensor_data",
        "sensor_id": sensor_id,
        "patient_id": PATIENT_ID,
        "sensor_type": sensor_type,
        "reading": None if reading is None else float(reading),
        "unit": unit,
        "sensor_state": sensor_state,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


def main():
    print("Starting sensor test...")
    print("This prints readings in the same format expected by your backend.")
    print("Press Ctrl+C to stop.\n")

    sht31 = setup_sht31()
    max30102 = MAX30102Reader()

    try:
        last_valid_hr = None
        last_valid_spo2 = None

        hr_error_count = 0
        spo2_error_count = 0

        last_ir_mean = None
        stabilizing_count = 0

        while True:
            temperature, humidity = read_sht31(sht31)

            red_values, ir_values, actual_sample_rate = max30102.read_samples(
                sample_count=300,
                delay=0.01
            )

            current_ir_mean = float(np.mean(ir_values))

            finger_changed = False

            if last_ir_mean is not None:
                change_ratio = abs(current_ir_mean - last_ir_mean) / last_ir_mean

                if change_ratio > 0.08:
                    finger_changed = True

            last_ir_mean = current_ir_mean

            if finger_changed:
                print("Finger/contact changed. Resetting HR and waiting for signal to stabilize...")

                last_valid_hr = None
                last_valid_spo2 = None

                hr_error_count = 0
                spo2_error_count = 0

                stabilizing_count = 0
            else:
                stabilizing_count += 1

            # Only calculate HR/SpO2 after signal is stable for a bit
            if stabilizing_count < 3:
                heart_rate = None
                spo2 = None
                hr_state = "Stabilizing"
                spo2_state = "Stabilizing"
            else:
                heart_rate = estimate_heart_rate(ir_values, sample_rate=actual_sample_rate)
                spo2 = estimate_spo2(red_values, ir_values)

                # Reject sudden impossible jumps
                if heart_rate is not None and last_valid_hr is not None:
                    if abs(heart_rate - last_valid_hr) > 25:
                        heart_rate = None

                if spo2 is not None and last_valid_spo2 is not None:
                    if abs(spo2 - last_valid_spo2) > 5:
                        spo2 = None

            # Update last valid and apply smoothing if the signal is stable
            if stabilizing_count >= 3:
                # Update last valid values
                if heart_rate is not None:
                    last_valid_hr = heart_rate

                if spo2 is not None:
                    last_valid_spo2 = spo2

                # Heart Rate smoothing
                if heart_rate is not None:
                    last_valid_hr = heart_rate
                    hr_error_count = 0
                    hr_state = "Active"
                else:
                    hr_error_count += 1

                    if last_valid_hr is not None and hr_error_count <= 3:
                        heart_rate = last_valid_hr
                        hr_state = "Active"
                    else:
                        heart_rate = None
                        hr_state = "Error"

                # SpO2 smoothing
                if spo2 is not None:
                    last_valid_spo2 = spo2
                    spo2_error_count = 0
                    spo2_state = "Active"
                else:
                    spo2_error_count += 1

                    if last_valid_spo2 is not None and spo2_error_count <= 3:
                        spo2 = last_valid_spo2
                        spo2_state = "Active"
                    else:
                        spo2 = None
                        spo2_state = "Error"


            readings = [
                make_sensor_data(
                    sensor_id="sensor_hr_01",
                    sensor_type="Heart Rate",
                    reading=heart_rate,
                    unit="bpm",
                    sensor_state=hr_state
                ),
                make_sensor_data(
                    sensor_id="sensor_spo2_01",
                    sensor_type="SpO2",
                    reading=spo2,
                    unit="%",
                    sensor_state=spo2_state
                ),
                make_sensor_data(
                    sensor_id="sensor_temp_01",
                    sensor_type="Temperature",
                    reading=temperature,
                    unit="°C",
                    sensor_state="Active"
                )
            ]

            print("=" * 70)
            print(f"Raw RED avg: {np.mean(red_values):.0f}")
            print(f"Raw IR avg : {np.mean(ir_values):.0f}")
            print(f"Sample rate: {actual_sample_rate:.1f} Hz")
            print(f"Humidity   : {humidity:.2f}%")
            print("-" * 70)

            for item in readings:
                print(item)

            time.sleep(3)

    except KeyboardInterrupt:
        print("\nStopped by user.")

    finally:
        max30102.close()


if __name__ == "__main__":
    main()
