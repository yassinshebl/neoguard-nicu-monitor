import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import numpy as np
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def assess_window_data_status(window_points: list[dict], freshness_window_sec: float) -> str:
    """
    Classify a query_sensor_window() result as "missing" / "stale" / "present"
    based on point count and the most recent point's timestamp age.

    Used by apnea_service/sepsis_service to refuse to run a prediction on
    no data or stale data instead of silently imputing fake "normal" values.
    """
    if not window_points:
        return "missing"

    latest_ts = None
    for p in window_points:
        ts = p.get("timestamp")
        if not ts:
            continue
        try:
            t = datetime.fromisoformat(ts)
        except (ValueError, TypeError):
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        if latest_ts is None or t > latest_ts:
            latest_ts = t

    if latest_ts is None:
        return "missing"

    age_sec = (datetime.now(timezone.utc) - latest_ts).total_seconds()
    return "stale" if age_sec > freshness_window_sec else "present"

def validate_features(features: dict, required_features: list[str]) -> dict:
    """
    Ensure the features dictionary contains all required columns for the model.
    Fills missing features with np.nan so the model's built-in Imputer can handle them,
    and logs warnings for missing clinical data.
    """
    validated = {}
    missing_cols = []
    
    for col in required_features:
        if col in features and features[col] is not None:
            # Clip infinite values if any
            val = features[col]
            if isinstance(val, (int, float)):
                if np.isinf(val) or np.isnan(val):
                    validated[col] = np.nan
                else:
                    validated[col] = float(val)
            else:
                validated[col] = val
        else:
            validated[col] = np.nan
            missing_cols.append(col)
            
    if missing_cols:
        logger.warning(f"Missing clinical features filled with NaN for model imputer: {missing_cols}")
        
    return validated


