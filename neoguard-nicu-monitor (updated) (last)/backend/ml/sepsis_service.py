import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import numpy as np
import logging
from datetime import datetime, timezone
from backend.db import influx_client
from backend.ml import model_loader, feature_extraction
from backend.neoguard_config import cfg

logger = logging.getLogger(__name__)

# Standard physiological baselines used as an imputer fallback if the pickled bundle lacks one
CLINICAL_DEFAULTS = {
    'mean_hr': 140.0, 'std_hr': 6.0, 'min_hr': 120.0, 'max_hr': 160.0,
    'mean_rri': 428.5, 'std_rri': 15.0, 'rmssd': 8.0, 'nn50': 2.0, 'pnn50': 0.1,
    'num_rpeaks': 1000.0, 'brady_count_100': 0.0, 'brady_count_80': 0.0, 'brady_count_60': 0.0,
    'brady_duration_total_sec': 0.0, 'brady_min_hr': 120.0, 'has_bradycardia': 0.0,
    'mean_rr': 45.0, 'std_rr': 8.0, 'min_rr': 30.0, 'max_rr': 60.0,
    'mean_ibi': 1.3, 'std_ibi': 0.3, 'num_breaths': 300.0,
    'max_pause_sec': 0.0, 'pause_count_10s': 0.0, 'pause_count_20s': 0.0, 'pause_count_30s': 0.0,
    'total_pause_duration_sec': 0.0, 'has_pause_10s': 0.0, 'has_pause_20s': 0.0, 'has_pause_30s': 0.0,
    'mean_spo2': 97.0, 'min_spo2': 95.0, 'spo2_std': 0.5, 'spo2_drop': 0.0, 'desaturation_flag': 0.0,
    'spo2_below_88_flag': 0.0, 'spo2_below_85_flag': 0.0, 'spo2_below_80_flag': 0.0,
    'temperature_c': 36.8, 'apnea_event_count_6h': 0.0, 'brady_burden_6h': 0.0,
    'pause_burden_6h': 0.0, 'desat_burden_6h': 0.0, 'spo2_instability_count_6h': 0.0, 'hrv_baseline': 8.0
}


def get_main_contributors(readings: dict) -> list[str]:
    """Identify which physiological thresholds are violated to provide clinical context."""
    contributors = []
    
    # 1. Temperature
    temp = readings.get('temperature_c', 37.0)
    if temp < 36.0:
        contributors.append(f"Hypothermia detected ({temp:.1f}°C)")
    elif temp > 38.5:
        contributors.append(f"Fever/Hyperthermia detected ({temp:.1f}°C)")
        
    # 2. HR Abnormalities
    mean_hr = readings.get('mean_hr')
    max_hr = readings.get('max_hr')
    min_hr = readings.get('min_hr')
    has_brady = readings.get('has_bradycardia', 0) == 1
    
    if mean_hr is not None and max_hr is not None:
        if mean_hr > 180 or max_hr > 180:
            contributors.append(f"Tachycardia (Elevated HR, mean={mean_hr:.0f}, max={max_hr:.0f} bpm)")
    if min_hr is not None:
        if min_hr < 100 or has_brady:
            contributors.append(f"Bradycardia (Reduced HR, min={min_hr:.0f} bpm)")
        
    # 3. RR Abnormalities
    mean_rr = readings.get('mean_rr')
    max_rr = readings.get('max_rr')
    if mean_rr is not None and max_rr is not None:
        if mean_rr > 60 or max_rr > 60:
            contributors.append(f"Tachypnea (Rapid breathing, mean={mean_rr:.0f}, max={max_rr:.0f} br/min)")
        
    # 4. SpO2 Instability
    min_spo2 = readings.get('min_spo2')
    mean_spo2 = readings.get('mean_spo2')
    if min_spo2 is not None:
        if min_spo2 < 80:
            contributors.append(f"Severe SpO2 Instability (Critical desaturation down to {min_spo2:.0f}%)")
        elif min_spo2 < 90 or (mean_spo2 is not None and mean_spo2 < 90):
            contributors.append(f"Moderate SpO2 Instability (Oxygen desaturation, min={min_spo2:.0f}%)")
        
    # 5. HRV Deterioration
    rmssd = readings.get('rmssd')
    baseline = readings.get('hrv_baseline', 8.0)
    if rmssd is not None and baseline > 0:
        drop = ((baseline - rmssd) / baseline) * 100.0
        if drop >= 40.0:
            contributors.append(f"Severe Heart Rate Variability Drop (-{drop:.1f}% from baseline)")
        elif drop >= 30.0:
            contributors.append(f"Heart Rate Variability Drop (-{drop:.1f}% from baseline)")
            
    # 6. Clinical Burden
    apnea_event_count_6h = readings.get('apnea_event_count_6h', 0)
    brady_burden_6h = readings.get('brady_burden_6h', 0)
    if apnea_event_count_6h >= 2 or brady_burden_6h > 20:
        contributors.append(f"Elevated Clinical Burden (Apneas: {int(apnea_event_count_6h)} events, Bradys: {int(brady_burden_6h)} counts in last 6h)")
        
    if not contributors:
        contributors.append("No abnormal physiological thresholds violated.")
        
    return contributors


