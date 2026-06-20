"""
Tests for Committee Demo Mode.

Covers:
  * query_sensor_window / camera window optional demo filters + live exclusion.
  * ML services forwarding demo filters to the window query.
  * Demo context state (activate / get / expire / clear).
  * System loop passing demo filters only to the targeted model.
  * Demo API gating (403) and that seeding never touches actuators.
  * Live latest vitals excluding demo/test data.
"""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from backend.db import influx_client
from backend.ml import apnea_service, sepsis_service
from backend.control import system_loop, system_state
from backend.neoguard_config import cfg
from backend import config
from backend.main import app


# ---------------------------------------------------------------------------
# Fake Influx client that records executed Flux queries
# ---------------------------------------------------------------------------
class _FakeQueryApi:
    def __init__(self, sink):
        self.sink = sink

    def query(self, q, org=None):
        self.sink.append(q)
        return []


class _FakeClient:
    def __init__(self, sink):
        self.sink = sink

    def query_api(self):
        return _FakeQueryApi(self.sink)

    def close(self):
        pass


@pytest.fixture
def captured_queries(monkeypatch):
    sink = []
    monkeypatch.setattr(influx_client, "get_influx_client", lambda: _FakeClient(sink))
    return sink


# ---------------------------------------------------------------------------
# Phase 3 — query_sensor_window filters
# ---------------------------------------------------------------------------
def test_window_no_filters_excludes_demo_and_has_no_inclusion(captured_queries):
    influx_client.query_sensor_window("baby_001", 8)
    joined = "\n".join(captured_queries)
    # Live mode: excludes seeded demo/test points, no positive demo inclusion.
    assert 'r["source"] != "committee_demo"' in joined
    assert 'r["test_mode"] != "true"' in joined
    assert 'r["source"] == "committee_demo"' not in joined
    assert 'r["timeline_id"] ==' not in joined


def test_window_source_filter_includes_source(captured_queries):
    influx_client.query_sensor_window("baby_001", 8, source_filter="committee_demo")
    joined = "\n".join(captured_queries)
    assert 'r["source"] == "committee_demo"' in joined
    # In demo mode we do NOT add the live-exclusion filter.
    assert 'r["source"] != "committee_demo"' not in joined


def test_window_timeline_filter_includes_timeline(captured_queries):
    influx_client.query_sensor_window("baby_001", 8, timeline_id="tl_123")
    joined = "\n".join(captured_queries)
    assert 'r["timeline_id"] == "tl_123"' in joined


def test_window_both_filters(captured_queries):
    influx_client.query_sensor_window(
        "baby_001", 8, source_filter="committee_demo", timeline_id="tl_123"
    )
    joined = "\n".join(captured_queries)
    assert 'r["source"] == "committee_demo"' in joined
    assert 'r["timeline_id"] == "tl_123"' in joined


def test_camera_window_filters(captured_queries):
    influx_client.query_camera_respiration_window(
        "baby_001", 8, source_filter="committee_demo", timeline_id="tl_9"
    )
    joined = "\n".join(captured_queries)
    assert 'r["source"] == "committee_demo"' in joined
    assert 'r["timeline_id"] == "tl_9"' in joined


def test_flux_escaping_of_tag_values(captured_queries):
    influx_client.query_sensor_window("baby_001", 8, timeline_id='a"b')
    joined = "\n".join(captured_queries)
    assert 'a\\"b' in joined  # the embedded quote is escaped


# ---------------------------------------------------------------------------
# Phase 4 — live latest vitals exclude demo/test data
# ---------------------------------------------------------------------------
def test_latest_sensor_values_excludes_demo(captured_queries):
    influx_client.query_latest_sensor_values("baby_001")
    joined = "\n".join(captured_queries)
    assert 'r["source"] != "committee_demo"' in joined
    assert 'r["test_mode"] != "true"' in joined


# ---------------------------------------------------------------------------
# Phase 5 — ML services forward filters to the window query
# ---------------------------------------------------------------------------
def test_predict_apnea_forwards_filters(monkeypatch):
    calls = {}

    def fake_window(patient_id, minutes, **kwargs):
        calls["kwargs"] = kwargs
        return []  # empty → success=False, but filters already forwarded

    monkeypatch.setattr(influx_client, "query_sensor_window", fake_window)
    res = apnea_service.predict_apnea(
        "baby_001", window_minutes=7.5, source_filter="committee_demo", timeline_id="tl_1"
    )
    assert calls["kwargs"] == {"source_filter": "committee_demo", "timeline_id": "tl_1"}
    assert res["demo_mode"] is True
    assert res["data_source"] == "committee_demo"
    assert res["timeline_id"] == "tl_1"


