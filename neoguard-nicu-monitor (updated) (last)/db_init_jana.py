import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from datetime import datetime, timezone
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
from backend import config

# InfluxDB connection settings — read from env/config, never hardcoded.
URL = config.INFLUX_URL
TOKEN = config.INFLUX_TOKEN
ORG = config.INFLUX_ORG
BUCKET = config.INFLUX_BUCKET

if not TOKEN:
    raise SystemExit(
        "INFLUX_TOKEN (or INFLUXDB_TOKEN) is not set in your .env — refusing to run."
    )

client = InfluxDBClient(url=URL, token=TOKEN, org=ORG)
write_api = client.write_api(write_options=SYNCHRONOUS)

now = datetime.now(timezone.utc)

points = [
    # 1. Patient information
    Point("patient_info")
    .tag("patient_id", "baby_001")
    .field("name", "Baby 01")
    .field("gender", "Female")
    .field("weight_kg", 1.8)
    .field("date_of_birth", "2026-05-01")
    .field("current_status", "stable")
    .time(now),

    # 2. Baby physiological vitals
    Point("physiological_vitals")
    .tag("patient_id", "baby_001")
    .tag("incubator_id", "incubator_01")
    .field("heart_rate", 145)
    .field("spo2", 96)
    .field("respiration_rate", 42)
    .field("skin_temp", 36.7)
    .time(now),

    # 3. Incubator environment
    Point("incubator_environment")
    .tag("incubator_id", "incubator_01")
    .field("air_temp", 32.5)
    .field("humidity", 55.0)
    .field("oxygen_level", 21.0)
    .field("heater_status", "off")
    .time(now),

    # 4. Risk scores
    Point("risk_scores")
    .tag("patient_id", "baby_001")
    .tag("incubator_id", "incubator_01")
    .tag("model_version", "xgboost_v1")
    .field("sepsis_risk", 0.18)
    .field("apnea_risk", 0.12)
    .field("overall_status", "green")
    .field("confidence_score", 0.91)
    .time(now),

    # 5. Apnea events
    Point("apnea_events")
    .tag("patient_id", "baby_001")
    .tag("incubator_id", "incubator_01")
    .field("pause_duration_sec", 0)
    .field("spo2_before", 96)
    .field("spo2_after", 96)
    .field("recovered", True)
    .field("event_status", "no_apnea")
    .time(now),

    # 6. Actuator logs
    Point("actuator_logs")
    .tag("patient_id", "baby_001")
    .tag("incubator_id", "incubator_01")
    .field("actuator_type", "vibration_motor")
    .field("action", "off")
    .field("duration_sec", 0)
    .field("intensity", 0)
    .field("reason", "system_initialization")
    .time(now),

    # 7. Alert history
    Point("alert_history")
    .tag("patient_id", "baby_001")
    .tag("incubator_id", "incubator_01")
    .field("alert_type", "none")
    .field("severity", "green")
    .field("message", "System initialized successfully")
    .field("acknowledged", False)
    .time(now),

    # 8. Threshold settings
    Point("threshold_settings")
    .tag("patient_id", "baby_001")
    .tag("incubator_id", "incubator_01")
    .field("apnea_threshold_sec", 10)
    .field("spo2_low_threshold", 90)
    .field("sepsis_yellow_threshold", 0.40)
    .field("sepsis_red_threshold", 0.70)
    .field("oxygen_low_threshold", 19.5)
    .field("last_edited_by", "admin")
    .time(now),

    # 9. System status
    Point("system_status")
    .tag("incubator_id", "incubator_01")
    .field("camera_respiration_status", "online")
    .field("ppg_status", "online")
    .field("temperature_sensor_status", "online")
    .field("database_status", "connected")
    .field("hardware_mode", "simulation")
    .time(now),
]

write_api.write(bucket=BUCKET, org=ORG, record=points)

print("All measurements created successfully in bucket:", BUCKET)

client.close()