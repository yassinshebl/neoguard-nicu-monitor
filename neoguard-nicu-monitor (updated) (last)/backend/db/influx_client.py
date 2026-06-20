import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import logging
from typing import Optional
from datetime import datetime, timezone
from influxdb_client import InfluxDBClient
from backend import config
from backend.neoguard_config import cfg

logger = logging.getLogger(__name__)


def _escape_flux_string(value: str) -> str:
    """
    Escape a tag value for safe interpolation inside a double-quoted Flux
    string literal. Prevents an embedded quote/backslash in a tag value
    (patient_id, source, timeline_id) from breaking the query.
    """
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def _demo_filter_lines(source_filter: Optional[str], timeline_id: Optional[str]) -> str:
    """
    Build the optional demo Flux filter lines for a window query.

    - If neither filter is given → LIVE mode: exclude seeded demo / test points
      so live ML, detection and charts never read committee-demo data. Real
      live rows carry no `source`/`test_mode` tag, so their results are
      unchanged (the exclusion only drops seeded demo/test rows).
    - If a filter is given → DEMO mode: include ONLY rows matching that exact
      source and/or timeline_id (one specific seeded demo run).
    """
    lines: list[str] = []
    if source_filter is None and timeline_id is None:
        demo_src = _escape_flux_string(cfg.DEMO_SOURCE_TAG)
        lines.append(
            f'  |> filter(fn: (r) => not exists r["source"] or r["source"] != "{demo_src}")'
        )
        lines.append(
            '  |> filter(fn: (r) => not exists r["test_mode"] or r["test_mode"] != "true")'
        )
    else:
        if source_filter is not None:
            lines.append(
                f'  |> filter(fn: (r) => r["source"] == "{_escape_flux_string(source_filter)}")'
            )
        if timeline_id is not None:
            lines.append(
                f'  |> filter(fn: (r) => r["timeline_id"] == "{_escape_flux_string(timeline_id)}")'
            )
    return "\n".join(lines)


# Live-only exclusion lines for "latest" reads (never used for demo ML). Keeps
# normal latest/live vitals from showing seeded committee-demo points as if
# they were current live sensor readings.
_LIVE_EXCLUDE_DEMO = (
    f'  |> filter(fn: (r) => not exists r["source"] or r["source"] != "{_escape_flux_string(cfg.DEMO_SOURCE_TAG)}")\n'
    '  |> filter(fn: (r) => not exists r["test_mode"] or r["test_mode"] != "true")'
)


def _apply_freshness(result: dict) -> None:
    """
    Mutate `result` in place: classify result["timestamp"] as
    present/stale/missing using cfg.VITALS_FRESHNESS_WINDOW_SEC, and null out
    the core vitals fields (heart_rate/spo2/respiration_rate/skin_temp) if
    stale. The timestamp itself is always kept (useful for debugging).
    """
    timestamp = result.get("timestamp")
    if not timestamp:
        result["data_status"] = "missing"
        return

    try:
        t_val = datetime.fromisoformat(timestamp)
        if t_val.tzinfo is None:
            t_val = t_val.replace(tzinfo=timezone.utc)
        age_sec = (datetime.now(timezone.utc) - t_val).total_seconds()
    except (ValueError, TypeError):
        # Unparseable timestamp — treat conservatively as stale rather than
        # silently trusting it.
        result["data_status"] = "stale"
        for key in ("heart_rate", "spo2", "respiration_rate", "skin_temp"):
            result[key] = None
        return

    if age_sec > cfg.VITALS_FRESHNESS_WINDOW_SEC:
        result["data_status"] = "stale"
        for key in ("heart_rate", "spo2", "respiration_rate", "skin_temp"):
            result[key] = None
    else:
        result["data_status"] = "present"

def get_influx_client():
    """Create and return an InfluxDBClient instance."""
    return InfluxDBClient(
        url=config.INFLUX_URL,
        token=config.INFLUX_TOKEN,
        org=config.INFLUX_ORG
    )