def extract_base_physiological_features(window_points: list[dict]) -> dict:
    """
    Extract shared physiological features from a sliding window of points.
    Expected each point dict:
    {
      "heart_rate": float,
      "spo2": float,
      "respiration_rate": float,
      "skin_temp": float,
      ...
    }
    """
    features = {}
    
    # 1. Filter out None values
    hrs = [p["heart_rate"] for p in window_points if p.get("heart_rate") is not None and p["heart_rate"] > 0]
    spo2s = [p["spo2"] for p in window_points if p.get("spo2") is not None and p["spo2"] > 0]
    rrs = [p["respiration_rate"] for p in window_points if p.get("respiration_rate") is not None and p["respiration_rate"] > 0]
    temps = [p["skin_temp"] for p in window_points if p.get("skin_temp") is not None and p["skin_temp"] > 0]
    
    # Estimate total duration of points in seconds
    # If we write every 5 seconds, number of points represents total duration
    sample_interval_sec = 5.0
    total_duration_sec = len(window_points) * sample_interval_sec
    window_minutes = total_duration_sec / 60.0 if total_duration_sec > 0 else 7.5
    
    # Quality annotations
    feature_quality = {
        "rri_features": "computed_from_heart_rate" if hrs else "unavailable",
        "breath_features": "computed_from_respiration_rate" if rrs else "unavailable"
    }
    
    # --- HEART RATE FEATURES ---
    if hrs:
        features["mean_hr"] = float(np.mean(hrs))
        features["std_hr"] = float(np.std(hrs)) if len(hrs) > 1 else 0.0
        features["min_hr"] = float(np.min(hrs))
        features["max_hr"] = float(np.max(hrs))
        
        # Approximate RRI from HR (RRI in ms = 60000 / HR)
        rris = [60000.0 / hr for hr in hrs]
        features["mean_rri"] = float(np.mean(rris))
        features["std_rri"] = float(np.std(rris)) if len(rris) > 1 else 0.0
        
        # Calculate RMSSD, NN50, pNN50
        if len(rris) > 1:
            diffs = np.diff(rris)
            features["rmssd"] = float(np.sqrt(np.mean(diffs ** 2)))
            features["nn50"] = int(np.sum(np.abs(diffs) > 50.0))
            features["pnn50"] = float(features["nn50"] / len(diffs))
        else:
            features["rmssd"] = 0.0
            features["nn50"] = 0
            features["pnn50"] = 0.0
            
        features["num_rpeaks"] = int(features["mean_hr"] * window_minutes)
        
        # Bradycardia features (Thresholds: 100, 80, 60 bpm)
        features["brady_count_100"] = int(np.sum(np.array(hrs) < 100.0))
        features["brady_count_80"] = int(np.sum(np.array(hrs) < 80.0))
        features["brady_count_60"] = int(np.sum(np.array(hrs) < 60.0))
        features["brady_duration_total_sec"] = float(features["brady_count_100"] * sample_interval_sec)
        
        brady_hrs = [hr for hr in hrs if hr < 100.0]
        features["brady_min_hr"] = float(np.min(brady_hrs)) if brady_hrs else features["min_hr"]
        features["has_bradycardia"] = int(features["brady_count_100"] > 0)
    else:
        features["mean_hr"] = np.nan
        features["std_hr"] = np.nan
        features["min_hr"] = np.nan
        features["max_hr"] = np.nan
        features["mean_rri"] = np.nan
        features["std_rri"] = np.nan
        features["rmssd"] = np.nan
        features["nn50"] = 0
        features["pnn50"] = np.nan
        features["num_rpeaks"] = 0
        features["brady_count_100"] = 0
        features["brady_count_80"] = 0
        features["brady_count_60"] = 0
        features["brady_duration_total_sec"] = 0.0
        features["brady_min_hr"] = np.nan
        features["has_bradycardia"] = 0
        
    # --- RESPIRATION / BREATH FEATURES ---
    if rrs:
        features["mean_rr"] = float(np.mean(rrs))
        features["std_rr"] = float(np.std(rrs)) if len(rrs) > 1 else 0.0
        features["min_rr"] = float(np.min(rrs))
        features["max_rr"] = float(np.max(rrs))
        
        # Approximate IBI (Inter-Breath Interval in sec = 60.0 / RR)
        ibis = [60.0 / rr for rr in rrs]
        features["mean_ibi"] = float(np.mean(ibis))
        features["std_ibi"] = float(np.std(ibis)) if len(ibis) > 1 else 0.0
        features["num_breaths"] = int(features["mean_rr"] * window_minutes)
        
        # Breathing pauses (Consecutive points where respiration rate is critically low < 15)
        # 1 point represents 5 seconds duration
        consecutive_low = 0
        pauses = []
        for rr in rrs:
            if rr < 15.0:
                consecutive_low += 1
            else:
                if consecutive_low > 0:
                    pauses.append(consecutive_low * sample_interval_sec)
                    consecutive_low = 0
        if consecutive_low > 0:
            pauses.append(consecutive_low * sample_interval_sec)
            
        features["max_pause_sec"] = float(np.max(pauses)) if pauses else 0.0
        features["pause_count_10s"] = int(np.sum(np.array(pauses) >= 10.0))
        features["pause_count_20s"] = int(np.sum(np.array(pauses) >= 20.0))
        features["pause_count_30s"] = int(np.sum(np.array(pauses) >= 30.0))
        features["total_pause_duration_sec"] = float(np.sum(pauses))
        features["has_pause_10s"] = int(features["pause_count_10s"] > 0)
        features["has_pause_20s"] = int(features["pause_count_20s"] > 0)
        features["has_pause_30s"] = int(features["pause_count_30s"] > 0)
    else:
        features["mean_rr"] = np.nan
        features["std_rr"] = np.nan
        features["min_rr"] = np.nan
        features["max_rr"] = np.nan
        features["mean_ibi"] = np.nan
        features["std_ibi"] = np.nan
        features["num_breaths"] = 0
        features["max_pause_sec"] = 0.0
        features["pause_count_10s"] = 0
        features["pause_count_20s"] = 0
        features["pause_count_30s"] = 0
        features["total_pause_duration_sec"] = 0.0
        features["has_pause_10s"] = 0
        features["has_pause_20s"] = 0
        features["has_pause_30s"] = 0

    # --- OXYGEN SATURATION FEATURES ---
    if spo2s:
        features["mean_spo2"] = float(np.mean(spo2s))
        features["min_spo2"] = float(np.min(spo2s))
        features["spo2_std"] = float(np.std(spo2s)) if len(spo2s) > 1 else 0.0
        
        # SpO2 drop (97% standard baseline - min_spo2)
        features["spo2_drop"] = float(max(0.0, 97.0 - features["min_spo2"]))
        
        features["desaturation_flag"] = int(features["min_spo2"] < 90.0)
        features["spo2_below_88_flag"] = int(features["min_spo2"] < 88.0)
        features["spo2_below_85_flag"] = int(features["min_spo2"] < 85.0)
        features["spo2_below_80_flag"] = int(features["min_spo2"] < 80.0)
    else:
        features["mean_spo2"] = np.nan
        features["min_spo2"] = np.nan
        features["spo2_std"] = np.nan
        features["spo2_drop"] = np.nan
        features["desaturation_flag"] = 0
        features["spo2_below_88_flag"] = 0
        features["spo2_below_85_flag"] = 0
        features["spo2_below_80_flag"] = 0
        
    # --- TEMPERATURE FEATURES ---
    if temps:
        features["temperature_c"] = float(np.mean(temps))
    else:
        features["temperature_c"] = 36.8 # Default stable temperature
        
    features["feature_quality"] = feature_quality
    return features


