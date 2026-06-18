"""
NeoGuard — Clean InfluxDB Schema Seed Script
========================================================================

This script does NOT delete or reset any InfluxDB bucket — that is a manual
operation you perform yourself (e.g. deleting the whole bucket and creating
a fresh one in InfluxDB before running this). This script only WRITES one
seed/placeholder point per "clean" measurement to a bucket you've already
prepared, so each measurement gets the correct field types established from
the start (InfluxDB cannot easily change a field's type after the first write).

This can be run from the server (where InfluxDB lives) or from the
Raspberry Pi using the remote InfluxDB URL — it does NOT assume InfluxDB is
local. It reads connection settings from backend/config.py, which in turn
reads them from your .env (INFLUX_URL/INFLUX_TOKEN/INFLUX_ORG/INFLUX_BUCKET,
or the INFLUXDB_* aliases). No credentials are hardcoded here, and none are
printed — only the URL/org/bucket (non-secret) are echoed for confirmation.

Clean measurements seeded by this script
-----------------------------------------
This mirrors the measurements actually read/written by the active backend
code today (backend/db/influx_client.py, backend/db/event_logger.py,
backend/routes/predictions.py), so existing query functions keep working
after running this script against a fresh bucket:

  - patient_info             (not yet queried by any route, but harmless
                               to seed for forward compatibility)
  - physiological_vitals     (read by influx_client.query_latest_sensor_values)
  - incubator_environment    (read by influx_client.query_latest_incubator_values)
  - camera_respiration       (read by influx_client.query_latest_camera_respiration;
                               NOT in the originally requested measurement list,
                               but the active camera respiration service
                               depends on it, so it is included here)
  - apnea_detection_events   (written by influx_client.write_apnea_detection_event)
  - apnea_predictions        (written by routes/predictions.store_prediction_in_influx)
  - sepsis_predictions       (written by routes/predictions.store_prediction_in_influx)
  - system_events            (written by db/event_logger.log_system_event;
                               this is the actuator/state-change audit trail —
                               see "Naming deviations" below)
  - system_status            (read by influx_client.query_latest_system_status)

Naming deviations from the originally requested measurement list
-------------------------------------------------------------------
The request asked for a unified `ml_predictions` measurement and an
`actuator_logs` measurement. The ACTIVE backend code does not use those
names — it uses separate `apnea_predictions`/`sepsis_predictions`
measurements and a generic `system_events` measurement for all state/
actuator transitions. Renaming those would require also rewriting
backend/db/influx_client.py, backend/db/event_logger.py and
backend/routes/predictions.py (a much larger, riskier change than this
script), and would NOT match "Backend query functions still work with
cleaned schema." This script intentionally keeps the names the backend
already uses instead of introducing measurements nothing reads or writes.

Measurements intentionally NOT seeded (legacy/unnecessary, from the old
db_init_jana.py): risk_scores, apnea_events, alert_history,
threshold_settings, and the oxygen_level field. None of these are read by
any active backend route. If your bucket still has them (e.g. from running
the old db_init_jana.py), delete the bucket and recreate it before running
this script, or remove those measurements yourself in the InfluxDB UI/CLI.

Usage
-----
  python db_reset_clean_schema.py
"""

import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))

from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
from backend import config


def build_seed_points(now: datetime) -> list:
    """Build one representative seed point per clean measurement."""
    return [
        Point("patient_info")
        .tag("patient_id", "baby_001")
        .field("name", "Baby 01")
        .field("date_of_birth", "2026-05-01")
        .field("weight_kg", 1.8)
        .time(now),

        Point("physiological_vitals")
        .tag("patient_id", "baby_001")
        .tag("incubator_id", "incubator_01")
        .field("heart_rate", 0.0)
        .field("spo2", 0.0)
        .field("respiration_rate", 0.0)
        .field("skin_temp", 0.0)
        .field("breathing_detected", False)
        .field("time_since_last_breath_sec", 0.0)
        .field("max_pause_sec", 0.0)
        .time(now),

        Point("incubator_environment")
        .tag("incubator_id", "incubator_01")
        .field("air_temp", 0.0)
        .field("humidity", 0.0)
        .field("heater_status", "off")
        .field("humidifier_status", "off")
        .field("fan_status", "off")
        .time(now),

        Point("camera_respiration")
        .tag("patient_id", "baby_001")
        .tag("sensor_id", "camera_rr_01")
        .tag("signal_quality", "unknown")
        .field("mean_rr", 0.0)
        .field("respiration_rate", 0.0)
        .field("time_since_last_breath_sec", 0.0)
        .field("max_pause_sec", 0.0)
        .field("breathing_detected", False)
        .time(now),

        Point("apnea_detection_events")
        .tag("patient_id", "baby_001")
        .tag("detection_class", "no_apnea")
        .tag("severity", "Normal")
        .field("confirmed_apnea", False)
        .field("critical_event", False)
        .field("rescue_action_requested", False)
        .field("is_actionable", False)
        .field("max_pause_sec", 0.0)
        .field("min_hr", -1.0)
        .field("min_spo2", -1.0)
        .field("recommended_action", "")
        .time(now),

        Point("apnea_predictions")
        .tag("patient_id", "baby_001")
        .tag("model_name", "Apnea_RF")
        .tag("model_version", "v1.0")
        .field("prediction", "inter_apnea")
        .field("probability", 0.0)
        .field("status", "Low Risk")
        .field("threshold_used", 0.3)
        .time(now),

        Point("sepsis_predictions")
        .tag("patient_id", "baby_001")
        .tag("model_name", "Sepsis_Ridge")
        .tag("model_version", "v1.0")
        .field("score", 0.0)
        .field("percentage", 0.0)
        .field("risk_level", "Low")
        .field("recommendation", "")
        .time(now),

        Point("system_events")
        .tag("patient_id", "baby_001")
        .tag("event_type", "SYSTEM_INITIALIZED")
        .tag("severity", "Normal")
        .field("message", "Clean schema initialised")
        .field("details_json", "{}")
        .time(now),

        Point("system_status")
        .tag("incubator_id", "incubator_01")
        .field("camera_respiration_status", "offline")
        .field("ppg_status", "offline")
        .field("temperature_sensor_status", "offline")
        .field("database_status", "connected")
        .field("hardware_mode", "simulation")
        .time(now),
    ]


def main():
    if not config.INFLUX_TOKEN:
        raise SystemExit(
            "INFLUX_TOKEN (or INFLUXDB_TOKEN) is not set in your .env — refusing to run."
        )

    print(f"InfluxDB URL:    {config.INFLUX_URL}")
    print(f"InfluxDB Org:    {config.INFLUX_ORG}")
    print(f"InfluxDB Bucket: {config.INFLUX_BUCKET}")
    print()
    print("This script only WRITES seed points — it does not delete anything.")
    print("If you need a clean slate, delete/recreate the bucket in InfluxDB first.")
    print()

    client = InfluxDBClient(url=config.INFLUX_URL, token=config.INFLUX_TOKEN, org=config.INFLUX_ORG)
    write_api = client.write_api(write_options=SYNCHRONOUS)

    now = datetime.now(timezone.utc)
    points = build_seed_points(now)
    write_api.write(bucket=config.INFLUX_BUCKET, org=config.INFLUX_ORG, record=points)

    print(f"Seeded {len(points)} clean-schema measurements in bucket '{config.INFLUX_BUCKET}'.")

    client.close()


if __name__ == "__main__":
    main()