def test_predict_apnea_live_has_no_filter_kwargs(monkeypatch):
    calls = {}

    def fake_window(patient_id, minutes, **kwargs):
        calls["kwargs"] = kwargs
        return []

    monkeypatch.setattr(influx_client, "query_sensor_window", fake_window)
    res = apnea_service.predict_apnea("baby_001", window_minutes=7.5)
    assert calls["kwargs"] == {}  # live call signature unchanged
    assert res["demo_mode"] is False
    assert res["data_source"] == "live"


def test_predict_sepsis_forwards_filters(monkeypatch):
    calls = {}

    def fake_window(patient_id, minutes, **kwargs):
        calls["kwargs"] = kwargs
        return []

    monkeypatch.setattr(influx_client, "query_sensor_window", fake_window)
    res = sepsis_service.predict_sepsis(
        "baby_001", window_minutes=360.0, source_filter="committee_demo", timeline_id="tl_2"
    )
    assert calls["kwargs"] == {"source_filter": "committee_demo", "timeline_id": "tl_2"}
    assert res["demo_mode"] is True


# ---------------------------------------------------------------------------
# Phase 2 — demo context state
# ---------------------------------------------------------------------------
def test_demo_context_activate_get_clear():
    system_state.demo_context.clear()
    assert system_state.get_active_demo_context() is None  # live mode

    system_state.demo_context.activate(
        case_name="s2", patient_id="baby_001", source="committee_demo",
        timeline_id="tl_x", target_models=["apnea"], ttl_sec=300,
    )
    ctx = system_state.get_active_demo_context()
    assert ctx is not None
    assert ctx["case_name"] == "s2"
    assert ctx["target_models"] == ["apnea"]
    assert ctx["remaining_sec"] > 0

    system_state.demo_context.clear()
    assert system_state.get_active_demo_context() is None


def test_demo_context_expires():
    system_state.demo_context.activate(
        case_name="s2", patient_id="baby_001", source="committee_demo",
        timeline_id="tl_x", target_models=["apnea"], ttl_sec=300,
    )
    # Force expiry and confirm we transparently return to live mode.
    system_state.demo_context._expires_at = time.time() - 1
    assert system_state.get_active_demo_context() is None
    system_state.demo_context.clear()


def test_only_one_context_active_replaces():
    system_state.demo_context.activate(
        case_name="s2", patient_id="baby_001", source="committee_demo",
        timeline_id="tl_a", target_models=["apnea"], ttl_sec=300,
    )
    system_state.demo_context.activate(
        case_name="s3", patient_id="baby_001", source="committee_demo",
        timeline_id="tl_b", target_models=["sepsis"], ttl_sec=300,
    )
    ctx = system_state.get_active_demo_context()
    assert ctx["case_name"] == "s3"
    assert ctx["timeline_id"] == "tl_b"
    system_state.demo_context.clear()


# ---------------------------------------------------------------------------
# Phase 6 — system loop passes demo filters only to the targeted model
# ---------------------------------------------------------------------------
@pytest.fixture
def loop_mocks(monkeypatch):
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
    monkeypatch.setattr(
        system_loop, "detect_apnea_live",
        lambda **kwargs: {
            "detection_class": "no_apnea", "confirmed_apnea": False,
            "rescue_action_requested": False, "reasons": [],
        },
    )

    apnea_calls = []
    sepsis_calls = []

    def mock_predict_apnea(patient_id, window_minutes=7.5, source_filter=None, timeline_id=None):
        apnea_calls.append({"source_filter": source_filter, "timeline_id": timeline_id})
        return {"success": False, "data_status": "missing", "error": "no data"}

    def mock_predict_sepsis(patient_id, window_minutes=360.0, source_filter=None, timeline_id=None):
        sepsis_calls.append({"source_filter": source_filter, "timeline_id": timeline_id})
        return {"success": False, "data_status": "missing", "error": "no data"}

    monkeypatch.setattr(system_loop.apnea_service, "predict_apnea", mock_predict_apnea)
    monkeypatch.setattr(system_loop.sepsis_service, "predict_sepsis", mock_predict_sepsis)
    monkeypatch.setattr(system_loop.cfg, "APNEA_PREDICTION_INTERVAL_SEC", 0)
    monkeypatch.setattr(system_loop.cfg, "SEPSIS_PREDICTION_INTERVAL_SEC", 0)
    return {"apnea_calls": apnea_calls, "sepsis_calls": sepsis_calls}


