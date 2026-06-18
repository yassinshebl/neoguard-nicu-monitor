import os
from datetime import datetime, timezone
import time
from dotenv import load_dotenv
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
from sim import generate_vitals, generate_environment

load_dotenv()

URL = os.getenv("INFLUXDB_URL") or os.getenv("INFLUX_URL") or "http://localhost:8086"
TOKEN = os.getenv("INFLUXDB_TOKEN") or os.getenv("INFLUX_TOKEN") or ""
ORG = os.getenv("INFLUXDB_ORG") or os.getenv("INFLUX_ORG") or "NeoGuard"
BUCKET = os.getenv("INFLUXDB_BUCKET") or os.getenv("INFLUX_BUCKET") or "sensor_data"
PATIENT_ID = os.getenv("PATIENT_ID", "baby_001")
INCUBATOR_ID = os.getenv("INCUBATOR_ID", "incubator_01")
WRITE_INTERVAL = int(os.getenv("WRITE_INTERVAL_SECONDS", "5"))

client = InfluxDBClient(url=URL, token=TOKEN, org=ORG)
write_api = client.write_api(write_options=SYNCHRONOUS)

while True:
    now = datetime.now(timezone.utc)

    vitals = generate_vitals()
    env = generate_environment()

    vitals_point = (
        Point("physiological_vitals")
        .tag("patient_id", PATIENT_ID)
        .tag("incubator_id", INCUBATOR_ID)
        .field("heart_rate", float(vitals["heart_rate"]))
        .field("spo2", float(vitals["spo2"]))
        .field("respiration_rate", float(vitals["respiration_rate"]))
        .field("skin_temp", float(vitals["skin_temp"]))
        .time(now)
    )

    env_point = (
        Point("incubator_environment")
        .tag("incubator_id", INCUBATOR_ID)
        .field("air_temp", env["air_temp"])
        .field("humidity", env["humidity"])
        .time(now)
    )

    write_api.write(bucket=BUCKET, org=ORG, record=[vitals_point, env_point])

    print("Data written:", vitals)

    time.sleep(WRITE_INTERVAL)