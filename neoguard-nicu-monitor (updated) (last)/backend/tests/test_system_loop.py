"""
Tests for the background system control loop (Part 7).

These run run_system_control_loop() for a bounded number of iterations with
all I/O mocked, to verify scheduling structure rather than real hardware/DB
behaviour.
"""

import asyncio
import pytest

from backend.control import system_loop, system_state


@pytest.fixture
def fast_predictions(monkeypatch):
    """Mock all I/O the loop touches so a real iteration can run safely."""
    monkeypatch.setattr(
        system_loop.influx_client, "query_latest_incubator_values",
        lambda patient_id: {"air_temp": None, "humidity": None, "data_status": "missing"},
    )
    monkeypatch.setattr(
        system_loop.influx_client, "query_latest_sensor_values",
        lambda patient_id: {
            "heart_rate": None, "spo2": None, "breathing_detected": None,
            "time_since_last_breath_sec": None, "max_pause_sec": None,
        },
    )
    monkeypatch.setattr(system_loop.influx_client, "write_apnea_detection_event", lambda *a, **k: None)
    monkeypatch.setattr(system_loop, "log_system_event", lambda *a, **k: None)
    monkeypatch.setattr(system_loop, "store_prediction_in_influx", lambda *a, **k: None)
    monkeypatch.setattr(system_loop, "update_latest_detection", lambda *a, **k: None)

    sepsis_calls = []
    apnea_calls = []

    def mock_predict_sepsis(patient_id, window_minutes=360.0):
        sepsis_calls.append(patient_id)
        return {"success": False, "data_status": "missing", "error": "no data (test)"}

    def mock_predict_apnea(patient_id, window_minutes=7.5):
        apnea_calls.append(patient_id)
        return {"success": False, "data_status": "missing", "error": "no data (test)"}

    monkeypatch.setattr(system_loop.sepsis_service, "predict_sepsis", mock_predict_sepsis)
    monkeypatch.setattr(system_loop.apnea_service, "predict_apnea", mock_predict_apnea)

    # No confirmed apnea / no rescue, by default — overridden per-test.
    monkeypatch.setattr(
        system_loop, "detect_apnea_live",
        lambda **kwargs: {
            "detection_class": "no_apnea", "confirmed_apnea": False,
            "rescue_action_requested": False, "reasons": [],
        },
    )

    return {"sepsis_calls": sepsis_calls, "apnea_calls": apnea_calls}


async def _run_one_iteration_async():
    try:
        await asyncio.wait_for(system_loop.run_system_control_loop(interval_sec=0.01), timeout=0.05)
    except asyncio.TimeoutError:
        pass


def _run_one_iteration():
    """Sync wrapper — no pytest-asyncio dependency required."""
    asyncio.run(_run_one_iteration_async())


class TestSepsisSchedulingIndependence:
    """Part 7: sepsis prediction must not be nested under rescue/emergency logic."""

    def test_sepsis_runs_during_confirmed_apnea(self, monkeypatch, fast_predictions):
        # Force the rescue/confirmed-apnea branch to fire this tick.
        monkeypatch.setattr(
            system_loop, "detect_apnea_live",
            lambda **kwargs: {
                "detection_class": "apnea_event", "confirmed_apnea": True,
                "rescue_action_requested": True, "reasons": ["test"],
            },
        )
        monkeypatch.setattr(system_loop.cfg, "SEPSIS_PREDICTION_INTERVAL_SEC", 0)
        monkeypatch.setattr(system_loop.cfg, "APNEA_PREDICTION_INTERVAL_SEC", 999999)

        _run_one_iteration()

        assert system_state.prevention_manager.state.value in ("RESCUE_ACTIVE", "EMERGENCY_STOPPED")
        assert len(fast_predictions["sepsis_calls"]) >= 1, (
            "Sepsis prediction must run even while a confirmed-apnea/rescue "
            "event is being handled in the same tick — it must not be nested "
            "under that branch."
        )

    def test_apnea_prediction_runs_when_idle(self, monkeypatch, fast_predictions):
        monkeypatch.setattr(system_loop.cfg, "SEPSIS_PREDICTION_INTERVAL_SEC", 999999)
        monkeypatch.setattr(system_loop.cfg, "APNEA_PREDICTION_INTERVAL_SEC", 0)

        _run_one_iteration()

        assert len(fast_predictions["apnea_calls"]) >= 1

    def test_apnea_prediction_runs_during_confirmed_apnea(self, monkeypatch, fast_predictions):
        """
        Previously, scheduled apnea prediction was nested inside the
        if/elif/else that handles confirmed-apnea/rescue, so it never ran
        while apnea was confirmed. It must now run unconditionally.
        """
        monkeypatch.setattr(
            system_loop, "detect_apnea_live",
            lambda **kwargs: {
                "detection_class": "apnea_event", "confirmed_apnea": True,
                "rescue_action_requested": True, "reasons": ["test"],
            },
        )
        monkeypatch.setattr(system_loop.cfg, "SEPSIS_PREDICTION_INTERVAL_SEC", 999999)
        monkeypatch.setattr(system_loop.cfg, "APNEA_PREDICTION_INTERVAL_SEC", 0)

        _run_one_iteration()

        assert len(fast_predictions["apnea_calls"]) >= 1