def query_latest_sensor_values(patient_id: str) -> dict:
    """
    Queries latest vitals for a patient.
    Checks 'physiological_vitals' first, then falls back to 'sensor_data'.
    """
    client = get_influx_client()
    query_api = client.query_api()
    
    pid = _escape_flux_string(patient_id)

    # 1. Try physiological_vitals first (used by simulations / data_writer.py).
    # Live latest must never surface seeded committee-demo / test points as a
    # current live reading, so demo/test rows are excluded here (Phase 4).
    query_vitals = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "physiological_vitals")
      |> filter(fn: (r) => r.patient_id == "{pid}")
{_LIVE_EXCLUDE_DEMO}
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> group()
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''

    
    result = {
        "patient_id": patient_id,
        "timestamp": None,
        "heart_rate": None,
        "spo2": None,
        "respiration_rate": None,
        "skin_temp": None,
        # Camera respiration fields — populated from camera_respiration measurement
        "time_since_last_breath_sec": None,
        "max_pause_sec": None,
        "breathing_detected": None,
        "signal_quality": None,
        "mean_rr": None,
    }
    
    try:
        tables = query_api.query(query_vitals, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                # Parse timestamp
                time_val = vals.get("_time")
                if time_val:
                    result["timestamp"] = time_val.isoformat() if hasattr(time_val, "isoformat") else str(time_val)
                
                result["heart_rate"] = float(vals.get("heart_rate")) if vals.get("heart_rate") is not None else None
                result["spo2"] = float(vals.get("spo2")) if vals.get("spo2") is not None else None
                result["respiration_rate"] = float(vals.get("respiration_rate")) if vals.get("respiration_rate") is not None else None
                result["skin_temp"] = float(vals.get("skin_temp")) if vals.get("skin_temp") is not None else None
                break
    except Exception as e:
        logger.warning(f"Error querying physiological_vitals: {e}")

    # 2. If no data, fallback to sensor_data (used by sensor_writer_influx.py)
    if result["timestamp"] is None:
        query_sensor = f'''
        from(bucket: "{config.INFLUX_BUCKET}")
          |> range(start: -24h)
          |> filter(fn: (r) => r._measurement == "sensor_data")
          |> filter(fn: (r) => r.patient_id == "{pid}")
{_LIVE_EXCLUDE_DEMO}
          |> sort(columns: ["_time"], desc: true)
          |> limit(n: 20)
        '''
        try:
            tables = query_api.query(query_sensor, org=config.INFLUX_ORG)
            # Group by sensor_type and get the most recent reading
            types_found = {}
            newest_time = None
            
            for table in tables:
                for record in table.records:
                    vals = record.values
                    s_type = vals.get("sensor_type")
                    reading = vals.get("reading")
                    time_val = vals.get("_time")
                    
                    if s_type and reading is not None and s_type not in types_found:
                        types_found[s_type] = float(reading)
                        if newest_time is None or (time_val and time_val > newest_time):
                            newest_time = time_val
            
            if types_found:
                if newest_time:
                    result["timestamp"] = newest_time.isoformat() if hasattr(newest_time, "isoformat") else str(newest_time)
                else:
                    result["timestamp"] = datetime.now(timezone.utc).isoformat()
                    
                # Normalize types to fields
                # "Heart Rate" -> heart_rate
                # "SpO2" -> spo2
                # "Temperature" -> skin_temp
                result["heart_rate"] = types_found.get("Heart Rate")
                result["spo2"] = types_found.get("SpO2")
                result["skin_temp"] = types_found.get("Temperature")
                
                # Check for -1.0 write from Pi sensor error state and map to None
                for key in ["heart_rate", "spo2", "skin_temp"]:
                    if result[key] == -1.0:
                        result[key] = None
                        
        except Exception as e:
            logger.error(f"Error querying fallback sensor_data: {e}")

    client.close()

    # Enrich with latest camera respiration data. The camera has its own
    # timestamp, independent from the PPG/SHT31 vitals timestamp above — if
    # the PPG is fresh but the camera has stopped, the camera fields must
    # still be nulled instead of showing an old respiration reading as live.
    try:
        cam = query_latest_camera_respiration(patient_id)
        cam_is_fresh = False
        if cam and cam.get("timestamp"):
            try:
                cam_t = datetime.fromisoformat(cam["timestamp"])
                if cam_t.tzinfo is None:
                    cam_t = cam_t.replace(tzinfo=timezone.utc)
                cam_age_sec = (datetime.now(timezone.utc) - cam_t).total_seconds()
                cam_is_fresh = cam_age_sec <= cfg.VITALS_FRESHNESS_WINDOW_SEC
            except (ValueError, TypeError):
                cam_is_fresh = False

        if cam and cam_is_fresh:
            # respiration_rate from camera (mean_rr is the canonical camera field)
            result["respiration_rate"] = cam.get("respiration_rate") or cam.get("mean_rr")
            result["mean_rr"] = cam.get("mean_rr")
            result["time_since_last_breath_sec"] = cam.get("time_since_last_breath_sec")
            result["max_pause_sec"] = cam.get("max_pause_sec")
            result["breathing_detected"] = cam.get("breathing_detected")
            result["signal_quality"] = cam.get("signal_quality")
            # Use camera timestamp if no vitals timestamp exists
            if result["timestamp"] is None and cam.get("timestamp"):
                result["timestamp"] = cam["timestamp"]
        else:
            # No camera data, or it's stale — do not surface old/missing
            # respiration values as current live readings.
            result["respiration_rate"] = None
            result["mean_rr"] = None
            result["time_since_last_breath_sec"] = None
            result["max_pause_sec"] = None
            result["breathing_detected"] = None
            result["signal_quality"] = None
    except Exception as e:
        logger.warning(f"Could not enrich vitals with camera respiration: {e}")

    # Freshness check — never treat stale readings as live. Sets
    # result["data_status"] to "present" / "stale" / "missing" and nulls out
    # heart_rate/spo2/respiration_rate/skin_temp if stale (timestamp is kept).
    _apply_freshness(result)

    return result


def query_sensor_window(
    patient_id: str,
    minutes: int,
    source_filter: Optional[str] = None,
    timeline_id: Optional[str] = None,
) -> list[dict]:
    """
    Retrieves time-series window of vitals for model features / frontend charts.
    Merges both physiological_vitals and sensor_data formats.

    Optional demo filters (used only by demo-mode ML prediction):
      - source_filter: keep only rows with tag source == source_filter.
      - timeline_id:   keep only rows with tag timeline_id == timeline_id.
    When BOTH are None this behaves like the live implementation, additionally
    excluding seeded committee-demo / test_mode points so live ML never mixes
    in demo data (real live rows carry neither tag and are unaffected).
    """
    client = get_influx_client()
    query_api = client.query_api()

    pid = _escape_flux_string(patient_id)
    demo_lines = _demo_filter_lines(source_filter, timeline_id)

    # 1. Fetch from physiological_vitals
    query_vitals = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -{minutes}m)
      |> filter(fn: (r) => r._measurement == "physiological_vitals")
      |> filter(fn: (r) => r.patient_id == "{pid}")
{demo_lines}
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: false)
    '''

    points = []
    try:
        tables = query_api.query(query_vitals, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")
                points.append({
                    "patient_id": patient_id,
                    "timestamp": t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val),
                    "heart_rate": float(vals.get("heart_rate")) if vals.get("heart_rate") is not None else None,
                    "spo2": float(vals.get("spo2")) if vals.get("spo2") is not None else None,
                    "respiration_rate": float(vals.get("respiration_rate")) if vals.get("respiration_rate") is not None else None,
                    "skin_temp": float(vals.get("skin_temp")) if vals.get("skin_temp") is not None else None,
                })
    except Exception as e:
        logger.warning(f"Error querying vitals window: {e}")
        
    # 2. If physiological_vitals window is empty, fetch from sensor_data and group by time
    if not points:
        query_sensor = f'''
        from(bucket: "{config.INFLUX_BUCKET}")
          |> range(start: -{minutes}m)
          |> filter(fn: (r) => r._measurement == "sensor_data")
          |> filter(fn: (r) => r.patient_id == "{pid}")
{demo_lines}
          |> sort(columns: ["_time"], desc: false)
        '''
        try:
            tables = query_api.query(query_sensor, org=config.INFLUX_ORG)
            time_groups = {}
            for table in tables:
                for record in table.records:
                    vals = record.values
                    t_val = vals.get("_time")
                    if not t_val:
                        continue
                    t_str = t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val)
                    
                    if t_str not in time_groups:
                        time_groups[t_str] = {
                            "patient_id": patient_id,
                            "timestamp": t_str,
                            "heart_rate": None,
                            "spo2": None,
                            "respiration_rate": None,
                            "skin_temp": None,
                        }
                    
                    s_type = vals.get("sensor_type")
                    reading = vals.get("reading")
                    if s_type and reading is not None:
                        val_float = float(reading)
                        if val_float != -1.0: # Skip error values
                            if s_type == "Heart Rate":
                                time_groups[t_str]["heart_rate"] = val_float
                            elif s_type == "SpO2":
                                time_groups[t_str]["spo2"] = val_float
                            elif s_type == "Temperature":
                                time_groups[t_str]["skin_temp"] = val_float
                                
            points = sorted(time_groups.values(), key=lambda x: x["timestamp"])
        except Exception as e:
            logger.error(f"Error querying sensor_data window: {e}")
            
    client.close()
    return points


def query_latest_incubator_values(patient_id: str) -> dict:
    """
    Queries latest incubator readings.
    Checks 'incubator_environment' first, then falls back to 'incubator'.
    """
    client = get_influx_client()
    query_api = client.query_api()
    
    # Live incubator latest — exclude seeded demo/test points so the system
    # loop's thermal/humidity control is never driven by demo data (Phase 4).
    query_env = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "incubator_environment")
{_LIVE_EXCLUDE_DEMO}
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''

    result = {
        "air_temp": None,
        "humidity": None,
        "timestamp": None,
        "data_status": "missing"
    }
    
    try:
        tables = query_api.query(query_env, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")
                
                # Check for staleness
                if t_val:
                    if t_val.tzinfo is None:
                        t_val = t_val.replace(tzinfo=timezone.utc)
                    age = (datetime.now(timezone.utc) - t_val).total_seconds()
                    result["timestamp"] = t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val)
                    if age > 30.0:
                        result["data_status"] = "stale"
                        client.close()
                        return result
                    else:
                        result["data_status"] = "present"
                
                result["air_temp"] = float(vals.get("air_temp")) if vals.get("air_temp") is not None else None
                result["humidity"] = float(vals.get("humidity")) if vals.get("humidity") is not None else None
                client.close()
                return result
    except Exception as e:
        logger.warning(f"Error querying incubator_environment: {e}")
        
    # Fallback to incubator measurement
    query_inc = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "incubator")
{_LIVE_EXCLUDE_DEMO}
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''
    try:
        tables = query_api.query(query_inc, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")

                if t_val:
                    if t_val.tzinfo is None:
                        t_val = t_val.replace(tzinfo=timezone.utc)
                    age = (datetime.now(timezone.utc) - t_val).total_seconds()
                    result["timestamp"] = t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val)
                    if age > 30.0:
                        result["data_status"] = "stale"
                        break
                    else:
                        result["data_status"] = "present"

                if "temperature" in vals and vals["temperature"] is not None:
                    result["air_temp"] = float(vals["temperature"])
                if "humidity" in vals and vals["humidity"] is not None:
                    result["humidity"] = float(vals["humidity"])
                break
    except Exception as e:
        logger.error(f"Error querying incubator fallback: {e}")
        
    client.close()
    return result


def query_incubator_window(patient_id: str, minutes: int) -> list[dict]:
    """Retrieves time-series window of incubator environment values."""
    client = get_influx_client()
    query_api = client.query_api()
    
    query_env = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -{minutes}m)
      |> filter(fn: (r) => r._measurement == "incubator_environment")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: false)
    '''
    
    points = []
    try:
        tables = query_api.query(query_env, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")
                points.append({
                    "timestamp": t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val),
                    "air_temp": float(vals.get("air_temp")) if vals.get("air_temp") is not None else None,
                    "humidity": float(vals.get("humidity")) if vals.get("humidity") is not None else None
                })
    except Exception as e:
        logger.warning(f"Error querying incubator_environment window: {e}")
        
    if not points:
        # Fallback to incubator
        query_inc = f'''
        from(bucket: "{config.INFLUX_BUCKET}")
          |> range(start: -{minutes}m)
          |> filter(fn: (r) => r._measurement == "incubator")
          |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
          |> sort(columns: ["_time"], desc: false)
        '''
        try:
            tables = query_api.query(query_inc, org=config.INFLUX_ORG)
            for table in tables:
                for record in table.records:
                    vals = record.values
                    t_val = vals.get("_time")
                    points.append({
                        "timestamp": t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val),
                        "air_temp": float(vals.get("temperature")) if vals.get("temperature") is not None else None,
                        "humidity": float(vals.get("humidity")) if vals.get("humidity") is not None else None
                    })
        except Exception as e:
            logger.error(f"Error querying incubator window: {e}")
            
    return points