def extract_camera_respiratory_features(camera_points: list[dict]) -> dict:
    """
    Aggregate camera_respiration InfluxDB records into respiratory features
    for the apnea prediction model.

    Each point in camera_points should contain the fields written by
    CameraInfluxWriter / write_camera_respiration():
        mean_rr, std_rr, min_rr, max_rr,
        mean_ibi, std_ibi, num_breaths,
        time_since_last_breath_sec, max_pause_sec,
        pause_count_10s/20s/30s, total_pause_duration_sec,
        has_pause_10s/20s/30s, breathing_detected

    Returns a flat feature dict suitable for inclusion in the prediction window.
    """
    if not camera_points:
        return {
            "mean_rr": np.nan, "std_rr": np.nan,
            "min_rr": np.nan, "max_rr": np.nan,
            "mean_ibi": np.nan, "std_ibi": np.nan,
            "num_breaths": 0,
            "max_pause_sec": 0.0,
            "time_since_last_breath_sec": 0.0,
            "pause_count_10s": 0, "pause_count_20s": 0, "pause_count_30s": 0,
            "total_pause_duration_sec": 0.0,
            "has_pause_10s": 0, "has_pause_20s": 0, "has_pause_30s": 0,
        }

    def _vals(field):
        return [
            float(p[field]) for p in camera_points
            if p.get(field) is not None and not np.isnan(float(p[field]))
        ]

    mean_rr_vals = _vals("mean_rr")
    ibi_vals = _vals("mean_ibi")
    pause_vals = _vals("max_pause_sec")
    time_since_vals = _vals("time_since_last_breath_sec")
    num_breaths_vals = _vals("num_breaths")
    std_rr_vals = _vals("std_rr")
    std_ibi_vals = _vals("std_ibi")

    return {
        "mean_rr": float(np.mean(mean_rr_vals)) if mean_rr_vals else np.nan,
        "std_rr": float(np.mean(std_rr_vals)) if std_rr_vals else np.nan,
        "min_rr": float(np.min(_vals("min_rr"))) if _vals("min_rr") else np.nan,
        "max_rr": float(np.max(_vals("max_rr"))) if _vals("max_rr") else np.nan,
        "mean_ibi": float(np.mean(ibi_vals)) if ibi_vals else np.nan,
        "std_ibi": float(np.mean(std_ibi_vals)) if std_ibi_vals else np.nan,
        "num_breaths": int(np.sum(num_breaths_vals)) if num_breaths_vals else 0,
        "max_pause_sec": float(np.max(pause_vals)) if pause_vals else 0.0,
        "time_since_last_breath_sec": float(np.max(time_since_vals)) if time_since_vals else 0.0,
        "pause_count_10s": int(np.sum(_vals("pause_count_10s"))) if _vals("pause_count_10s") else 0,
        "pause_count_20s": int(np.sum(_vals("pause_count_20s"))) if _vals("pause_count_20s") else 0,
        "pause_count_30s": int(np.sum(_vals("pause_count_30s"))) if _vals("pause_count_30s") else 0,
        "total_pause_duration_sec": float(np.max(_vals("total_pause_duration_sec"))) if _vals("total_pause_duration_sec") else 0.0,
        "has_pause_10s": int(any(v > 0 for v in _vals("has_pause_10s"))),
        "has_pause_20s": int(any(v > 0 for v in _vals("has_pause_20s"))),
        "has_pause_30s": int(any(v > 0 for v in _vals("has_pause_30s"))),
    }


