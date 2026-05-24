from datetime import datetime, timezone
import time
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
from sim import generate_vitals, generate_environment

URL = "http://localhost:8086"
TOKEN = "S1Pyz6S1VzvKOfaf-xDtku89NhT5L3qc6PC13xwT4K_K-vH_RJulJteT0rHWb1eJ_wIXoRq-7PL0v2Tk2DLXpw=="
ORG = "NeoGuard"
BUCKET = "sensor_data"


client = InfluxDBClient(url=URL, token=TOKEN, org=ORG)
write_api = client.write_api(write_options=SYNCHRONOUS)

while True:
    now = datetime.now(timezone.utc)

    vitals = generate_vitals()
    env = generate_environment()

    vitals_point = (
        Point("physiological_vitals")
        .tag("patient_id", "baby_01")
        .tag("incubator_id", "incubator_01")
        .field("heart_rate", vitals["heart_rate"])
        .field("spo2", vitals["spo2"])
        .field("respiration_rate", vitals["respiration_rate"])
        .field("skin_temp", vitals["skin_temp"])
        .time(now)
    )

    env_point = (
        Point("incubator_environment")
        .tag("incubator_id", "incubator_01")
        .field("air_temp", env["air_temp"])
        .field("humidity", env["humidity"])
        .field("oxygen_level", env["oxygen_level"])
        .time(now)
    )

    write_api.write(bucket=BUCKET, org=ORG, record=[vitals_point, env_point])

    print("Data written:", vitals)

    time.sleep(5)  # every 5 seconds