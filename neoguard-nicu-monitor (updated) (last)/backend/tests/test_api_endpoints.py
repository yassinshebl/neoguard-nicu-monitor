"""
Tests for NeoGuard API Endpoints
================================
"""

from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from backend.main import app
from backend.control.system_state import sim_state, prevention_manager
from backend.db import influx_client
from backend.routes import predictions
from backend.neoguard_config import cfg

client = TestClient(app)


def test_simulation_endpoints():
    """Verify that simulation endpoints set and reset overrides in sim_state."""
    # Reset first
    client.post("/api/simulation/reset")
    assert sim_state.simulated_apnea is False
    assert sim_state.simulated_sepsis_pct is None
    assert sim_state.simulated_temp is None
    assert sim_state.simulated_humidity is None

    # Trigger Apnea
    resp_apnea = client.post("/api/simulation/trigger-apnea")
    assert resp_apnea.status_code == 200
    assert sim_state.simulated_apnea is True

    # Trigger Sepsis
    resp_sepsis = client.post(
        "/api/simulation/trigger-sepsis", json={"percentage": 82.5}
    )
    assert resp_sepsis.status_code == 200
    assert sim_state.simulated_sepsis_pct == 82.5

    # Trigger Temp
    resp_temp = client.post("/api/simulation/trigger-temp", json={"temp": 38.2})
    assert resp_temp.status_code == 200
    assert sim_state.simulated_temp == 38.2

    # Trigger Humidity
    resp_hum = client.post(
        "/api/simulation/trigger-humidity", json={"humidity": 35.0}
    )
    assert resp_hum.status_code == 200
    assert sim_state.simulated_humidity == 35.0

    # Reset
    resp_reset = client.post("/api/simulation/reset")
    assert resp_reset.status_code == 200
    assert sim_state.simulated_apnea is False
    assert sim_state.simulated_sepsis_pct is None
    assert sim_state.simulated_temp is None
    assert sim_state.simulated_humidity is None


def test_prevention_enable_disable():
    """Verify that prevention enable and disable endpoints toggle the state machine."""
    resp_disable = client.post("/api/prevention/disable")
    assert resp_disable.status_code == 200
    assert resp_disable.json()["status"]["prevention_state"] == "DISABLED"

    resp_enable = client.post("/api/prevention/enable")
    assert resp_enable.status_code == 200
    assert resp_enable.json()["status"]["prevention_state"] != "DISABLED"


@patch("backend.routes.events.query_system_events")
def test_get_events(mock_query_events):
    """Verify that GET /api/events queries and returns logs correctly."""
    mock_query_events.return_value = [
        {
            "timestamp": "2026-06-13T12:00:00Z",
            "patient_id": "baby_001",
            "event_type": "TEST_EVENT",
            "severity": "Warning",
            "message": "Test alert message",
            "details": {},
        }
    ]

    resp = client.get("/api/events?limit=10&start_range=-1h")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["event_type"] == "TEST_EVENT"
    mock_query_events.assert_called_once_with(
        patient_id="baby_001", limit=10, start_range="-1h"
    )


@patch("backend.routes.system_status.influx_client.query_latest_sensor_values")
@patch("backend.routes.system_status.influx_client.query_latest_incubator_values")
@patch("backend.routes.system_status.influx_client.query_sensor_window")
@patch("backend.routes.system_status.get_latest_predictions")
@patch("backend.routes.system_status.influx_client.query_latest_system_status")
def test_system_status_endpoint(
    mock_sys_status, mock_preds, mock_sensor_window, mock_inc, mock_sensor, monkeypatch
):
    """Verify that system status maps current parameters and overrides properly."""
    # Reset sim overrides
    client.post("/api/simulation/reset")

    # This test exercises neonatal-incubator temperature/humidity values
    # (36.5°C / 55%) — the cfg singleton defaults to the bench_23yo_servo
    # threshold profile (room-temperature bench testing), so override the
    # thermal thresholds to clinical_neonatal-equivalent values for this test.
    monkeypatch.setattr(cfg, "HIGH_TEMP_WARNING_C", 37.5)
    monkeypatch.setattr(cfg, "CRITICAL_HIGH_TEMP_C", 38.0)
    monkeypatch.setattr(cfg, "LOW_TEMP_WARNING_C", 35.5)

    mock_sys_status.return_value = {
        "ppg_status": "online",
        "temperature_sensor_status": "online",
        "database_status": "connected",
        "hardware_mode": "real_hardware",
        "timestamp": "2026-05-24T07:00:00Z"
    }
    mock_sensor.return_value = {
        "patient_id": "baby_001",
        "timestamp": "2026-05-24T07:00:00Z",
        "heart_rate": 140.0,
        "spo2": 98.0,
    }
    mock_inc.return_value = {"air_temp": 36.5, "humidity": 55.0}
    mock_sensor_window.return_value = []
    mock_preds.return_value = {
        "apnea": {"success": True, "status": "Low Risk", "probability": 0.1},
        "sepsis": {
            "success": True,
            "physiological_deterioration_percentage": 25.0,
            "main_contributors": [],
        },
    }

    resp = client.get("/api/system/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["prevention"]["prevention_state"] != "DISABLED"
    assert data["thermal"]["temperature_status"] == "Normal"
    assert data["humidity"]["humidity_status"] == "Normal"
    assert data["sepsis"]["risk_level"] == "Low"


@patch("backend.routes.prevention.log_system_event")
@patch("backend.control.system_state.log_system_event")
def test_prevention_acknowledge(mock_log_state, mock_log_route):
    """Verify that acknowledging prevention alarm logs the event and updates the state machine."""
    # Force state machine into emergency stopped by actually completing a
    # termination burst (on_rescue_recheck is now idempotent and only
    # transitions when called while genuinely EMERGENCY_STOPPED — see Part 2
    # auto-recovery fix in apnea_prevention.py).
    prevention_manager.on_confirmed_apnea()
    prevention_manager._rescue_end_time = prevention_manager._clock()
    prevention_manager.tick()
    assert prevention_manager.state == "EMERGENCY_STOPPED"

    resp = client.post("/api/prevention/acknowledge")
    assert resp.status_code == 200
    assert resp.json()["status"]["prevention_state"] == "IDLE"
    mock_log_route.assert_called_once()

