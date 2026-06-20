import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import math
import json
from pathlib import Path as _Path
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from influxdb_client import Point
from influxdb_client.client.write_api import SYNCHRONOUS
from backend import config
from backend.neoguard_config import cfg
from backend.db import influx_client
from backend.ml import apnea_service, sepsis_service, model_loader, feature_extraction

router = APIRouter()

class PredictionRequest(BaseModel):
    models: List[str] = ["apnea", "sepsis"]
    apnea_window_minutes: float = 7.5
    sepsis_window_minutes: float = 360.0
    store_result: bool = True


def _attach_demo_metadata(point: Point, res: dict) -> Point:
    """
    Attach safe demo metadata fields to a stored prediction point. Strings stay
    strings, booleans stay booleans — no type conflicts. data_source/demo_mode
    are always written (consistent type across live + demo points); timeline_id
    and case_name only when present. Never stores tokens or secrets.
    """
    point = point.field("data_source", str(res.get("data_source", "live")))
    point = point.field("demo_mode", bool(res.get("demo_mode", False)))
    timeline_id = res.get("timeline_id")
    if timeline_id:
        point = point.field("timeline_id", str(timeline_id))
    case_name = res.get("case_name")
    if case_name:
        point = point.field("case_name", str(case_name))
    return point


def store_prediction_in_influx(patient_id: str, apnea_res: Optional[dict], sepsis_res: Optional[dict]):
    """Write ML prediction scores to InfluxDB for historical tracking and quick loading."""
    client = influx_client.get_influx_client()
    write_api = client.write_api(write_options=SYNCHRONOUS)
    now = datetime.now(timezone.utc)
    points = []
    
    # Only successful predictions are ever written — failed/skipped
    # predictions (missing/stale data, model not loaded, inference error)
    # must never be stored as if they were real model results (Part 4).
    if apnea_res and apnea_res.get("success"):
        apnea_point = (
            Point("apnea_predictions")
            .tag("patient_id", patient_id)
            .tag("model_name", "Apnea_RF")
            .tag("model_version", "v1.0")
            .field("prediction", apnea_res["prediction"])
            .field("probability", float(apnea_res["probability"]))
            .field("status", apnea_res["status"])
            .field("threshold_used", float(apnea_res["threshold_used"]))
            .field("feature_quality_json", json.dumps(apnea_res.get("feature_quality", {})))
            .field("window_points", int(apnea_res.get("window_points", 0)))
            .field("data_status", apnea_res.get("data_status", "present"))
            .time(now)
        )
        apnea_point = _attach_demo_metadata(apnea_point, apnea_res)
        points.append(apnea_point)

    if sepsis_res and sepsis_res.get("success"):
        sepsis_point = (
            Point("sepsis_predictions")
            .tag("patient_id", patient_id)
            .tag("model_name", "Sepsis_Ridge")
            .tag("model_version", "v1.0")
            .field("score", float(sepsis_res["physiological_deterioration_score"]))
            .field("percentage", float(sepsis_res["physiological_deterioration_percentage"]))
            .field("risk_level", sepsis_res["risk_level"])
            .field("recommendation", sepsis_res["clinical_recommendation"])
            .field("contributors_json", json.dumps(sepsis_res.get("main_contributors", [])))
            .field("feature_quality_json", json.dumps(sepsis_res.get("feature_quality", {})))
            .field("window_points", int(sepsis_res.get("window_points", 0)))
            .field("data_status", sepsis_res.get("data_status", "present"))
            .time(now)
        )
        sepsis_point = _attach_demo_metadata(sepsis_point, sepsis_res)
        points.append(sepsis_point)
        
    if points:
        try:
            write_api.write(bucket=config.INFLUX_BUCKET, org=config.INFLUX_ORG, record=points)
        except Exception as e:
            # log and proceed (predictions will still be returned in REST API)
            print(f"Error storing prediction in InfluxDB: {e}")
            
    client.close()


@router.post("/api/patients/{patient_id}/predictions/run")
def run_predictions(patient_id: str, request: PredictionRequest):
    """
    Run machine learning model pipelines on current physiological vitals windows.
    Stores findings inside InfluxDB if store_result is enabled.
    """
    apnea_res = None
    sepsis_res = None
    
    if "apnea" in request.models:
        apnea_res = apnea_service.predict_apnea(patient_id, request.apnea_window_minutes)
        
    if "sepsis" in request.models:
        sepsis_res = sepsis_service.predict_sepsis(patient_id, request.sepsis_window_minutes)
        
    # Store in database
    if request.store_result:
        store_prediction_in_influx(patient_id, apnea_res, sepsis_res)
        
    return {
        "patient_id": patient_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "apnea": apnea_res,
        "sepsis": sepsis_res
    }


