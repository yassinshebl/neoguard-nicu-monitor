"""
Tests for camera respiration integration:
  - extract_camera_respiratory_features
  - extract_camera_respiratory_features_for_detection
  - query_camera_respiration_window (mocked)
  - query_latest_camera_respiration (mocked)
  - detect_apnea_from_window with camera data (mocked InfluxDB)
  - detect_apnea_from_window without camera data (missing warning)
  - Server mode: no hardware initialization
"""

import pytest
from unittest.mock import patch, MagicMock

from backend.ml.feature_extraction import (
    extract_camera_respiratory_features,
    extract_camera_respiratory_features_for_detection,
)
from backend.ml.apnea_detection_service import detect_apnea_live


# ─── Sample camera points ────────────────────────────────────────────────────

def _make_camera_points(n=10, mean_rr=40.0, max_pause=0.0, time_since=0.0):
    """Generate synthetic camera_respiration InfluxDB records."""
    return [
        {
            "patient_id": "baby_001",
            "timestamp": f"2024-01-01T00:00:{i:02d}Z",
            "mean_rr": mean_rr,
            "min_rr": mean_rr - 5.0,
            "max_rr": mean_rr + 5.0,
            "std_rr": 2.0,
            "mean_ibi": 60.0 / mean_rr if mean_rr > 0 else 0.0,
            "std_ibi": 0.1,
            "num_breaths": 40,
            "time_since_last_breath_sec": time_since,
            "max_pause_sec": max_pause,
            "pause_count_10s": 1 if max_pause >= 10 else 0,
            "pause_count_20s": 1 if max_pause >= 20 else 0,
            "pause_count_30s": 1 if max_pause >= 30 else 0,
            "total_pause_duration_sec": max_pause if max_pause >= 10 else 0.0,
            "has_pause_10s": 1 if max_pause >= 10 else 0,
            "has_pause_20s": 1 if max_pause >= 20 else 0,
            "has_pause_30s": 1 if max_pause >= 30 else 0,
            "breathing_detected": 1.0,
            "signal_quality": "good",
            "signal_quality_score": 1.0,
        }
        for i in range(n)
    ]


# ─── extract_camera_respiratory_features ─────────────────────────────────────

class TestExtractCameraRespiratoryFeatures:

    def test_empty_points_returns_nan_defaults(self):
        features = extract_camera_respiratory_features([])
        import math
        assert math.isnan(features["mean_rr"])
        assert features["num_breaths"] == 0
        assert features["max_pause_sec"] == 0.0
        assert features["time_since_last_breath_sec"] == 0.0

    def test_normal_breathing_features(self):
        points = _make_camera_points(n=10, mean_rr=40.0)
        features = extract_camera_respiratory_features(points)
        assert abs(features["mean_rr"] - 40.0) < 1.0
        assert features["has_pause_10s"] == 0
        assert features["has_pause_20s"] == 0
        assert features["has_pause_30s"] == 0
        assert features["max_pause_sec"] == 0.0

    def test_warning_pause_detected(self):
        points = _make_camera_points(n=5, max_pause=12.0)
        features = extract_camera_respiratory_features(points)
        assert features["has_pause_10s"] == 1
        assert features["max_pause_sec"] >= 12.0

    def test_apnea_pause_detected(self):
        points = _make_camera_points(n=5, max_pause=22.0)
        features = extract_camera_respiratory_features(points)
        assert features["has_pause_20s"] == 1
        assert features["max_pause_sec"] >= 22.0

    def test_critical_pause_detected(self):
        points = _make_camera_points(n=5, max_pause=32.0)
        features = extract_camera_respiratory_features(points)
        assert features["has_pause_30s"] == 1
        assert features["max_pause_sec"] >= 32.0


# ─── extract_camera_respiratory_features_for_detection ───────────────────────

class TestExtractCameraRespiratoryFeaturesForDetection:

    def test_effective_pause_uses_max_of_time_since_and_max_pause(self):
        # time_since_last_breath_sec is larger
        points = _make_camera_points(n=3, max_pause=5.0, time_since=25.0)
        features = extract_camera_respiratory_features_for_detection(points)
        assert features["effective_pause_sec"] == 25.0

    def test_effective_pause_uses_max_pause_when_larger(self):
        points = _make_camera_points(n=3, max_pause=22.0, time_since=3.0)
        features = extract_camera_respiratory_features_for_detection(points)
        assert features["effective_pause_sec"] == 22.0

    def test_effective_pause_zero_when_no_pause(self):
        points = _make_camera_points(n=5, max_pause=0.0, time_since=0.0)
        features = extract_camera_respiratory_features_for_detection(points)
        assert features["effective_pause_sec"] == 0.0

    def test_empty_points_effective_pause_zero(self):
        features = extract_camera_respiratory_features_for_detection([])
        assert features["effective_pause_sec"] == 0.0


# ─── Live detection with camera pause fields ─────────────────────────────────

