import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import numpy as np
import logging

logger = logging.getLogger(__name__)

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


def extract_apnea_features(window_points: list[dict], required_features: list[str]) -> dict:
    """
    Computes features for the Apnea Risk Classification model.
    """
    base_features = extract_base_physiological_features(window_points)
    # Filter and format specifically for Apnea model requirements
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
