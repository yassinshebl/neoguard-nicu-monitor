import os
import time
import threading
from datetime import datetime, timezone

from dotenv import load_dotenv
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

import numpy as np

try:
    import requests
except ImportError:
    requests = None

from read_sensors_backend_format import (
    setup_sht31,
    read_sht31,
    MAX30102Reader,
    estimate_heart_rate,
    estimate_spo2,
)


load_dotenv()

INFLUX_URL = os.getenv("INFLUX_URL")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN")
INFLUX_ORG = os.getenv("INFLUX_ORG", "incubator")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "neonatal_icu_db")
PATIENT_ID = os.getenv("PATIENT_ID", "baby_001")
NEOGUARD_API_URL = os.getenv("NEOGUARD_API_URL", "http://localhost:8000")


def _post_live_detection(hr, spo2, pause_sec=0.0):
    """Post live sensor readings to the local apnea detection endpoint (non-blocking)."""
    if requests is None:
        return
    try:
        url = f"{NEOGUARD_API_URL}/api/patients/{PATIENT_ID}/apnea-detection/live"
        payload = {
            "time_since_last_breath_sec": pause_sec,
            "max_pause_sec": pause_sec,
            "heart_rate": hr,
            "spo2": spo2,
        }
        resp = requests.post(url, json=payload, timeout=2.0)
        if resp.status_code == 200:
            data = resp.json()
            det_class = data.get("detection_class", "unknown")
            if det_class != "no_apnea":
                print(f"  ⚠ Detection: {det_class} — {data.get('severity', '')}")
    except Exception as e:
        # Never let detection failure block sensor writes
        print(f"  [DETECT] API unreachable: {e}")


def write_sensor_data(write_api, sensor_id, sensor_type, reading, unit, sensor_state):
    """
    Write one sensor_data point to InfluxDB.
    This matches your backend sensor_data format.
    """

    # InfluxDB fields cannot be None.
    # So if reading is None, we write -1.0 and keep sensor_state as Error/Stabilizing.
    safe_reading = float(reading) if reading is not None else -1.0

    point = (
        Point("sensor_data")
        .tag("sensor_id", sensor_id)
        .tag("patient_id", PATIENT_ID)
        .field("sensor_type", sensor_type)
        .field("reading", safe_reading)
        .field("unit", unit)
        .field("sensor_state", sensor_state)
        .time(datetime.now(timezone.utc))
    )

    write_api.write(
        bucket=INFLUX_BUCKET,
        org=INFLUX_ORG,
        record=point
    )


def write_incubator_data(write_api, temperature, humidity):
    """
    Write SHT31 environment readings to incubator measurement.
    Humidity belongs in incubator, not sensor_data.
    Oxygen is fixed to 21.0 until you add an oxygen sensor.
    """

    point = (
        Point("incubator")
        .tag("incubator_id", "inc_A")
        .field("status", "Active")
        .field("temperature", float(temperature))
        .field("humidity", float(humidity))
        .field("patient_id", PATIENT_ID)
        .field("user_id", "doc_001")
        .time(datetime.now(timezone.utc))
    )

    write_api.write(
        bucket=INFLUX_BUCKET,
        org=INFLUX_ORG,
        record=point
    )


def main():
    print("Starting Raspberry Pi → InfluxDB sensor writer...")
    print(f"InfluxDB URL: {INFLUX_URL}")
    print(f"Org: {INFLUX_ORG}")
    print(f"Bucket: {INFLUX_BUCKET}")
    print(f"Patient ID: {PATIENT_ID}")
    print("Press Ctrl+C to stop.\n")

    if not INFLUX_URL or not INFLUX_TOKEN:
        raise ValueError("Missing INFLUX_URL or INFLUX_TOKEN in .env file.")

    sht31 = setup_sht31()
    max30102 = MAX30102Reader()

    client = InfluxDBClient(
        url=INFLUX_URL,
        token=INFLUX_TOKEN,
        org=INFLUX_ORG
    )

    write_api = client.write_api(write_options=SYNCHRONOUS)

    last_valid_hr = None
    last_valid_spo2 = None

    hr_error_count = 0
    spo2_error_count = 0

    last_ir_mean = None
    stabilizing_count = 0

    try:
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

            if stabilizing_count < 3:
                heart_rate = None
                spo2 = None
                hr_state = "Stabilizing"
                spo2_state = "Stabilizing"

            else:
                heart_rate = estimate_heart_rate(
                    ir_values,
                    sample_rate=actual_sample_rate
                )

                spo2 = estimate_spo2(
                    red_values,
                    ir_values
                )

                # Reject sudden HR jumps
                if heart_rate is not None and last_valid_hr is not None:
                    if abs(heart_rate - last_valid_hr) > 25:
                        heart_rate = None

                # Reject sudden SpO2 jumps
                if spo2 is not None and last_valid_spo2 is not None:
                    if abs(spo2 - last_valid_spo2) > 5:
                        spo2 = None

                # HR smoothing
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

            write_sensor_data(
                write_api,
                sensor_id="sensor_hr_01",
                sensor_type="Heart Rate",
                reading=heart_rate,
                unit="bpm",
                sensor_state=hr_state
            )

            write_sensor_data(
                write_api,
                sensor_id="sensor_spo2_01",
                sensor_type="SpO2",
                reading=spo2,
                unit="%",
                sensor_state=spo2_state
            )

            write_sensor_data(
                write_api,
                sensor_id="sensor_temp_01",
                sensor_type="Temperature",
                reading=temperature,
                unit="°C",
                sensor_state="Active"
            )

            write_incubator_data(
                write_api,
                temperature=temperature,
                humidity=humidity
            )

            print("=" * 70)
            print(f"HR          : {heart_rate} bpm | {hr_state}")
            print(f"SpO2        : {spo2}% | {spo2_state}")
            print(f"Temperature : {temperature:.2f} °C")
            print(f"Humidity    : {humidity:.2f}%")
            print(f"Sample rate : {actual_sample_rate:.1f} Hz")
            print("Written to InfluxDB.")

            # Fire-and-forget live detection post
            threading.Thread(
                target=_post_live_detection,
                args=(heart_rate, spo2, 0.0),
                daemon=True,
            ).start()

            time.sleep(3)

    except KeyboardInterrupt:
        print("\nStopped by user.")

    finally:
        max30102.close()
        client.close()


if __name__ == "__main__":
    main()