class TestLiveDetectionWithCameraPause:

    def test_live_camera_pause_triggers_apnea(self):
        result = detect_apnea_live(
            time_since_last_breath_sec=22.0,
            max_pause_sec=18.0,
        )
        assert result["detection_class"] == "apnea_event"
        assert result["detection_method"] == "rule_based_live"

    def test_live_camera_max_pause_triggers_apnea(self):
        result = detect_apnea_live(
            time_since_last_breath_sec=3.0,
            max_pause_sec=25.0,
        )
        assert result["detection_class"] == "apnea_event"

    def test_live_camera_pause_triggers_critical(self):
        result = detect_apnea_live(
            time_since_last_breath_sec=32.0,
            max_pause_sec=0.0,
        )
        assert result["detection_class"] == "critical_event"

    def test_live_camera_no_pause_no_vitals_no_apnea(self):
        result = detect_apnea_live(
            time_since_last_breath_sec=2.0,
            max_pause_sec=0.0,
        )
        assert result["detection_class"] == "no_apnea"


# ─── Window detection with/without camera data ───────────────────────────────

class TestWindowDetectionCameraIntegration:

    def test_window_detection_with_camera_data(self):
        """When camera data is present, detection uses camera pause fields."""
        camera_points = _make_camera_points(n=5, max_pause=22.0, time_since=22.0)
        vital_points = [
            {"heart_rate": 130.0, "spo2": 96.0, "skin_temp": 36.5,
             "respiration_rate": None, "timestamp": "2024-01-01T00:00:00Z"}
        ] * 5

        with patch("backend.db.influx_client.query_camera_respiration_window",
                   return_value=camera_points), \
             patch("backend.db.influx_client.query_sensor_window",
                   return_value=vital_points):
            from backend.ml.apnea_detection_service import detect_apnea_from_window
            result = detect_apnea_from_window("baby_001", window_minutes=1.0)

        assert result["success"] is True
        assert result["camera_data_available"] is True
        assert result["detection_class"] in ("apnea_event", "critical_event")

    def test_window_detection_without_camera_data_includes_warning(self):
        """When camera data is absent, result includes camera_respiration_missing warning."""
        vital_points = [
            {"heart_rate": 130.0, "spo2": 96.0, "skin_temp": 36.5,
             "respiration_rate": None, "timestamp": "2024-01-01T00:00:00Z"}
        ] * 5

        with patch("backend.db.influx_client.query_camera_respiration_window",
                   return_value=[]), \
             patch("backend.db.influx_client.query_sensor_window",
                   return_value=vital_points):
            from backend.ml.apnea_detection_service import detect_apnea_from_window
            result = detect_apnea_from_window("baby_001", window_minutes=1.0)

        assert result["success"] is True
        assert result["camera_data_available"] is False
        warnings = result.get("warnings", [])
        assert any("camera_respiration_missing" in w for w in warnings)

    def test_window_detection_no_data_at_all(self):
        """When both camera and vitals are missing, success=True with warnings."""
        with patch("backend.db.influx_client.query_camera_respiration_window",
                   return_value=[]), \
             patch("backend.db.influx_client.query_sensor_window",
                   return_value=[]):
            from backend.ml.apnea_detection_service import detect_apnea_from_window
            result = detect_apnea_from_window("baby_001", window_minutes=1.0)

        assert result["success"] is True
        assert result["camera_data_available"] is False


# ─── Server does not initialize hardware ─────────────────────────────────────

class TestServerModeNeverInitializesHardware:

    def test_server_mode_hardware_not_initialized(self):
        """Server role must never call initialize_hardware()."""
        from backend.control.system_state import is_hardware_initialized
        # On the server (DEPLOYMENT_ROLE=server, ENABLE_CONTROL_LOOP=false),
        # hardware is never initialized at startup.
        # This test verifies the flag remains False in test context.
        assert is_hardware_initialized() is False

    def test_neoguard_config_svs_audio_disabled_by_default(self):
        """SVS audio must default to False (server-safe)."""
        from backend.neoguard_config import NeoGuardConfig
        import os
        # Without SVS_AUDIO_ENABLED env var, must default to False
        env_backup = os.environ.pop("SVS_AUDIO_ENABLED", None)
        try:
            cfg = NeoGuardConfig()
            assert cfg.SVS_AUDIO_ENABLED is False
        finally:
            if env_backup is not None:
                os.environ["SVS_AUDIO_ENABLED"] = env_backup

    def test_neoguard_config_arduino_disabled_by_default(self):
        """Arduino serial must default to False (server-safe)."""
        from backend.neoguard_config import NeoGuardConfig
        import os
        env_backup = os.environ.pop("ARDUINO_SERIAL_ENABLED", None)
        try:
            cfg = NeoGuardConfig()
            assert cfg.ARDUINO_SERIAL_ENABLED is False
        finally:
            if env_backup is not None:
                os.environ["ARDUINO_SERIAL_ENABLED"] = env_backup

    def test_respiration_settling_delay_default(self):
        """RESPIRATION_SETTLING_DELAY_SEC must default to 2."""
        from backend.neoguard_config import NeoGuardConfig
        import os
        for key in ("RESPIRATION_SETTLING_DELAY_SEC", "RADAR_SETTLING_DELAY_SEC"):
            os.environ.pop(key, None)
        cfg = NeoGuardConfig()
        assert cfg.RESPIRATION_SETTLING_DELAY_SEC == 2
