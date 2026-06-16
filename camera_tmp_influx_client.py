import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import logging
from datetime import datetime, timezone
from influxdb_client import InfluxDBClient
from backend import config

logger = logging.getLogger(__name__)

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
    
    # 1. Try physiological_vitals first (used by simulations / data_writer.py)
    query_vitals = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "physiological_vitals")
      |> filter(fn: (r) => r.patient_id == "{patient_id}")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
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
          |> filter(fn: (r) => r.patient_id == "{patient_id}")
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
    return result


def query_sensor_window(patient_id: str, minutes: int) -> list[dict]:
    """
    Retrieves time-series window of vitals for model features / frontend charts.
    Merges both physiological_vitals and sensor_data formats.
    """
    client = get_influx_client()
    query_api = client.query_api()
    
    # 1. Fetch from physiological_vitals
    query_vitals = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -{minutes}m)
      |> filter(fn: (r) => r._measurement == "physiological_vitals")
      |> filter(fn: (r) => r.patient_id == "{patient_id}")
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
          |> filter(fn: (r) => r.patient_id == "{patient_id}")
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
    
    query_env = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "incubator_environment")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''
    
    result = {
        "air_temp": 34.0, # Default stable temperature
        "humidity": 60.0, # Default stable humidity
        "oxygen_level": 21.0
    }
    
    try:
        tables = query_api.query(query_env, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                result["air_temp"] = float(vals.get("air_temp")) if vals.get("air_temp") is not None else result["air_temp"]
                result["humidity"] = float(vals.get("humidity")) if vals.get("humidity") is not None else result["humidity"]
                result["oxygen_level"] = float(vals.get("oxygen_level")) if vals.get("oxygen_level") is not None else result["oxygen_level"]
                client.close()
                return result
    except Exception as e:
        logger.warning(f"Error querying incubator_environment: {e}")
        
    # Fallback to incubator measurement
    query_inc = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -24h)
      |> filter(fn: (r) => r._measurement == "incubator")
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 10)
    '''
    try:
        tables = query_api.query(query_inc, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                # It could be pivoted or not, let's extract directly
                if "temperature" in vals:
                    result["air_temp"] = float(vals["temperature"])
                if "humidity" in vals:
                    result["humidity"] = float(vals["humidity"])
                if "oxygen_level" in vals:
                    result["oxygen_level"] = float(vals["oxygen_level"])
                break
    except Exception as e:
        logger.error(f"Error querying incubator: {e}")
        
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
                    "humidity": float(vals.get("humidity")) if vals.get("humidity") is not None else None,
                    "oxygen_level": float(vals.get("oxygen_level")) if vals.get("oxygen_level") is not None else None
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
                        "humidity": float(vals.get("humidity")) if vals.get("humidity") is not None else None,
                        "oxygen_level": float(vals.get("oxygen_level")) if vals.get("oxygen_level") is not None else None
                    })
        except Exception as e:
            logger.error(f"Error querying incubator window: {e}")
            
    client.close()
    return points


def get_data_quality(vitals: dict, window_points: list) -> dict:
    """Computes a metadata quality check object for clinical safety checks."""
    return {
        "has_heart_rate": vitals.get("heart_rate") is not None,
        "has_spo2": vitals.get("spo2") is not None,
        "has_respiration_rate": vitals.get("respiration_rate") is not None,
        "has_skin_temp": vitals.get("skin_temp") is not None,
        "window_points": len(window_points)
    }


# ═══════════════════════════════════════════════════════════════
#  Camera Respiration — Write & Query
# ═══════════════════════════════════════════════════════════════
#
#  These functions support the camera-based respiratory module.
#  They can use either:
#    1. Explicit connection params (standalone camera module on Pi)
#    2. backend.config (when running as part of the full backend)
# ═══════════════════════════════════════════════════════════════

def _get_influx_client_explicit(url=None, token=None, org=None):
    """
    Create an InfluxDBClient using explicit params or backend.config fallback.
    """
    if url and token and org:
        return InfluxDBClient(url=url, token=token, org=org)
    return get_influx_client()


def write_camera_respiration(
    reading: dict,
    influx_url: str = None,
    influx_token: str = None,
    influx_org: str = None,
    influx_bucket: str = None,
) -> bool:
    """
    Write a single camera respiration reading to InfluxDB.

    Measurement: camera_respiration
    Tags:        patient_id, sensor_id, signal_quality
    Fields:      all numeric/boolean respiratory features

    Args:
        reading: dict from CameraBreathingModule.get_latest_reading()
        influx_url/token/org/bucket: explicit connection params.
            If None, falls back to backend.config values.

    Returns:
        True if write succeeded, False otherwise.
    """
    from influxdb_client import Point
    from influxdb_client.client.write_api import SYNCHRONOUS

    bucket = influx_bucket or config.INFLUX_BUCKET
    org = influx_org or config.INFLUX_ORG

    client = _get_influx_client_explicit(influx_url, influx_token, influx_org)
    write_api = client.write_api(write_options=SYNCHRONOUS)

    try:
        point = (
            Point("camera_respiration")
            .tag("patient_id", reading.get("patient_id", "unknown"))
            .tag("sensor_id", reading.get("sensor_id", "camera_rr_01"))
            .tag("signal_quality", reading.get("signal_quality", "unknown"))
        )

        # Float fields
        for field in [
            "marker_y", "movement_signal", "smoothed_signal",
            "rr_instant", "mean_rr", "min_rr", "max_rr", "std_rr",
            "mean_ibi", "std_ibi",
            "time_since_last_breath_sec", "max_pause_sec",
            "total_pause_duration_sec", "signal_quality_score",
        ]:
            val = reading.get(field)
            if val is not None:
                point = point.field(field, float(val))

        # Integer fields
        for field in [
            "num_breaths",
            "pause_count_10s", "pause_count_20s", "pause_count_30s",
            "has_pause_10s", "has_pause_20s", "has_pause_30s",
        ]:
            val = reading.get(field)
            if val is not None:
                point = point.field(field, int(val))

        # Boolean fields
        for field in ["breathing_detected", "motion_artifact_flag"]:
            val = reading.get(field)
            if val is not None:
                point = point.field(field, bool(val))

        write_api.write(bucket=bucket, org=org, record=point)
        return True

    except Exception as e:
        logger.error(f"Error writing camera_respiration to InfluxDB: {e}")
        return False
    finally:
        client.close()


def query_camera_respiration_window(
    patient_id: str,
    minutes: int,
    influx_url: str = None,
    influx_token: str = None,
    influx_org: str = None,
    influx_bucket: str = None,
) -> list[dict]:
    """
    Query recent camera respiration data from InfluxDB.

    Returns a list of dicts with all camera respiratory fields,
    sorted by time ascending. Used by feature_extraction.py
    for historical/window feature calculation (apnea prediction,
    sepsis-risk).

    Args:
        patient_id: Patient identifier to filter by.
        minutes: How many minutes of history to retrieve.
        influx_url/token/org/bucket: explicit connection params.
            If None, falls back to backend.config values.

    Returns:
        list[dict] with camera respiration readings.
    """
    bucket = influx_bucket or config.INFLUX_BUCKET
    org = influx_org or config.INFLUX_ORG

    client = _get_influx_client_explicit(influx_url, influx_token, influx_org)
    query_api = client.query_api()

    query = f'''
    from(bucket: "{bucket}")
      |> range(start: -{minutes}m)
      |> filter(fn: (r) => r._measurement == "camera_respiration")
      |> filter(fn: (r) => r.patient_id == "{patient_id}")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: false)
    '''

    points = []
    try:
        tables = query_api.query(query, org=org)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")

                point = {
                    "patient_id": patient_id,
                    "sensor_id": vals.get("sensor_id", "camera_rr_01"),
                    "timestamp": t_val.isoformat() if hasattr(t_val, "isoformat") else str(t_val),
                    "signal_quality": vals.get("signal_quality"),
                }

                # Extract all numeric/boolean fields
                for field in [
                    "marker_y", "movement_signal", "smoothed_signal",
                    "rr_instant", "mean_rr", "min_rr", "max_rr", "std_rr",
                    "mean_ibi", "std_ibi", "num_breaths",
                    "time_since_last_breath_sec", "max_pause_sec",
                    "pause_count_10s", "pause_count_20s", "pause_count_30s",
                    "total_pause_duration_sec",
                    "has_pause_10s", "has_pause_20s", "has_pause_30s",
                    "signal_quality_score",
                    "breathing_detected", "motion_artifact_flag",
                ]:
                    val = vals.get(field)
                    if val is not None:
                        point[field] = val

                points.append(point)

    except Exception as e:
        logger.error(f"Error querying camera_respiration window: {e}")

    client.close()
    return points
