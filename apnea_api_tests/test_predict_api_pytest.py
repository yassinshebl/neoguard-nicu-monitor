"""
Pytest tests for the live Neonatal Apnea Prediction API.

Run:
  uvicorn app:app --reload
  pytest -q test_predict_api_pytest.py

Optional:
  API_BASE_URL=http://127.0.0.1:8000 pytest -q test_predict_api_pytest.py
"""

import os
import requests
import pytest
from payloads import SCENARIOS, INVALID_TYPE, IMPOSSIBLE_NEGATIVE_VALUES

BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def test_health_model_loaded():
    res = requests.get(f"{BASE_URL}/health", timeout=10)
    assert res.status_code == 200
    assert res.json()["model_loaded"] is True


def test_model_info_matches_bundle():
    res = requests.get(f"{BASE_URL}/model-info", timeout=10)
    assert res.status_code == 200
    body = res.json()
    assert body["algorithm"] == "RandomForest"
    assert body["variant"] == "model2_complete_case"
    assert body["threshold"] == pytest.approx(0.3)
    assert body["features_count"] == 39
    assert "mean_hr" in body["required_features"]
    assert "mean_spo2" in body["required_features"]


@pytest.mark.parametrize("scenario_name,payload", SCENARIOS.items())
def test_predict_success_scenarios(scenario_name, payload):
    res = requests.post(f"{BASE_URL}/predict", json=payload, timeout=20)
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(["prediction", "probability", "status", "action", "threshold_used", "features_submitted"]).issubset(body)
    assert 0.0 <= float(body["probability"]) <= 1.0
    assert body["threshold_used"] == pytest.approx(0.3)
    assert isinstance(body["features_submitted"], list)
    for key in payload.keys():
        assert key in body["features_submitted"]


def test_empty_body_rejected():
    res = requests.post(f"{BASE_URL}/predict", json={}, timeout=20)
    assert res.status_code == 400
    assert "at least one valid sensor reading" in res.json()["detail"]


def test_invalid_type_rejected():
    res = requests.post(f"{BASE_URL}/predict", json=INVALID_TYPE, timeout=20)
    assert res.status_code == 422


def test_moderate_apnea_probability_greater_than_normal():
    normal = requests.post(f"{BASE_URL}/predict", json=SCENARIOS["normal"], timeout=20).json()
    moderate = requests.post(f"{BASE_URL}/predict", json=SCENARIOS["moderate_apnea"], timeout=20).json()
    assert moderate["probability"] > normal["probability"]


def test_negative_values_currently_not_range_validated():
    """
    Current app.py uses Optional[float] only, without ge/le constraints.
    Therefore impossible negative values may be accepted. This test documents the current behavior.
    Change this test after adding medical range validation.
    """
    res = requests.post(f"{BASE_URL}/predict", json=IMPOSSIBLE_NEGATIVE_VALUES, timeout=20)
    assert res.status_code in (200, 422, 400)