@router.get("/api/patients/{patient_id}/predictions/latest")
def get_latest_predictions(patient_id: str):
    """
    Query the latest stored ML predictions from InfluxDB.
    """
    client = influx_client.get_influx_client()
    query_api = client.query_api()
    
    apnea_res = None
    sepsis_res = None
    
    # 1. Fetch latest Apnea prediction
    query_apnea = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -30d)
      |> filter(fn: (r) => r._measurement == "apnea_predictions")
      |> filter(fn: (r) => r.patient_id == "{patient_id}")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''
    try:
        tables = query_api.query(query_apnea, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")
                apnea_res = {
                    "success": True,
                    "prediction": vals.get("prediction"),
                    "probability": float(vals.get("probability")) if vals.get("probability") is not None else None,
                    "status": vals.get("status"),
                    "threshold_used": float(vals.get("threshold_used")) if vals.get("threshold_used") is not None else 0.3,
                    "feature_quality": json.loads(vals.get("feature_quality_json", "{}")),
                    "window_points": int(vals.get("window_points")) if vals.get("window_points") is not None else None,
                    "data_status": vals.get("data_status", "present"),
                    "data_source": vals.get("data_source", "live"),
                    "demo_mode": bool(vals.get("demo_mode", False)),
                    "timeline_id": vals.get("timeline_id"),
                    "case_name": vals.get("case_name"),
                    "timestamp": t_val.isoformat() if hasattr(t_val, "isoformat") else (str(t_val) if t_val else None),
                }
                break
    except Exception as e:
        print(f"Error querying latest apnea prediction: {e}")
        
    # 2. Fetch latest Sepsis prediction
    query_sepsis = f'''
    from(bucket: "{config.INFLUX_BUCKET}")
      |> range(start: -30d)
      |> filter(fn: (r) => r._measurement == "sepsis_predictions")
      |> filter(fn: (r) => r.patient_id == "{patient_id}")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> sort(columns: ["_time"], desc: true)
      |> limit(n: 1)
    '''
    try:
        tables = query_api.query(query_sepsis, org=config.INFLUX_ORG)
        for table in tables:
            for record in table.records:
                vals = record.values
                t_val = vals.get("_time")
                sepsis_res = {
                    "success": True,
                    "physiological_deterioration_score": float(vals.get("score")) if vals.get("score") is not None else None,
                    "physiological_deterioration_percentage": float(vals.get("percentage")) if vals.get("percentage") is not None else None,
                    "risk_level": vals.get("risk_level"),
                    "clinical_recommendation": vals.get("recommendation"),
                    "main_contributors": json.loads(vals.get("contributors_json", "[]")),
                    "feature_quality": json.loads(vals.get("feature_quality_json", "{}")),
                    "window_points": int(vals.get("window_points")) if vals.get("window_points") is not None else None,
                    "data_status": vals.get("data_status", "present"),
                    "data_source": vals.get("data_source", "live"),
                    "demo_mode": bool(vals.get("demo_mode", False)),
                    "timeline_id": vals.get("timeline_id"),
                    "case_name": vals.get("case_name"),
                    "timestamp": t_val.isoformat() if hasattr(t_val, "isoformat") else (str(t_val) if t_val else None),
                }
                break
    except Exception as e:
        print(f"Error querying latest sepsis prediction: {e}")
        
    client.close()

    return {
        "patient_id": patient_id,
        "apnea": apnea_res,
        "sepsis": sepsis_res
    }


@router.get("/api/patients/{patient_id}/predictions/debug")
def predictions_debug(patient_id: str):
    """
    Dev-only diagnostic endpoint for the ML pipeline. READ-ONLY — does not
    run actuators, does not write predictions, does not modify any state.

    Guarded by ENABLE_SCENARIO_TESTING or ENABLE_DEBUG_ENDPOINTS — returns
    404 otherwise so this never leaks into a real clinical deployment by
    accident. Never returns the Influx token or any other secret.
    """
    if not (cfg.ENABLE_SCENARIO_TESTING or cfg.ENABLE_DEBUG_ENDPOINTS):
        raise HTTPException(status_code=404, detail="Not found")

    apnea_bundle = model_loader.load_apnea_model()
    sepsis_bundle = model_loader.load_sepsis_model()

    apnea_window_points = influx_client.query_sensor_window(patient_id, 8)
    sepsis_window_points = influx_client.query_sensor_window(patient_id, 360)
    latest_vitals = influx_client.query_latest_sensor_values(patient_id)

    def _missing_count(points, feature_cols):
        if not feature_cols:
            return None
        features = feature_extraction.extract_apnea_features(points, feature_cols)
        return sum(
            1 for col in feature_cols
            if features.get(col) is None or (
                isinstance(features.get(col), float) and math.isnan(features[col])
            )
        )

    apnea_feature_cols = apnea_bundle.get("feature_cols", []) if apnea_bundle else []
    sepsis_feature_cols = sepsis_bundle.get("feature_cols", []) if sepsis_bundle else []

    latest_predictions = get_latest_predictions(patient_id)

    return {
        "patient_id": patient_id,
        "influx": {
            # Never include the token.
            "url": config.INFLUX_URL,
            "org": config.INFLUX_ORG,
            "bucket": config.INFLUX_BUCKET,
        },
        "models": {
            "apnea_model_path_exists": _Path(config.APNEA_MODEL_PATH).exists(),
            "sepsis_model_path_exists": _Path(config.SEPSIS_MODEL_PATH).exists(),
            "apnea_model_loaded": apnea_bundle is not None,
            "sepsis_model_loaded": sepsis_bundle is not None,
        },
        "apnea_window": {
            "window_points": len(apnea_window_points),
            "feature_names": apnea_feature_cols,
            "missing_feature_count": _missing_count(apnea_window_points, apnea_feature_cols),
        },
        "sepsis_window": {
            "window_points": len(sepsis_window_points),
            "feature_names": sepsis_feature_cols,
            "missing_feature_count": _missing_count(sepsis_window_points, sepsis_feature_cols),
        },
        "latest_sensor": {
            "timestamp": latest_vitals.get("timestamp"),
            "data_status": latest_vitals.get("data_status"),
        },
        "latest_stored_predictions": {
            "apnea": {
                "timestamp": (latest_predictions.get("apnea") or {}).get("timestamp"),
                "values": latest_predictions.get("apnea"),
            },
            "sepsis": {
                "timestamp": (latest_predictions.get("sepsis") or {}).get("timestamp"),
                "values": latest_predictions.get("sepsis"),
            },
        },
    }
