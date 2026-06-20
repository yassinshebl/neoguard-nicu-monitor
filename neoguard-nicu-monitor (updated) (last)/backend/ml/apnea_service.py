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

# Heuristic minimum number of points required in the apnea window before
# trusting a prediction. Not a clinical constant — just a guard against
# running the model on a single stale/sparse blip of data.
MIN_APNEA_WINDOW_POINTS = 3


def predict_apnea(
    patient_id: str,
    window_minutes: float = 7.5,
    source_filter: str = None,
    timeline_id: str = None,
) -> dict:
    """
    Run Apnea prediction for a patient over a sliding window.

    Refuses to run (success=False) if the window has no data, the latest
    data is stale (> cfg.VITALS_FRESHNESS_WINDOW_SEC old), or there aren't
    enough points to trust a result — instead of silently predicting from
    NaN-imputed/fabricated features.

    Optional demo filters (source_filter, timeline_id) are forwarded to the
    Influx window query so a committee-demo prediction reads ONLY the seeded
    timeline. They do not change the model, thresholds, or window length. When
    both are None the live window query runs exactly as before.
    """
    demo_mode = source_filter is not None or timeline_id is not None
    meta = {
        "data_source": source_filter if demo_mode else "live",
        "timeline_id": timeline_id,
        "demo_mode": demo_mode,
    }

    bundle = model_loader.load_apnea_model()
    if not bundle:
        return {
            "success": False,
            "error": "Apnea ML model not loaded.",
            **meta,
        }

    feature_cols = bundle["feature_cols"]
    model = bundle["model"]
    imputer = bundle.get("imputer")
    scaler = bundle.get("scaler")
    threshold = bundle.get("threshold", 0.5)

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
    if window_points < MIN_APNEA_WINDOW_POINTS:
        return {
            "success": False,
            "error": (
                f"Insufficient data in apnea window: {window_points} point(s), "
                f"need at least {MIN_APNEA_WINDOW_POINTS}."
            ),
            "data_status": data_status,
            "window_points": window_points,
            **meta,
        }

    # Preprocess & Extract features
    features = feature_extraction.extract_apnea_features(points, feature_cols)
    
    # Build feature vector
    X = np.array([[features.get(col, np.nan) for col in feature_cols]])
    
    # Run preprocessing
    if imputer is not None:
        X = imputer.transform(X)
        
    algo = bundle.get("algorithm", "")
    if "Logistic" in algo and scaler is not None:
        X = scaler.transform(X)
        
    try:
        # Predict probability
        prob = float(model.predict_proba(X)[0, 1])
        prediction = "pre_apnea" if prob >= threshold else "inter_apnea"
        
        # Determine risk status and clinical action guidelines
        if prob < 0.4:
            status = "Low Risk"
            action = "Continue monitoring. No immediate action needed."
        elif prob < 0.7:
            status = "Medium Risk"
            action = "Increase monitoring frequency. Prepare for possible intervention."
        else:
            status = "High Risk"
            action = "ALERT: High apnea risk detected. Immediate clinical attention recommended."
            
        return {
            "success": True,
            "patient_id": patient_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "prediction": prediction,
            "probability": prob,
            "status": status,
            "action": action,
            "threshold_used": threshold,
            "feature_quality": features.get("feature_quality", {}),
            "data_status": data_status,
            "window_points": window_points,
            **meta,
        }
    except Exception as e:
        logger.error(f"Inference error in Apnea model: {e}")
        return {
            "success": False,
            "error": f"Model inference error: {str(e)}",
            **meta,
        }
