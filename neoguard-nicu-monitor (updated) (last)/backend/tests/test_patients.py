import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi.testclient import TestClient
from backend.main import app
from backend.routes import predictions
from backend.db import influx_client

client = TestClient(app)

def test_get_patients_compatibility(monkeypatch):
    """Verify that GET /api/patients returns legacy compatible patient lists with nested ML fields."""
    def mock_latest_sensor_values(patient_id):
        return {
            "patient_id": patient_id,
            "timestamp": "2026-05-24T07:00:00Z",
            "heart_rate": 142.0,
            "spo2": 97.0,
            "respiration_rate": 45.0,
            "skin_temp": 36.8,
        }
        
    def mock_latest_incubator_values(patient_id):
        return {
            "air_temp": 34.0,
            "humidity": 60.0
        }
        
    def mock_sensor_window(patient_id, minutes):
        return [
            {"timestamp": "2026-05-24T07:00:00Z", "heart_rate": 142.0, "spo2": 97.0, "skin_temp": 36.8}
        ]
        
    def mock_latest_predictions(patient_id):
        return {
            "patient_id": patient_id,
            "apnea": {
                "success": True,
                "prediction": "inter_apnea",
                "probability": 0.12,
                "status": "Low Risk",
                "threshold_used": 0.3,
                "feature_quality": {}
            },
            "sepsis": {
                "success": True,
                "physiological_deterioration_score": 0.18,
                "physiological_deterioration_percentage": 18.0,
                "risk_level": "Low",
                "clinical_recommendation": "Routine monitoring.",
                "main_contributors": [],
                "feature_quality": {}
            }
        }
        
    def mock_latest_system_status():
        return {
            "ppg_status": "online",
            "temperature_sensor_status": "online",
            "database_status": "connected",
            "hardware_mode": "real_hardware",
            "timestamp": "2026-05-24T07:00:00Z"
        }

    monkeypatch.setattr(influx_client, "query_latest_sensor_values", mock_latest_sensor_values)
    monkeypatch.setattr(influx_client, "query_latest_incubator_values", mock_latest_incubator_values)
    monkeypatch.setattr(influx_client, "query_sensor_window", mock_sensor_window)
    monkeypatch.setattr(predictions, "get_latest_predictions", mock_latest_predictions)
    monkeypatch.setattr(influx_client, "query_latest_system_status", mock_latest_system_status)
    
    response = client.get("/api/patients")
    assert response.status_code == 200
    
    data = response.json()
    assert len(data) == 1
    patient = data[0]
    
    # Check basic vital parameters mappings
    assert patient["id"] == "baby_001"
    assert patient["heartRate"] == 142
    assert patient["spO2"] == 97
    assert patient["temperature"] == 36.8
    assert patient["respRate"] == 45
    assert patient["status"] == "STABLE"
    
    # Check history array mapping
    assert len(patient["history"]) == 1
    assert patient["history"][0]["heartRate"] == 142
    
    # Check nested ML subfields
    assert "ml" in patient
    assert patient["ml"]["apnea"]["prediction"] == "inter_apnea"
    assert patient["ml"]["apnea"]["probability"] == 0.12
    assert patient["ml"]["sepsis"]["percentage"] == 18.0
    assert patient["ml"]["sepsis"]["risk_level"] == "Low"


def test_get_alerts_compatibility():
    """Verify that the /api/alerts route exists and returns an empty list."""
    response = client.get("/api/alerts")
    assert response.status_code == 200
    assert response.json() == []


def test_empty_window_does_not_copy_stale_reading_into_history(monkeypatch):
    """
    Part 1: when query_sensor_window() returns no points in the last 10
    minutes, history must show explicit null vitals, NOT the last-known
    (possibly stale/old) reading — otherwise the chart looks like there is
    current live data when there isn't.
    """
    def mock_latest_sensor_values(patient_id):
        # A "latest" reading still exists somewhere (e.g. from hours ago),
        # but the 10-minute window query below returns nothing for it.
        return {
            "patient_id": patient_id,
            "timestamp": "2026-05-24T07:00:00Z",
            "heart_rate": 142.0,
            "spo2": 97.0,
            "respiration_rate": 45.0,
            "skin_temp": 36.8,
            "data_status": "stale",
        }

    def mock_latest_incubator_values(patient_id):
        return {"air_temp": 34.0, "humidity": 60.0}

    def mock_sensor_window(patient_id, minutes):
        return []  # No points in the last 10 minutes

    def mock_latest_predictions(patient_id):
        return {"patient_id": patient_id, "apnea": None, "sepsis": None}

    def mock_latest_system_status():
        return {
            "ppg_status": "offline",
            "temperature_sensor_status": "offline",
            "database_status": "connected",
            "hardware_mode": "real_hardware",
            "timestamp": "2026-05-24T07:00:00Z",
        }

    monkeypatch.setattr(influx_client, "query_latest_sensor_values", mock_latest_sensor_values)
    monkeypatch.setattr(influx_client, "query_latest_incubator_values", mock_latest_incubator_values)
    monkeypatch.setattr(influx_client, "query_sensor_window", mock_sensor_window)
    monkeypatch.setattr(predictions, "get_latest_predictions", mock_latest_predictions)
    monkeypatch.setattr(influx_client, "query_latest_system_status", mock_latest_system_status)

    response = client.get("/api/patients")
    assert response.status_code == 200

    patient = response.json()[0]
    assert len(patient["history"]) == 1
    assert patient["history"][0] == {"time": "Now", "heartRate": None, "spO2": None, "temp": None}


def test_ml_fields_null_when_no_successful_prediction(monkeypatch):
    """Part 6: baby.ml.apnea/sepsis must be null (not fake Low Risk) when no
    successful prediction has been stored."""
    def mock_latest_sensor_values(patient_id):
        return {
            "patient_id": patient_id, "timestamp": None,
            "heart_rate": None, "spo2": None, "respiration_rate": None, "skin_temp": None,
        }

    def mock_latest_incubator_values(patient_id):
        return {"air_temp": None, "humidity": None}

    def mock_sensor_window(patient_id, minutes):
        return []

    def mock_latest_predictions(patient_id):
        # Both failed/skipped — never stored as successful.
        return {
            "patient_id": patient_id,
            "apnea": {"success": False, "error": "No fresh sensor data available for prediction.", "data_status": "missing"},
            "sepsis": {"success": False, "error": "Sensor data is stale; prediction skipped.", "data_status": "stale"},
        }

    def mock_latest_system_status():
        return {
            "ppg_status": "offline", "temperature_sensor_status": "offline",
            "database_status": "connected", "hardware_mode": "real_hardware", "timestamp": None,
        }

    monkeypatch.setattr(influx_client, "query_latest_sensor_values", mock_latest_sensor_values)
    monkeypatch.setattr(influx_client, "query_latest_incubator_values", mock_latest_incubator_values)
    monkeypatch.setattr(influx_client, "query_sensor_window", mock_sensor_window)
    monkeypatch.setattr(predictions, "get_latest_predictions", mock_latest_predictions)
    monkeypatch.setattr(influx_client, "query_latest_system_status", mock_latest_system_status)

    response = client.get("/api/patients")
    assert response.status_code == 200

    patient = response.json()[0]
    assert patient["ml"]["apnea"] is None
    assert patient["ml"]["sepsis"] is None
