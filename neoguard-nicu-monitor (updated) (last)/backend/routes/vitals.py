import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi import APIRouter, Query, HTTPException
from backend.db import influx_client

router = APIRouter()

@router.get("/api/patients/{patient_id}/vitals/latest")
def get_latest_vitals(patient_id: str):
    """
    Get the latest normalized physiological vitals and incubator environment
    readings for a patient.
    """
    try:
        vitals = influx_client.query_latest_sensor_values(patient_id)
        
        # If timestamp is None, we didn't find any data for this patient
        if vitals["timestamp"] is None:
            # Try to return standard default format to prevent client crashes
            return {
                "patient_id": patient_id,
                "timestamp": None,
                "heart_rate": None,
                "spo2": None,
                "respiration_rate": None,
                "skin_temp": None,
                "incubatorReadings": {
                    "temp": 34.0,
                    "humidity": 60.0,
                    "oxygen": 21.0
                },
                "data_quality": {
                    "has_heart_rate": False,
                    "has_spo2": False,
                    "has_respiration_rate": False,
                    "has_skin_temp": False,
                    "window_points": 0
                }
            }
            
        incubator = influx_client.query_latest_incubator_values(patient_id)
        
        # Get window points to evaluate data quality
        window_points = influx_client.query_sensor_window(patient_id, minutes=10)
        data_quality = influx_client.get_data_quality(vitals, window_points)
        
        return {
            "patient_id": patient_id,
            "timestamp": vitals["timestamp"],
            "heart_rate": vitals["heart_rate"],
            "spo2": vitals["spo2"],
            "respiration_rate": vitals["respiration_rate"],
            "skin_temp": vitals["skin_temp"],
            "incubatorReadings": {
                "temp": incubator["air_temp"],
                "humidity": incubator["humidity"],
                "oxygen": incubator["oxygen_level"]
            },
            "data_quality": data_quality
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database query error: {str(e)}")


@router.get("/api/patients/{patient_id}/vitals/window")
def get_vitals_window(patient_id: str, minutes: int = Query(default=10, ge=1, le=1440)):
    """
    Get a time-series window of vitals for chart plotting and feature extraction.
    """
    try:
        points = influx_client.query_sensor_window(patient_id, minutes)
        incubator_points = influx_client.query_incubator_window(patient_id, minutes)
        
        return {
            "patient_id": patient_id,
            "minutes": minutes,
            "points_count": len(points),
            "vitals": points,
            "incubator": incubator_points
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database query error: {str(e)}")