def query_latest_system_status() -> dict:
    """
    Queries the latest system status from InfluxDB.
    """
    client = get_influx_client()
    query_api = client.query_api()
    
    query = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "system_status")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''
    
    result = {
        "ppg_status": "offline",
        "temperature_sensor_status": "offline",
        "database_status": "disconnected",
        "hardware_mode": "simulation",
        "timestamp": None
    }
    
    try:
        tables = query_api.query(query, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")
                if t_val:
                    result["timestamp"] = t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val)
                    if t_val.tzinfo is None:
                        t_val = t_val.replace(tzinfo=timezone.utc)
                    age_seconds = (datetime.now(timezone.utc) - t_val).total_seconds()
                    if age_seconds > 30.0:
                        # Stale status means offline/disconnected
                        result["ppg_status"] = "offline"
                        result["temperature_sensor_status"] = "offline"
                        result["database_status"] = "disconnected"
                        result["hardware_mode"] = "real_hardware"
                        client.close()
                        return result
                    
                result["ppg_status"] = vals.get("ppg_status", "offline")
                result["temperature_sensor_status"] = vals.get("temperature_sensor_status", "offline")
                result["database_status"] = vals.get("database_status", "disconnected")
                result["hardware_mode"] = vals.get("hardware_mode", "simulation")
                break
    except Exception as e:
        logger.warning(f"Error querying system_status: {e}")
        
    client.close()
    return result


