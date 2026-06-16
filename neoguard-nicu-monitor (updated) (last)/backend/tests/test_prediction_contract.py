import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi.testclient import TestClient
from backend.main import app
from backend.ml import apnea_service, sepsis_service
from backend.routes import predictions

client = TestClient(app)

def test_run_predictions_contract(monkeypatch):
    """Verify that the POST run endpoint performs ML calculations and outputs the correct JSON shape."""
    def mock_predict_apnea(patient_id, window_minutes):
        return {
            "success": True,
            "patient_id": patient_id,
            "prediction": "inter_apnea",
            "probability": 0.12,
            "status": "Low Risk",
            "action": "Continue monitoring.",
            "threshold_used": 0.3,
            "feature_quality": {}
        }
        
    def mock_predict_sepsis(patient_id, window_minutes):
        return {
            "success": True,
            "patient_id": patient_id,
            "physiological_deterioration_score": 0.18,
            "physiological_deterioration_percentage": 18.0,
            "risk_level": "Low",
            "clinical_recommendation": "Routine monitoring.",
            "main_contributors": []
        }
        
    def mock_store_prediction_in_influx(patient_id, apnea_res, sepsis_res):
        pass  # Skip database writes during mock contract testing
        
    monkeypatch.setattr(apnea_service, "predict_apnea", mock_predict_apnea)
    monkeypatch.setattr(sepsis_service, "predict_sepsis", mock_predict_sepsis)
    monkeypatch.setattr(predictions, "store_prediction_in_influx", mock_store_prediction_in_influx)
    
    request_body = {
        "models": ["apnea", "sepsis"],
        "apnea_window_minutes": 7.5,
        "sepsis_window_minutes": 360.0,
        "store_result": True
    }
    
    response = client.post("/api/patients/baby_001/predictions/run", json=request_body)
    assert response.status_code == 200
    
    data = response.json()
    assert data["patient_id"] == "baby_001"
    assert "apnea" in data
    assert "sepsis" in data
    assert data["apnea"]["success"] is True
    assert data["apnea"]["prediction"] == "inter_apnea"
    assert data["apnea"]["probability"] == 0.12
    assert data["sepsis"]["success"] is True
    assert data["sepsis"]["risk_level"] == "Low"
    assert data["sepsis"]["physiological_deterioration_percentage"] == 18.0