def predict_sepsis(
    patient_id: str,
    window_minutes: float = 360,
    source_filter: str = None,
    timeline_id: str = None,
) -> dict:
    """
    Run Sepsis physiological deterioration score prediction over a sliding window.

    Sepsis uses a much longer trend window than apnea, so it CAN run on
    sparse data (missing individual fields are imputed from CLINICAL_DEFAULTS
    below) — but it must refuse entirely (success=False) if there is NO data
    at all, or only stale data, instead of producing a fully-fabricated
    "Low Risk" result from 100% imputed defaults.

    Optional demo filters (source_filter, timeline_id) are forwarded to the
    Influx window query so a committee-demo prediction reads ONLY the seeded
    timeline. They do not change the model, thresholds, or window length. When
    both are None the live window query runs exactly as before. Sepsis remains
    advisory only — it never drives any actuator.
    """
    demo_mode = source_filter is not None or timeline_id is not None
    meta = {
        "data_source": source_filter if demo_mode else "live",
        "timeline_id": timeline_id,
        "demo_mode": demo_mode,
    }

    bundle = model_loader.load_sepsis_model()
    if not bundle:
        return {
            "success": False,
            "error": "Sepsis ML model not loaded.",
            **meta,
        }

    feature_cols = bundle["feature_cols"]
    model = bundle["model"]
    imputer = bundle.get("imputer")
    scaler = bundle.get("scaler")

    # Query window data. Pass demo filters only when set so the live call
    # signature stays identical to before (preserves existing callers/mocks).
    query_kwargs = {}
    if source_filter is not None:
        query_kwargs["source_filter"] = source_filter
    if timeline_id is not None:
        query_kwargs["timeline_id"] = timeline_id
    points = influx_client.query_sensor_window(patient_id, int(window_minutes), **query_kwargs)
    window_points = len(points)
    data_status = feature_extraction.assess_window_data_status(
        points, cfg.VITALS_FRESHNESS_WINDOW_SEC
    )

    if data_status == "missing":
        return {
            "success": False,
            "error": "No fresh sensor data available for prediction.",
            "data_status": "missing",
            "window_points": 0,
            **meta,
        }
    if data_status == "stale":
        return {
            "success": False,
            "error": "Sensor data is stale; prediction skipped.",
            "data_status": "stale",
            "window_points": window_points,
            **meta,
        }

    # Preprocess & Extract features
    features = feature_extraction.extract_sepsis_features(points, feature_cols)
    
    # Impute missing values locally if the bundle imputer is missing
    imputed_features = {}
    for col in feature_cols:
        val = features.get(col)
        if val is None or np.isnan(val):
            imputed_features[col] = CLINICAL_DEFAULTS.get(col, 0.0)
        else:
            imputed_features[col] = val
            
    # Build feature vector in correct order
    X = np.array([[imputed_features.get(col, np.nan) for col in feature_cols]])
    
    # Run imputer if bundle provides one (as backup)
    if imputer is not None:
        try:
            X = imputer.transform(X)
        except Exception as ie:
            logger.warning(f"Failed to use bundle imputer, using fallback: {ie}")
        
    algo = bundle.get("algorithm", "")
    if "Ridge" in algo and scaler is not None:
        X = scaler.transform(X)
        
    try:
        # Predict continuous score
        pred_score = float(model.predict(X)[0])
        pred_score = float(np.clip(pred_score, 0.0, 1.0))
        
        # Translate to risk levels and clinical recommendations
        pct = pred_score * 100.0
        if pct <= 30.0:
            risk_level = "Low"
            rec = "Routine nursing care. Keep monitoring patient vitals."
        elif pct <= 60.0:
            risk_level = "Moderate"
            rec = "Increase frequency of clinical observations. Notify bedside nurse."
        elif pct <= 80.0:
            risk_level = "High"
            rec = "Urgent clinical review requested. Assess for early signs of sepsis or pneumonia."
        else:
            risk_level = "Critical"
            rec = "CRITICAL ALERT: High risk of shock or severe organ dysfunction. Immediate medical intervention required."
            
        contributors = get_main_contributors(features)
        
        return {
            "success": True,
            "patient_id": patient_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "physiological_deterioration_score": pred_score,
            "physiological_deterioration_percentage": pct,
            "risk_level": risk_level,
            "clinical_recommendation": rec,
            "main_contributors": contributors,
            "feature_quality": features.get("feature_quality", {}),
            "window_quality": features.get("window_quality", "optimal"),
            "data_status": data_status,
            "window_points": window_points,
            **meta,
        }
    except Exception as e:
        logger.error(f"Inference error in Sepsis model: {e}")
        return {
            "success": False,
            "error": f"Model inference error: {str(e)}",
            **meta,
        }