def get_data_quality(vitals: dict, window_points: list) -> dict:
    """Computes a metadata quality check object for clinical safety checks."""
    return {
        "has_heart_rate": vitals.get("heart_rate") is not None,
        "has_spo2": vitals.get("spo2") is not None,
        "has_respiration_rate": vitals.get("respiration_rate") is not None,
        "has_skin_temp": vitals.get("skin_temp") is not None,
        "window_points": len(window_points)
    }


def write_camera_respiration(reading: dict) -> bool:
    """
    Persist a camera respiration reading to InfluxDB.

    Measurement: camera_respiration
    Tags:   patient_id, sensor_id, signal_quality
    Fields: all respiratory / pause / quality numeric fields
            + respiration_rate (compatibility alias for mean_rr)
    """
    try:
        from influxdb_client import Point
        from influxdb_client.client.write_api import SYNCHRONOUS

        client = get_influx_client()
        write_api = client.write_api(write_options=SYNCHRONOUS)

        point = (
            Point("camera_respiration")
            .tag("patient_id", reading.get("patient_id", "unknown"))
            .tag("sensor_id", reading.get("sensor_id", "camera_rr_01"))
            .tag("signal_quality", reading.get("signal_quality", "unknown"))
        )

        float_fields = [
            "marker_y", "movement_signal", "smoothed_signal",
            "rr_instant", "mean_rr", "min_rr", "max_rr", "std_rr",
            "mean_ibi", "std_ibi",
            "time_since_last_breath_sec", "max_pause_sec",
            "total_pause_duration_sec", "signal_quality_score",
        ]
        for field in float_fields:
            val = reading.get(field)
            if val is not None:
                point = point.field(field, float(val))

        # respiration_rate compatibility alias (backend reads this field name)
        mean_rr = reading.get("mean_rr")
        if mean_rr is not None:
            point = point.field("respiration_rate", float(mean_rr))

        int_fields = [
            "num_breaths",
            "pause_count_10s", "pause_count_20s", "pause_count_30s",
            "has_pause_10s", "has_pause_20s", "has_pause_30s",
        ]
        for field in int_fields:
            val = reading.get(field)
            if val is not None:
                point = point.field(field, int(val))

        bool_fields = ["breathing_detected", "motion_artifact_flag"]
        for field in bool_fields:
            val = reading.get(field)
            if val is not None:
                point = point.field(field, bool(val))

        write_api.write(bucket=config.INFLUX_BUCKET, org=config.INFLUX_ORG, record=point)
        client.close()
        logger.info(f"[INFLUX] Wrote camera_respiration for {reading.get('patient_id')}")
        return True

    except Exception as e:
        logger.error(f"[INFLUX] Failed to write camera_respiration: {e}")
        return False


