"""
NeoGuard InfluxDB Event Logger
==============================

Provides functionality to write system events (state machine triggers,
actuator changes, alarms) to InfluxDB, and retrieve them for UI display.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from influxdb_client import Point
from influxdb_client.client.write_api import SYNCHRONOUS
from backend import config
from backend.db import influx_client

logger = logging.getLogger(__name__)


def log_system_event(
    patient_id: str,
    event_type: str,
    severity: str,
    message: str,
    details: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Writes a system event to InfluxDB under the 'system_events' measurement.

    Args:
        patient_id: Target patient identifier.
        event_type: The event type name (e.g. 'VIBRATION_ON', 'TEMP_WARNING_HIGH').
        severity: Severity level ('Normal', 'Warning', 'High', 'Critical').
        message: Human-readable explanation of the event.
        details: Extra key-value metadata to store as JSON.
    """
    try:
        client = influx_client.get_influx_client()
        write_api = client.write_api(write_options=SYNCHRONOUS)
        now = datetime.now(timezone.utc)

        details_dict = details or {}
        details_json = json.dumps(details_dict)

        point = (
            Point("system_events")
            .tag("patient_id", patient_id)
            .tag("event_type", event_type)
            .tag("severity", severity)
            .field("message", message)
            .field("details_json", details_json)
            .time(now)
        )

        write_api.write(
            bucket=config.INFLUX_BUCKET,
            org=config.INFLUX_ORG,
            record=point,
        )
        client.close()
        logger.info(f"[EVENT-LOG] Recorded '{event_type}' ({severity}) for {patient_id}: {message}")
        return True

    except Exception as e:
        logger.error(f"[EVENT-LOG] Failed to write event to InfluxDB: {e}")
        return False


def query_system_events(
    patient_id: str,
    limit: int = 50,
    start_range: str = "-24h",
) -> List[Dict[str, Any]]:
    """
    Retrieves system events for a patient from InfluxDB.

    Args:
        patient_id: Target patient identifier.
        limit: Max number of events to return.
        start_range: InfluxDB flux range start (default last 24 hours).
    """
    events = []
    try:
        client = influx_client.get_influx_client()
        query_api = client.query_api()

        query = f'''
        from(bucket: "{config.INFLUX_BUCKET}")
          |> range(start: {start_range})
          |> filter(fn: (r) => r._measurement == "system_events")
          |> filter(fn: (r) => r.patient_id == "{patient_id}")
          |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
          |> sort(columns: ["_time"], desc: true)
          |> limit(n: {limit})
        '''

        tables = query_api.query(query, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")

                details_json = vals.get("details_json", "{}")
                try:
                    details = json.loads(details_json)
                except Exception:
                    details = {}

                events.append({
                    "timestamp": t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val),
                    "patient_id": vals.get("patient_id"),
                    "event_type": vals.get("event_type"),
                    "severity": vals.get("severity"),
                    "message": vals.get("message"),
                    "details": details,
                })

        client.close()

    except Exception as e:
        logger.error(f"[EVENT-LOG] Failed to query events from InfluxDB: {e}")

    return events
