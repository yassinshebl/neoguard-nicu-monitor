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
        #
        # IMPORTANT CLINICAL NOTE:
        # RR < 15 breaths/min is NOT a clinical apnea threshold.
        # It is only an engineering proxy for severely reduced breathing activity
        # from sampled respiratory rate values. In this real-time approximation,
        # consecutive low-RR samples are used to estimate pause durations.
        #
        # Clinical apnea thresholds remain based on estimated pause duration:
        #   - Pause >= 10 sec: Warning pause
        #   - Pause >= 20 sec: Confirmed apnea (Apnea of Prematurity)
        #   - Pause >= 30 sec: Critical respiratory event
        #
        # Ideal future version:
        #   Raw radar waveform -> breath peak detection -> true inter-breath
        #   intervals -> true max_pause_sec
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


def extract_apnea_detection_features(window_points: list[dict], required_features: list[str] = None) -> dict:
    """
    Computes features for real-time rule-based apnea detection.
    
    ARCHITECTURE NOTE (2026-06-02):
        Apnea detection was changed from ML-based to RULE-BASED.
        This function now returns ALL base physiological features directly
        (no filtering to ML model columns needed). The rule-based detector
        in apnea_service.apply_apnea_detection_rules() uses whichever
        features are available and handles missing values gracefully.
    
    The rule-based detector classifies the infant's current state:
        no_apnea                 - Stable
        warning_pause            - Pause >= 10s, monitoring recommended
        cardiorespiratory_warning - HR/SpO2 abnormal without apnea pause
        apnea_event              - Active apnea (pause-based or ABH)
        critical_event           - Life-threatening event
    
    Key features used by the rule-based detector:
        max_pause_sec, min_hr, brady_min_hr, min_spo2, mean_rr,
        min_rr, max_rr, mean_hr, has_bradycardia, brady_count_100,
        brady_count_80, brady_count_60, mean_spo2, desaturation_flag,
        spo2_below_88_flag, spo2_below_85_flag, spo2_below_80_flag
    
    If SpO2 data is missing from window_points, SpO2 features will be
    NaN — the rule-based detector skips SpO2 rules safely.
    If HR data is missing, HR features will be NaN — HR rules are skipped.
    
    Args:
        window_points: list of sensor data point dicts
        required_features: DEPRECATED. Kept for backward compatibility only.
            If provided, features are filtered through validate_features().
            If None (default), all base features are returned directly
            for rule-based detection.
    
    Returns:
        dict with all physiological features + feature_quality metadata.
    """
    base_features = extract_base_physiological_features(window_points)
    
    feature_quality = base_features.pop("feature_quality", {})
    
    # If required_features is provided (backward compat with old ML pipeline),
    # filter through validate_features. Otherwise return all features directly.
    if required_features is not None:
        validated = validate_features(base_features, required_features)
        validated["feature_quality"] = feature_quality
        return validated
    
    # Rule-based detection: return all features directly
    base_features["feature_quality"] = feature_quality
    return base_features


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


# ═══════════════════════════════════════════════════════════════
#  Camera-Derived Respiratory Feature Extraction
# ═══════════════════════════════════════════════════════════════
#
#  These functions aggregate camera respiration readings from
#  InfluxDB into the feature format used by the apnea prediction
#  and sepsis-risk models.
#
#  REPLACES the old radar-based approach that used RR < 15 bpm as
#  a proxy for breathing pauses. The camera provides true
#  breath-by-breath features (IBI, pause timestamps, etc.).
# ═══════════════════════════════════════════════════════════════

