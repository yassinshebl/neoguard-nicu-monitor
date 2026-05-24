from flask import Flask, jsonify
from flask_cors import CORS
from influxdb_client import InfluxDBClient

app = Flask(__name__)
CORS(app)

# Current InfluxDB settings
URL = "http://localhost:8086"
TOKEN = "S1Pyz6S1VzvKOfaf-xDtku89NhT5L3qc6PC13xwT4K_K-vH_RJulJteT0rHWb1eJ_wIXoRq-7PL0v2Tk2DLXpw=="
ORG = "NeoGuard"
BUCKET = "sensor_data"


def get_client():
    return InfluxDBClient(url=URL, token=TOKEN, org=ORG)


def query_latest(query_api, measurement, tag_key=None, tag_value=None):
    tag_filter = ""
    if tag_key and tag_value:
        tag_filter = f'|> filter(fn: (r) => r.{tag_key} == "{tag_value}")'

    query = f'''
    from(bucket: "{BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "{measurement}")
      {tag_filter}
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''

    tables = query_api.query(query, org=ORG)

    for table in tables:
        for record in table.records:
            return record.values

    return None


def build_status(heart_rate, spo2, skin_temp, resp_rate):
    if spo2 < 90 or heart_rate < 100 or heart_rate > 180 or skin_temp < 35.5 or skin_temp > 38.5 or resp_rate < 20:
        return "EMERGENCY"

    if spo2 < 94 or skin_temp < 36.0 or skin_temp > 38.0 or resp_rate < 30:
        return "WARNING"

    return "STABLE"


@app.route("/api/health", methods=["GET"])
def health():
    try:
        client = get_client()
        health_status = client.health()
        client.close()

        return jsonify({
            "status": "healthy",
            "influxdb": health_status.status,
            "org": ORG,
            "bucket": BUCKET
        })

    except Exception as e:
        return jsonify({
            "status": "unhealthy",
            "error": str(e)
        }), 500


@app.route("/api/patients", methods=["GET"])
def patients():
    try:
        client = get_client()
        query_api = client.query_api()

        vitals = query_latest(
            query_api,
            measurement="physiological_vitals",
            tag_key="patient_id",
            tag_value="baby_01"
        )

        environment = query_latest(
            query_api,
            measurement="incubator_environment",
            tag_key="incubator_id",
            tag_value="incubator_01"
        )

        client.close()

        if not vitals:
            return jsonify([])

        heart_rate = int(vitals.get("heart_rate", 140))
        spo2 = int(vitals.get("spo2", 97))
        resp_rate = int(vitals.get("respiration_rate", 45))
        skin_temp = float(vitals.get("skin_temp", 36.8))

        air_temp = 34.0
        humidity = 60
        oxygen_level = 21.0

        if environment:
            air_temp = float(environment.get("air_temp", 34.0))
            humidity = int(environment.get("humidity", 60))
            oxygen_level = float(environment.get("oxygen_level", 21.0))

        status = build_status(heart_rate, spo2, skin_temp, resp_rate)

        baby = {
            "id": "baby_01",
            "name": "Baby 01",
            "vibrationActivity": 5,
            "heartRate": heart_rate,
            "spO2": spo2,
            "temperature": skin_temp,
            "respRate": resp_rate,
            "status": status,
            "thresholds": {
                "vibrationLimit": 20
            },
            "incubatorReadings": {
                "temp": air_temp,
                "humidity": humidity,
                "oxygen": oxygen_level
            },
            "sensors": {
                "respiratory": True,
                "heartRate": True,
                "temperature": True
            },
            "history": [
                {
                    "time": "Now",
                    "heartRate": heart_rate,
                    "spO2": spo2,
                    "temp": skin_temp
                }
            ]
        }

        return jsonify([baby])

    except Exception as e:
        print("Error in /api/patients:", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/alerts", methods=["GET"])
def alerts():
    try:
        client = get_client()
        query_api = client.query_api()

        vitals = query_latest(
            query_api,
            measurement="physiological_vitals",
            tag_key="patient_id",
            tag_value="baby_01"
        )

        client.close()

        if not vitals:
            return jsonify([])

        heart_rate = int(vitals.get("heart_rate", 140))
        spo2 = int(vitals.get("spo2", 97))
        resp_rate = int(vitals.get("respiration_rate", 45))
        skin_temp = float(vitals.get("skin_temp", 36.8))

        status = build_status(heart_rate, spo2, skin_temp, resp_rate)

        if status == "STABLE":
            return jsonify([])

        message = "Warning condition detected."
        alert_type = "VITALS"

        if spo2 < 90:
            message = "Critical oxygen saturation drop detected."
        elif heart_rate < 100 or heart_rate > 180:
            message = "Abnormal heart rate detected."
        elif resp_rate < 20:
            message = "Possible apnea / low respiration rate detected."
            alert_type = "VIBRATION"
        elif skin_temp < 35.5 or skin_temp > 38.5:
            message = "Critical skin temperature detected."

        return jsonify([
            {
                "id": "alert_live_001",
                "patientId": "baby_01",
                "type": alert_type,
                "message": message,
                "timestamp": "Live",
                "severity": status
            }
        ])

    except Exception as e:
        print("Error in /api/alerts:", e)
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    print("Starting NeoGuard API Server...")
    print(f"InfluxDB: {URL}")
    print(f"ORG: {ORG}")
    print(f"BUCKET: {BUCKET}")
    app.run(debug=True, port=5000)