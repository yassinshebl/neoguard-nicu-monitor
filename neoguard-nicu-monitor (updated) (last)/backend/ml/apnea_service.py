import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import numpy as np
import logging
from datetime import datetime, timezone
from backend.db import influx_client
from backend.ml import model_loader, feature_extraction

logger = logging.getLogger(__name__)

def predict_apnea(patient_id: str, window_minutes: float = 7.5) -> dict:
    """
    Run Apnea prediction for a patient over a sliding window.
    """
    bundle = model_loader.load_apnea_model()
    if not bundle:
        return {
            "success": False,
            "error": "Apnea ML model not loaded."
        }
        
    feature_cols = bundle["feature_cols"]
    model = bundle["model"]
    imputer = bundle.get("imputer")
    scaler = bundle.get("scaler")
    threshold = bundle.get("threshold", 0.5)
    
    # Query window data
    points = influx_client.query_sensor_window(patient_id, int(window_minutes))
    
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
            "feature_quality": features.get("feature_quality", {})
        }
    except Exception as e:
        logger.error(f"Inference error in Apnea model: {e}")
        return {
            "success": False,
            "error": f"Model inference error: {str(e)}"
        }