def query_camera_respiration_window(
    patient_id: str,
    minutes: int,
    source_filter: Optional[str] = None,
    timeline_id: Optional[str] = None,
) -> list:
    """
    Retrieve a time-series window of camera respiration data for a patient.

    Returns a list of dicts, each containing all camera_respiration fields,
    sorted by time ascending. Used for apnea feature extraction.

    Optional demo filters mirror query_sensor_window(): when both are None this
    is the live implementation plus a seeded-demo exclusion; when set it returns
    only the matching demo source/timeline.
    """
    client = get_influx_client()
    query_api = client.query_api()

    pid = _escape_flux_string(patient_id)
    demo_lines = _demo_filter_lines(source_filter, timeline_id)

    query = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -{minutes}m)
      |> filter(fn: (r) => r._measurement == "camera_respiration")
      |> filter(fn: (r) => r.patient_id == "{pid}")
{demo_lines}
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: false)
    '''

    points = []
    try:
        tables = query_api.query(query, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")
                point = {
                    "patient_id": patient_id,
                    "timestamp": t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val),
                }
                camera_fields = [
                    "marker_y", "movement_signal", "smoothed_signal",
                    "rr_instant", "mean_rr", "min_rr", "max_rr", "std_rr",
                    "mean_ibi", "std_ibi", "num_breaths",
                    "time_since_last_breath_sec", "max_pause_sec",
                    "pause_count_10s", "pause_count_20s", "pause_count_30s",
                    "total_pause_duration_sec",
                    "has_pause_10s", "has_pause_20s", "has_pause_30s",
                    "breathing_detected", "signal_quality_score",
                    "motion_artifact_flag", "respiration_rate",
                ]
                for field in camera_fields:
                    val = vals.get(field)
                    if val is not None:
                        try:
                            point[field] = float(val)
                        except (TypeError, ValueError):
                            point[field] = val
                # Tags
                point["signal_quality"] = vals.get("signal_quality")
                point["sensor_id"] = vals.get("sensor_id", "camera_rr_01")
                points.append(point)
    except Exception as e:
        logger.warning(f"Error querying camera_respiration window: {e}")

    client.close()
    return points


def query_latest_camera_respiration(patient_id: str) -> dict:
    """
    Get the single most recent camera respiration reading for a patient.

    Returns a dict of the latest camera fields, or an empty dict if none found.
    """
    client = get_influx_client()
    query_api = client.query_api()

    # Live latest camera reading — exclude seeded demo/test points (Phase 4).
    query = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "camera_respiration")
      |> filter(fn: (r) => r.patient_id == "{_escape_flux_string(patient_id)}")
{_LIVE_EXCLUDE_DEMO}
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> group()
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''



    result = {}
    try:
        tables = query_api.query(query, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")
                result["timestamp"] = (
                    t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val)
                )
                for field in [
                    "mean_rr", "min_rr", "max_rr", "std_rr",
                    "mean_ibi", "std_ibi", "num_breaths",
                    "time_since_last_breath_sec", "max_pause_sec",
                    "pause_count_10s", "pause_count_20s", "pause_count_30s",
                    "total_pause_duration_sec",
                    "has_pause_10s", "has_pause_20s", "has_pause_30s",
                    "breathing_detected", "signal_quality_score",
                    "motion_artifact_flag", "respiration_rate",
                    "rr_instant", "marker_y",
                ]:
                    val = vals.get(field)
                    if val is not None:
                        try:
                            result[field] = float(val)
                        except (TypeError, ValueError):
                            result[field] = val
                result["signal_quality"] = vals.get("signal_quality")
                break
    except Exception as e:
        logger.warning(f"Error querying latest camera_respiration: {e}")

    client.close()
    return result


def write_apnea_detection_event(patient_id: str, detection_result: dict) -> bool:
    """
    Persist an apnea detection event to InfluxDB.

    Writes to measurement 'apnea_detection_events' with tags for
    patient_id, detection_class, and severity, and fields for
    key values, reasons, and action flags.

    Args:
        patient_id: The patient identifier.
        detection_result: The detection result dict from apnea_detection_service.

    Returns:
        True if write succeeded, False otherwise.
    """
    try:
        import json
        from influxdb_client import Point
        from influxdb_client.client.write_api import SYNCHRONOUS

        client = get_influx_client()
        write_api = client.write_api(write_options=SYNCHRONOUS)
        now = datetime.now(timezone.utc)

        key_values = detection_result.get("key_values", {})
        reasons = detection_result.get("reasons", [])

        point = (
            Point("apnea_detection_events")
            .tag("patient_id", patient_id)
            .tag("detection_class", detection_result.get("detection_class", "unknown"))
            .tag("severity", detection_result.get("severity", "Unknown"))
            .field("confirmed_apnea", detection_result.get("confirmed_apnea", False))
            .field("critical_event", detection_result.get("critical_event", False))
            .field("rescue_action_requested", detection_result.get("rescue_action_requested", False))
            .field("is_actionable", detection_result.get("is_actionable", False))
            .field("max_pause_sec", float(key_values.get("max_pause_sec", 0.0)))
            .field("min_hr", float(key_values["min_hr"]) if key_values.get("min_hr") is not None else -1.0)
            .field("min_spo2", float(key_values["min_spo2"]) if key_values.get("min_spo2") is not None else -1.0)
            .field("reasons_json", json.dumps(reasons))
            .field("recommended_action", detection_result.get("recommended_action", ""))
            .time(now)
        )

        write_api.write(bucket=config.INFLUX_BUCKET, org=config.INFLUX_ORG, record=point)
        client.close()
        logger.info(f"[INFLUX] Wrote apnea detection event: {detection_result.get('detection_class')} for {patient_id}")
        return True

    except Exception as e:
        logger.error(f"[INFLUX] Failed to write apnea detection event: {e}")
        return False
