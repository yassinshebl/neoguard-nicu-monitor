import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import json
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from influxdb_client import Point
from influxdb_client.client.write_api import SYNCHRONOUS
from backend import config
from backend.db import influx_client
from backend.ml import apnea_service, sepsis_service

router = APIRouter()

class PredictionRequest(BaseModel):
    models: List[str] = ["apnea", "sepsis"]
    apnea_window_minutes: float = 7.5
    sepsis_window_minutes: float = 360.0
    store_result: bool = True


def store_prediction_in_influx(patient_id: str, apnea_res: Optional[dict], sepsis_res: Optional[dict]):
    """Write ML prediction scores to InfluxDB for historical tracking and quick loading."""
    client = influx_client.get_influx_client()
    write_api = client.write_api(write_options=SYNCHRONOUS)
    now = datetime.now(timezone.utc)
    points = []
    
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
            .time(now)
        )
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
            .time(now)
        )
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
