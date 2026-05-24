import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi.testclient import TestClient
from backend.main import app
from backend.db import influx_client

client = TestClient(app)

def test_get_latest_vitals_mocked(monkeypatch):
    """Verify that vitals/latest parses, normalizes and returns data correctly under mock client."""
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
            "humidity": 60.0,
            "oxygen_level": 21.0
        }
        
    def mock_sensor_window(patient_id, minutes):
        return [
            {"heart_rate": 140.0, "spo2": 96.0},
            {"heart_rate": 142.0, "spo2": 97.0}
        ]
        
    monkeypatch.setattr(influx_client, "query_latest_sensor_values", mock_latest_sensor_values)
    monkeypatch.setattr(influx_client, "query_latest_incubator_values", mock_latest_incubator_values)
    monkeypatch.setattr(influx_client, "query_sensor_window", mock_sensor_window)
    
    response = client.get("/api/patients/baby_01/vitals/latest")
    assert response.status_code == 200
    data = response.json()
    assert data["patient_id"] == "baby_01"
    assert data["heart_rate"] == 142.0
    assert data["spo2"] == 97.0
    assert data["incubatorReadings"]["temp"] == 34.0
    assert data["incubatorReadings"]["humidity"] == 60.0
    assert data["data_quality"]["has_heart_rate"] is True
    assert data["data_quality"]["window_points"] == 2