def extract_camera_respiratory_features(camera_points: list[dict]) -> dict:
    """
    Aggregate a window of camera respiration readings into respiratory features.

    Used by the apnea PREDICTION model (7.5-min window) and the sepsis-risk model
    to get respiratory features from the camera instead of the old radar source.

    The camera module already calculates per-second features (mean_rr, pause counts, etc.).
    This function aggregates those per-second readings across the full window to produce
    window-level statistics.

    Args:
        camera_points: list of dicts from influx_client.query_camera_respiration_window().
            Each dict contains the per-second camera respiration fields.

    Returns:
        dict with aggregated respiratory features:
            mean_rr, std_rr, min_rr, max_rr,
            mean_ibi, std_ibi, num_breaths,
            max_pause_sec, pause_count_10s, pause_count_20s, pause_count_30s,
            total_pause_duration_sec,
            has_pause_10s, has_pause_20s, has_pause_30s,
            + feature_quality metadata
    """
    features = {}
    feature_quality = {
        "breath_features": "unavailable",
        "source": "camera_respiration",
    }

    if not camera_points:
        logger.warning("No camera respiration data available for feature extraction.")
        features.update({
            "mean_rr": np.nan, "std_rr": np.nan,
            "min_rr": np.nan, "max_rr": np.nan,
            "mean_ibi": np.nan, "std_ibi": np.nan,
            "num_breaths": 0,
            "max_pause_sec": 0.0,
            "pause_count_10s": 0, "pause_count_20s": 0, "pause_count_30s": 0,
            "total_pause_duration_sec": 0.0,
            "has_pause_10s": 0, "has_pause_20s": 0, "has_pause_30s": 0,
        })
        features["feature_quality"] = feature_quality
        return features

    # ── Filter to good/moderate quality readings only ──
    valid_points = [
        p for p in camera_points
        if p.get("signal_quality") in ("good", "moderate")
        and p.get("breathing_detected") is not False
    ]

    if not valid_points:
        valid_points = camera_points  # Fall back to all points

    # ── Aggregate RR values ──
    # Use per-second mean_rr values from camera readings
    rr_values = [
        p["mean_rr"] for p in valid_points
        if p.get("mean_rr") is not None and p["mean_rr"] > 0
    ]

    if rr_values:
        features["mean_rr"] = float(np.mean(rr_values))
        features["std_rr"] = float(np.std(rr_values)) if len(rr_values) > 1 else 0.0
        features["min_rr"] = float(np.min(rr_values))
        features["max_rr"] = float(np.max(rr_values))
        feature_quality["breath_features"] = "computed_from_camera"
    else:
        features["mean_rr"] = np.nan
        features["std_rr"] = np.nan
        features["min_rr"] = np.nan
        features["max_rr"] = np.nan

    # ── Aggregate IBI values ──
    ibi_values = [
        p["mean_ibi"] for p in valid_points
        if p.get("mean_ibi") is not None and p["mean_ibi"] > 0
    ]

    if ibi_values:
        features["mean_ibi"] = float(np.mean(ibi_values))
        features["std_ibi"] = float(np.std(ibi_values)) if len(ibi_values) > 1 else 0.0
    else:
        features["mean_ibi"] = np.nan
        features["std_ibi"] = np.nan

    # ── Breath count (use the maximum num_breaths seen, as it's a rolling count) ──
    breath_counts = [
        p["num_breaths"] for p in valid_points
        if p.get("num_breaths") is not None
    ]
    features["num_breaths"] = max(breath_counts) if breath_counts else 0

    # ── Pause features (use the worst-case values across the window) ──
    max_pauses = [
        p["max_pause_sec"] for p in camera_points
        if p.get("max_pause_sec") is not None
    ]
    features["max_pause_sec"] = float(max(max_pauses)) if max_pauses else 0.0

    # For pause counts, use the maximum observed (they are cumulative within
    # the camera module's rolling window)
    for field in ["pause_count_10s", "pause_count_20s", "pause_count_30s"]:
        vals = [p[field] for p in camera_points if p.get(field) is not None]
        features[field] = max(vals) if vals else 0

    total_pauses = [
        p["total_pause_duration_sec"] for p in camera_points
        if p.get("total_pause_duration_sec") is not None
    ]
    features["total_pause_duration_sec"] = float(max(total_pauses)) if total_pauses else 0.0

    features["has_pause_10s"] = int(features["pause_count_10s"] > 0)
    features["has_pause_20s"] = int(features["pause_count_20s"] > 0)
    features["has_pause_30s"] = int(features["pause_count_30s"] > 0)

    features["feature_quality"] = feature_quality
    return features


def extract_camera_respiratory_features_for_detection(camera_points: list[dict]) -> dict:
    """
    Extract respiratory features from camera data for rule-based DETECTION.

    Similar to extract_camera_respiratory_features() but also includes
    the live pause field (time_since_last_breath_sec) from the most recent
    camera reading, which is critical for real-time detection.

    Args:
        camera_points: list of dicts from influx_client.query_camera_respiration_window().

    Returns:
        dict with respiratory features suitable for apply_apnea_detection_rules().
    """
    features = extract_camera_respiratory_features(camera_points)

    # Add the most recent time_since_last_breath_sec for live pause detection
    if camera_points:
        latest = camera_points[-1]  # Points are sorted by time ascending
        latest_pause = latest.get("time_since_last_breath_sec", 0.0)
        if latest_pause is not None:
            # Use the larger of current_pause and max_pause for detection
            current_max_pause = features.get("max_pause_sec", 0.0)
            features["max_pause_sec"] = max(float(latest_pause), current_max_pause)
        features["time_since_last_breath_sec"] = latest_pause
    else:
        features["time_since_last_breath_sec"] = 0.0

    return features

