import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pytest
import numpy as np
from backend.ml import feature_extraction

# Example feature columns matching the models
apnea_cols = [
    'mean_hr', 'std_hr', 'min_hr', 'max_hr', 'mean_rri', 'std_rri', 'rmssd',
    'nn50', 'pnn50', 'num_rpeaks', 'brady_count_100', 'brady_count_80', 'brady_count_60',
    'brady_duration_total_sec', 'brady_min_hr', 'has_bradycardia', 'mean_rr',
    'std_rr', 'min_rr', 'max_rr', 'mean_ibi', 'std_ibi', 'num_breaths',
    'max_pause_sec', 'pause_count_10s', 'pause_count_20s', 'pause_count_30s',
    'total_pause_duration_sec', 'has_pause_10s', 'has_pause_20s', 'has_pause_30s',
    'mean_spo2', 'min_spo2', 'spo2_std', 'spo2_drop', 'desaturation_flag',
    'spo2_below_88_flag', 'spo2_below_85_flag', 'spo2_below_80_flag'
]

sepsis_cols = apnea_cols + [
    'temperature_c', 'apnea_event_count_6h', 'brady_burden_6h',
    'pause_burden_6h', 'desat_burden_6h', 'spo2_instability_count_6h'
]


def test_feature_extraction_stable():
    """Verify that a normal physiological window returns standard expected baseline numbers."""
    stable_window = []
    for _ in range(90):  # 7.5 minutes @ 5s write intervals
        stable_window.append({
            "heart_rate": 140.0,
            "spo2": 98.0,
            "respiration_rate": 45.0,
            "skin_temp": 36.8
        })
        
    feats = feature_extraction.extract_apnea_features(stable_window, apnea_cols)
    
    assert feats["mean_hr"] == 140.0
    assert feats["mean_spo2"] == 98.0
    assert feats["has_bradycardia"] == 0
    assert feats["has_pause_10s"] == 0
    assert feats["desaturation_flag"] == 0
    
    # Assert no infinity values
    for col in apnea_cols:
        assert col in feats
        assert not np.isinf(feats[col])


def test_feature_extraction_apnea_like():
    """Verify that an apnea-like window with low RR, HR, and SpO2 returns elevated pause and brady metrics."""
    apnea_window = []
    
    # Stable first 40 points (200 seconds)
    for _ in range(40):
        apnea_window.append({
            "heart_rate": 140.0, "spo2": 97.0, "respiration_rate": 45.0, "skin_temp": 36.8
        })
        
    # Apnea event: low respiration < 15 for 6 points (30s duration), HR drops < 100, SpO2 drops < 90
    for _ in range(6):
        apnea_window.append({
            "heart_rate": 90.0, "spo2": 85.0, "respiration_rate": 5.0, "skin_temp": 36.8
        })
        
    # Recovery 44 points
    for _ in range(44):
        apnea_window.append({
            "heart_rate": 130.0, "spo2": 96.0, "respiration_rate": 40.0, "skin_temp": 36.8
        })
        
    feats = feature_extraction.extract_apnea_features(apnea_window, apnea_cols)
    
    assert feats["has_bradycardia"] == 1
    assert feats["has_pause_10s"] == 1
    assert feats["desaturation_flag"] == 1
    assert feats["spo2_below_88_flag"] == 1
    assert feats["max_pause_sec"] == 30.0


def test_feature_extraction_sepsis_like():
    """Verify that a sepsis-like window with fever, tachycardia and tachypnea shows correct scaling metrics."""
    sepsis_window = []
    for _ in range(90):
        sepsis_window.append({
            "heart_rate": 175.0,
            "spo2": 93.0,
            "respiration_rate": 62.0,
            "skin_temp": 38.8  # Fever (> 38.5°C)
        })
        
    feats = feature_extraction.extract_sepsis_features(sepsis_window, sepsis_cols)
    
    assert feats["temperature_c"] == pytest.approx(38.8)
    assert feats["mean_hr"] == 175.0
    assert feats["mean_rr"] == 62.0
    assert feats["brady_burden_6h"] == 0.0


def test_missing_sensor_data():
    """Verify that missing sensor parameters gracefully output NaNs instead of crashing, enabling imputation."""
    missing_window = []
    for _ in range(10):
        missing_window.append({
            "heart_rate": 140.0,
            "spo2": None,  # Completely missing oxygen saturation sensor
            "respiration_rate": 45.0,
            "skin_temp": 36.8
        })
        
    feats = feature_extraction.extract_apnea_features(missing_window, apnea_cols)
    
    assert np.isnan(feats["mean_spo2"])
    assert np.isnan(feats["min_spo2"])
    assert feats["mean_hr"] == 140.0
