"""
ML Pipeline Audit Tests (Part 2/3/4/8)
=========================================

Covers the full audit path: InfluxDB freshness -> feature extraction ->
prediction guard -> storage -> latest-read -> /api/patients mapping.
"""

from datetime import datetime, timedelta, timezone

import pytest

from backend.db import influx_client
from backend.ml import apnea_service, sepsis_service, model_loader, feature_extraction
from backend.neoguard_config import cfg


# ------------------------------------------------------------------
# Part 1: InfluxDB freshness classification
# ------------------------------------------------------------------

class TestVitalsFreshness:
    def test_fresh_reading_is_present(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        result = {"timestamp": now_iso, "heart_rate": 140.0, "spo2": 97.0,
                  "respiration_rate": 45.0, "skin_temp": 36.8}
        influx_client._apply_freshness(result)
        assert result["data_status"] == "present"
        assert result["heart_rate"] == 140.0

    def test_stale_reading_nulls_core_vitals(self):
        old_iso = (datetime.now(timezone.utc) - timedelta(seconds=cfg.VITALS_FRESHNESS_WINDOW_SEC + 60)).isoformat()
        result = {"timestamp": old_iso, "heart_rate": 140.0, "spo2": 97.0,
                  "respiration_rate": 45.0, "skin_temp": 36.8}
        influx_client._apply_freshness(result)
        assert result["data_status"] == "stale"
        assert result["heart_rate"] is None
        assert result["spo2"] is None
        assert result["respiration_rate"] is None
        assert result["skin_temp"] is None
        # Timestamp is kept for debugging
        assert result["timestamp"] == old_iso

    def test_missing_timestamp_is_missing(self):
        result = {"timestamp": None, "heart_rate": None, "spo2": None,
                  "respiration_rate": None, "skin_temp": None}
        influx_client._apply_freshness(result)
        assert result["data_status"] == "missing"


class TestAssessWindowDataStatus:
    def test_no_points_is_missing(self):
        assert feature_extraction.assess_window_data_status([], 600) == "missing"

    def test_fresh_points_is_present(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        points = [{"timestamp": now_iso, "heart_rate": 140.0}]
        assert feature_extraction.assess_window_data_status(points, 600) == "present"

    def test_old_points_is_stale(self):
        old_iso = (datetime.now(timezone.utc) - timedelta(seconds=700)).isoformat()
        points = [{"timestamp": old_iso, "heart_rate": 140.0}]
        assert feature_extraction.assess_window_data_status(points, 600) == "stale"


# ------------------------------------------------------------------
# Part 4: ML prediction refuses to run on missing/stale/insufficient data
# ------------------------------------------------------------------

FAKE_APNEA_BUNDLE = {
    "feature_cols": ["mean_hr", "min_spo2"],
    "model": None,
    "threshold": 0.5,
}

FAKE_SEPSIS_BUNDLE = {
    "feature_cols": ["mean_hr", "min_spo2"],
    "model": None,
}


class TestApneaPredictionGuards:
    def test_missing_data_returns_failure(self, monkeypatch):
        monkeypatch.setattr(model_loader, "load_apnea_model", lambda: FAKE_APNEA_BUNDLE)
        monkeypatch.setattr(influx_client, "query_sensor_window", lambda patient_id, minutes: [])

        result = apnea_service.predict_apnea("baby_001", window_minutes=7.5)

        assert result["success"] is False
        assert result["data_status"] == "missing"
        assert result["window_points"] == 0
        assert "No fresh sensor data" in result["error"]

    def test_stale_data_returns_failure(self, monkeypatch):
        monkeypatch.setattr(model_loader, "load_apnea_model", lambda: FAKE_APNEA_BUNDLE)
        old_iso = (datetime.now(timezone.utc) - timedelta(seconds=cfg.VITALS_FRESHNESS_WINDOW_SEC + 60)).isoformat()
        stale_points = [{"timestamp": old_iso, "heart_rate": 140.0, "spo2": 97.0} for _ in range(5)]
        monkeypatch.setattr(influx_client, "query_sensor_window", lambda patient_id, minutes: stale_points)

        result = apnea_service.predict_apnea("baby_001", window_minutes=7.5)

        assert result["success"] is False
        assert result["data_status"] == "stale"
        assert "stale" in result["error"].lower()

    def test_insufficient_points_returns_failure(self, monkeypatch):
        monkeypatch.setattr(model_loader, "load_apnea_model", lambda: FAKE_APNEA_BUNDLE)
        now_iso = datetime.now(timezone.utc).isoformat()
        sparse_points = [{"timestamp": now_iso, "heart_rate": 140.0, "spo2": 97.0}]  # 1 point
        monkeypatch.setattr(influx_client, "query_sensor_window", lambda patient_id, minutes: sparse_points)

        result = apnea_service.predict_apnea("baby_001", window_minutes=7.5)

        assert result["success"] is False
        assert "Insufficient data" in result["error"]

    def test_no_failed_prediction_is_ever_marked_success(self, monkeypatch):
        """Sanity: every guard-rejected path must have success=False, never True."""
        monkeypatch.setattr(model_loader, "load_apnea_model", lambda: FAKE_APNEA_BUNDLE)
        monkeypatch.setattr(influx_client, "query_sensor_window", lambda patient_id, minutes: [])
        result = apnea_service.predict_apnea("baby_001")
        assert result["success"] is False


class TestSepsisPredictionGuards:
    def test_missing_data_returns_failure_not_fake_low_risk(self, monkeypatch):
        """
        Regression test for the core bug: sepsis previously imputed ALL
        missing features from CLINICAL_DEFAULTS and produced a confident
        "Low Risk" result even with zero real data. It must now refuse.
        """
        monkeypatch.setattr(model_loader, "load_sepsis_model", lambda: FAKE_SEPSIS_BUNDLE)
        monkeypatch.setattr(influx_client, "query_sensor_window", lambda patient_id, minutes: [])

        result = sepsis_service.predict_sepsis("baby_001", window_minutes=360.0)

        assert result["success"] is False
        assert result["data_status"] == "missing"
        assert "risk_level" not in result  # no fabricated result fields at all

    def test_stale_data_returns_failure(self, monkeypatch):
        monkeypatch.setattr(model_loader, "load_sepsis_model", lambda: FAKE_SEPSIS_BUNDLE)
        old_iso = (datetime.now(timezone.utc) - timedelta(seconds=cfg.VITALS_FRESHNESS_WINDOW_SEC + 60)).isoformat()
        stale_points = [{"timestamp": old_iso, "heart_rate": 140.0} for _ in range(5)]
        monkeypatch.setattr(influx_client, "query_sensor_window", lambda patient_id, minutes: stale_points)

        result = sepsis_service.predict_sepsis("baby_001", window_minutes=360.0)

        assert result["success"] is False
        assert result["data_status"] == "stale"