def _run_one_iteration():
    async def _runner():
        try:
            await asyncio.wait_for(system_loop.run_system_control_loop(interval_sec=0.01), timeout=0.05)
        except asyncio.TimeoutError:
            pass

    asyncio.run(_runner())


def test_loop_no_demo_context_passes_no_filters(loop_mocks):
    system_state.demo_context.clear()
    _run_one_iteration()
    assert loop_mocks["apnea_calls"]
    assert loop_mocks["sepsis_calls"]
    assert loop_mocks["apnea_calls"][-1] == {"source_filter": None, "timeline_id": None}
    assert loop_mocks["sepsis_calls"][-1] == {"source_filter": None, "timeline_id": None}


def test_loop_apnea_demo_only_filters_apnea(loop_mocks):
    system_state.demo_context.activate(
        case_name="s2", patient_id=config.PATIENT_ID, source="committee_demo",
        timeline_id="tl_apnea", target_models=["apnea"], ttl_sec=300,
    )
    try:
        _run_one_iteration()
    finally:
        system_state.demo_context.clear()
    assert loop_mocks["apnea_calls"][-1] == {
        "source_filter": "committee_demo", "timeline_id": "tl_apnea"
    }
    # Sepsis is NOT targeted → stays live.
    assert loop_mocks["sepsis_calls"][-1] == {"source_filter": None, "timeline_id": None}


def test_loop_sepsis_demo_only_filters_sepsis(loop_mocks):
    system_state.demo_context.activate(
        case_name="s3", patient_id=config.PATIENT_ID, source="committee_demo",
        timeline_id="tl_sepsis", target_models=["sepsis"], ttl_sec=300,
    )
    try:
        _run_one_iteration()
    finally:
        system_state.demo_context.clear()
    assert loop_mocks["sepsis_calls"][-1] == {
        "source_filter": "committee_demo", "timeline_id": "tl_sepsis"
    }
    assert loop_mocks["apnea_calls"][-1] == {"source_filter": None, "timeline_id": None}


# ---------------------------------------------------------------------------
# Phase 9 — demo API gating + no actuator side effects
# ---------------------------------------------------------------------------
client = TestClient(app)


def test_demo_status_unauthenticated_ok():
    r = client.get("/api/demo/status")
    assert r.status_code == 200
    assert "enabled" in r.json()


def test_demo_seed_blocked_when_disabled(monkeypatch):
    monkeypatch.setattr(cfg, "ENABLE_SCENARIO_TESTING", False)
    monkeypatch.setattr(cfg, "DEMO_MODE_ENABLED", False)
    for path in ("/api/demo/seed/stable", "/api/demo/seed/apnea",
                 "/api/demo/seed/sepsis", "/api/demo/reset"):
        r = client.post(path)
        assert r.status_code == 403, path


def test_demo_seed_apnea_activates_context_no_actuator(monkeypatch):
    from backend.routes import demo as demo_route

    monkeypatch.setattr(cfg, "DEMO_MODE_ENABLED", True)
    monkeypatch.setattr(cfg, "ENABLE_SCENARIO_TESTING", False)

    seeded_meta = {
        "patient_id": config.PATIENT_ID,
        "source": "committee_demo",
        "timeline_id": "tl_route_apnea",
        "points_written": 100,
        "timeline_start": __import__("datetime").datetime.now(),
        "timeline_end": __import__("datetime").datetime.now(),
    }
    monkeypatch.setattr(demo_route, "seed_timeline_case", lambda **kw: seeded_meta)

    # Spy: the demo route must NEVER call the prevention manager.
    called = {"prevention": False}
    monkeypatch.setattr(
        system_state.prevention_manager, "on_apnea_prediction",
        lambda *a, **k: called.__setitem__("prevention", True),
    )

    r = client.post("/api/demo/seed/apnea")
    assert r.status_code == 200
    body = r.json()
    assert body["timeline_id"] == "tl_route_apnea"
    assert body["target_models"] == ["apnea"]
    assert called["prevention"] is False

    ctx = system_state.get_active_demo_context()
    assert ctx is not None and ctx["case_name"] == "s2"
    system_state.demo_context.clear()


def test_demo_reset_clears_context(monkeypatch):
    monkeypatch.setattr(cfg, "DEMO_MODE_ENABLED", True)
    system_state.demo_context.activate(
        case_name="s2", patient_id=config.PATIENT_ID, source="committee_demo",
        timeline_id="tl_r", target_models=["apnea"], ttl_sec=300,
    )
    r = client.post("/api/demo/reset")
    assert r.status_code == 200
    assert system_state.get_active_demo_context() is None
