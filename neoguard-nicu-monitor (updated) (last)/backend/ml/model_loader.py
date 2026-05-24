import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import os
import logging
import joblib
from backend import config

logger = logging.getLogger(__name__)

# Singletons to hold the loaded models in-memory
_apnea_bundle = None
_sepsis_bundle = None

def load_apnea_model():
    """Load and return the apnea model bundle from config path."""
    global _apnea_bundle
    if _apnea_bundle is not None:
        return _apnea_bundle
        
    path = Path(config.APNEA_MODEL_PATH)
    if not path.exists():
        logger.error(f"Apnea model file not found at: {path}")
        return None
        
    try:
        _apnea_bundle = joblib.load(path)
        logger.info(f"Apnea model successfully loaded from: {path}")
        return _apnea_bundle
    except Exception as e:
        logger.error(f"Failed to load apnea model from {path}. Error: {e}")
        return None


def load_sepsis_model():
    """Load and return the sepsis model bundle from config path."""
    global _sepsis_bundle
    if _sepsis_bundle is not None:
        return _sepsis_bundle
        
    path = Path(config.SEPSIS_MODEL_PATH)
    if not path.exists():
        logger.error(f"Sepsis model file not found at: {path}")
        return None
        
    try:
        _sepsis_bundle = joblib.load(path)
        logger.info(f"Sepsis model successfully loaded from: {path}")
        return _sepsis_bundle
    except Exception as e:
        logger.error(f"Failed to load sepsis model from {path}. Error: {e}")
        return None


def get_models_info() -> dict:
    """Extract metadata for both loaded models without exposing the model binaries directly."""
    apnea = load_apnea_model()
    sepsis = load_sepsis_model()
    
    return {
        "apnea": {
            "loaded": apnea is not None,
            "algorithm": apnea.get("algorithm") if apnea else None,
            "variant": apnea.get("variant") if apnea else None,
            "features_count": len(apnea.get("feature_cols", [])) if apnea else 0,
            "required_features": apnea.get("feature_cols", []) if apnea else [],
            "threshold": apnea.get("threshold", 0.5) if apnea else None
        },
        "sepsis": {
            "loaded": sepsis is not None,
            "algorithm": sepsis.get("algorithm") if sepsis else None,
            "variant": sepsis.get("variant") if sepsis else None,
            "features_count": len(sepsis.get("feature_cols", [])) if sepsis else 0,
            "required_features": sepsis.get("feature_cols", []) if sepsis else []
        }
    }