def extract_camera_respiratory_features_for_detection(camera_points: list[dict]) -> dict:
    """
    Aggregate camera_respiration records for real-time apnea detection.

    Differs from extract_camera_respiratory_features() in that the effective
    pause is max(time_since_last_breath_sec, max_pause_sec), so a growing
    real-time gap is always captured even if no completed pause exists yet.
    """
    features = extract_camera_respiratory_features(camera_points)

    effective_pause = max(
        features.get("time_since_last_breath_sec", 0.0) or 0.0,
        features.get("max_pause_sec", 0.0) or 0.0,
    )
    features["effective_pause_sec"] = effective_pause
    return features


def extract_apnea_features(window_points: list[dict], required_features=None) -> dict:
    """
    Computes features for the Apnea Risk Classification model.

    When required_features is None (detection path), returns all base features
    without validate_features filtering. When a list is provided (ML model path),
    validates and fills missing features with NaN for the model imputer.
    """
    base_features = extract_base_physiological_features(window_points)
    if required_features is None:
        return base_features
    return validate_features(base_features, required_features)


def extract_sepsis_features(window_points: list[dict], required_features: list[str]) -> dict:
    """
    Computes features for the Sepsis Physiological Deterioration model.
    """
    base_features = extract_base_physiological_features(window_points)
    
    # Add Sepsis-specific 6-hour historical burden estimates
    # (In production, these are calculated over a longer 6-hour window.
    # If the window is shorter, we scale and mark the quality warning.)
    
    sample_interval_sec = 5.0
    total_duration_sec = len(window_points) * sample_interval_sec
    window_hours = total_duration_sec / 3600.0 if total_duration_sec > 0 else 6.0
    
    # Calculate raw counts
    brady_count = base_features.get("brady_count_100", 0)
    pause_duration = base_features.get("total_pause_duration_sec", 0.0)
    desat_count = int(np.sum([1 for p in window_points if p.get("spo2") is not None and p["spo2"] < 90.0]))
    spo2_instability = int(np.sum([1 for p in window_points if p.get("spo2") is not None and p["spo2"] < 92.0]))
    
    # Scale counts up to 6 hours if the current input window is shorter (e.g. for testing)
    scaling_factor = 6.0 / max(0.01, window_hours) if window_hours < 6.0 else 1.0
    
    base_features["hrv_baseline"] = 8.0 # Standard RMSSD baseline
    base_features["apnea_event_count_6h"] = float(base_features.get("pause_count_10s", 0) * scaling_factor)
    base_features["brady_burden_6h"] = float(brady_count * scaling_factor)
    base_features["pause_burden_6h"] = float(pause_duration * scaling_factor)
    base_features["desat_burden_6h"] = float(desat_count * scaling_factor)
    base_features["spo2_instability_count_6h"] = float(spo2_instability * scaling_factor)
    
    if window_hours < 5.8:
        base_features["window_quality"] = "insufficient_history_using_available_data"
    else:
        base_features["window_quality"] = "optimal"
        
    return validate_features(base_features, required_features)
