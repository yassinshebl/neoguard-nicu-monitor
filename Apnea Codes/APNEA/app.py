from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Dict, Any, Optional
import uvicorn

from real_time_apnea_predictor import load_model, predict_apnea_risk


app = FastAPI(
    title="Neonatal Apnea Prediction API",
    description=(
        "Real-time early warning system API for preterm infant apnea prediction "
        "using heart rate, respiration, and SpO2 features."
    ),
    version="1.1.0"
)


class SensorReadings(BaseModel):
    # Heart Rate & HRV Features
    mean_hr: Optional[float] = Field(default=None, description="Mean heart rate in bpm")
    std_hr: Optional[float] = Field(default=None, description="Standard deviation of heart rate")
    min_hr: Optional[float] = Field(default=None, description="Minimum heart rate in bpm")
    max_hr: Optional[float] = Field(default=None, description="Maximum heart rate in bpm")
    mean_rri: Optional[float] = Field(default=None, description="Mean R-R interval in ms")
    std_rri: Optional[float] = Field(default=None, description="Standard deviation of R-R intervals (SDNN)")
    rmssd: Optional[float] = Field(default=None, description="Root mean square of successive differences")
    nn50: Optional[float] = Field(default=None, description="Count of R-R intervals differing by >50ms")
    pnn50: Optional[float] = Field(default=None, description="Percentage of NN50")
    num_rpeaks: Optional[float] = Field(default=None, description="Number of R-peaks detected")

    # Bradycardia Features
    brady_count_100: Optional[float] = Field(default=None, description="Beats below 100 bpm")
    brady_count_80: Optional[float] = Field(default=None, description="Beats below 80 bpm")
    brady_count_60: Optional[float] = Field(default=None, description="Beats below 60 bpm")
    brady_duration_total_sec: Optional[float] = Field(default=None, description="Total duration in bradycardia (seconds)")
    brady_min_hr: Optional[float] = Field(default=None, description="Minimum HR during bradycardia")
    has_bradycardia: Optional[float] = Field(default=None, description="Binary flag for bradycardia (0 or 1)")

    # Respiratory Rate Features
    mean_rr: Optional[float] = Field(default=None, description="Mean respiratory rate in breaths per minute")
    std_rr: Optional[float] = Field(default=None, description="Standard deviation of respiratory rate")
    min_rr: Optional[float] = Field(default=None, description="Minimum respiratory rate")
    max_rr: Optional[float] = Field(default=None, description="Maximum respiratory rate")
    mean_ibi: Optional[float] = Field(default=None, description="Mean inter-breath interval (seconds)")
    std_ibi: Optional[float] = Field(default=None, description="Standard deviation of inter-breath intervals")
    num_breaths: Optional[float] = Field(default=None, description="Total breath count")

    # Breathing Pause Features
    max_pause_sec: Optional[float] = Field(default=None, description="Duration of longest breathing pause (seconds)")
    pause_count_10s: Optional[float] = Field(default=None, description="Breathing pauses >= 10s")
    pause_count_20s: Optional[float] = Field(default=None, description="Breathing pauses >= 20s (apnea)")
    pause_count_30s: Optional[float] = Field(default=None, description="Breathing pauses >= 30s (critical)")
    total_pause_duration_sec: Optional[float] = Field(default=None, description="Total pause duration")
    has_pause_10s: Optional[float] = Field(default=None, description="Binary flag for pause >= 10s (0 or 1)")
    has_pause_20s: Optional[float] = Field(default=None, description="Binary flag for pause >= 20s (0 or 1)")
    has_pause_30s: Optional[float] = Field(default=None, description="Binary flag for pause >= 30s (0 or 1)")

    # SpO2 Features
    mean_spo2: Optional[float] = Field(default=None, description="Mean oxygen saturation (%)")
    min_spo2: Optional[float] = Field(default=None, description="Minimum oxygen saturation (%)")
    spo2_std: Optional[float] = Field(default=None, description="Standard deviation of SpO2")
    spo2_drop: Optional[float] = Field(default=None, description="Oxygen desaturation drop amount")
    desaturation_flag: Optional[float] = Field(default=None, description="Binary flag for desaturation (0 or 1)")
    spo2_below_88_flag: Optional[float] = Field(default=None, description="Binary flag for SpO2 < 88%")
    spo2_below_85_flag: Optional[float] = Field(default=None, description="Binary flag for SpO2 < 85%")
    spo2_below_80_flag: Optional[float] = Field(default=None, description="Binary flag for SpO2 < 80%")

    class Config:
        extra = "forbid"
        schema_extra = {
            "example": {
                "mean_hr": 130.0,
                "std_hr": 18.0,
                "min_hr": 88.0,
                "max_hr": 165.0,
                "mean_rri": 465.0,
                "std_rri": 55.0,
                "rmssd": 28.0,
                "nn50": 35.0,
                "pnn50": 3.5,
                "num_rpeaks": 980.0,
                "brady_count_100": 25.0,
                "brady_count_80": 8.0,
                "brady_count_60": 0.0,
                "brady_duration_total_sec": 18.5,
                "brady_min_hr": 88.0,
                "has_bradycardia": 1.0,
                "mean_rr": 32.0,
                "std_rr": 22.0,
                "min_rr": 6.0,
                "max_rr": 75.0,
                "mean_ibi": 2.8,
                "std_ibi": 3.5,
                "num_breaths": 150.0,
                "max_pause_sec": 16.0,
                "pause_count_10s": 3.0,
                "pause_count_20s": 0.0,
                "pause_count_30s": 0.0,
                "total_pause_duration_sec": 42.0,
                "has_pause_10s": 1.0,
                "has_pause_20s": 0.0,
                "has_pause_30s": 0.0,
                "mean_spo2": 91.5,
                "min_spo2": 87.0,
                "spo2_std": 2.8,
                "spo2_drop": 4.5,
                "desaturation_flag": 1.0,
                "spo2_below_88_flag": 1.0,
                "spo2_below_85_flag": 0.0,
                "spo2_below_80_flag": 0.0
            }
        }


# Global variable to store loaded model
model_bundle = None


def pydantic_to_dict(readings: SensorReadings) -> Dict[str, Any]:
    """
    Supports both Pydantic v1 and v2.
    Keeps only submitted fields and removes None values.
    """
    if hasattr(readings, "model_dump"):
        data = readings.model_dump()
    else:
        data = readings.dict()

    return {k: v for k, v in data.items() if v is not None}


def normalize_model_status(result: Dict[str, Any]) -> Dict[str, Any]:
    """
    Align status with the model probability threshold.

    This is NOT a clinical override.
    It only fixes contradiction like:
    prediction = pre_apnea but status = Low Risk.
    """
    probability = float(result.get("probability", 0.0))
    threshold = float(result.get("threshold_used", 0.5))

    if probability < threshold:
        result["status"] = "Low Risk"
        result["action"] = "Continue monitoring. No immediate action needed."
    elif probability < 0.7:
        result["status"] = "Medium Risk"
        result["action"] = "Increase monitoring frequency. Prepare for possible intervention."
    else:
        result["status"] = "High Risk"
        result["action"] = "ALERT: High apnea risk detected. Immediate clinical attention recommended."

    return result


@app.on_event("startup")
def startup_event():
    global model_bundle

    try:
        model_bundle = load_model()
        print("Model bundle loaded successfully.")
    except Exception as e:
        model_bundle = None
        print(f"Error loading model bundle: {e}")


@app.get("/", tags=["General"])
def read_root():
    return {
        "message": "Welcome to the Neonatal Apnea Prediction API!",
        "docs_url": "/docs",
        "health_url": "/health",
        "model_info_url": "/model-info",
        "predict_url": "/predict"
    }


@app.get("/health", tags=["General"])
def health_check():
    return {
        "status": "healthy",
        "model_loaded": model_bundle is not None
    }


@app.get("/model-info", tags=["Metadata"])
def get_model_info():
    if model_bundle is None:
        raise HTTPException(status_code=503, detail="Model is not loaded.")

    return {
        "model_file": "best_model2_complete_case.pkl",
        "algorithm": model_bundle.get("algorithm"),
        "variant": model_bundle.get("variant"),
        "threshold": float(model_bundle.get("threshold", 0.5)),
        "features_count": len(model_bundle.get("feature_cols", [])),
        "required_features": model_bundle.get("feature_cols", [])
    }


@app.post("/predict", tags=["Prediction"])
def predict(readings: SensorReadings):
    if model_bundle is None:
        raise HTTPException(
            status_code=503,
            detail="Model not loaded. Please train or provide model."
        )

    input_dict = pydantic_to_dict(readings)

    if not input_dict:
        raise HTTPException(
            status_code=400,
            detail="Request body must contain all required sensor reading features."
        )

    required_features = model_bundle.get("feature_cols", [])

    if not required_features:
        raise HTTPException(
            status_code=500,
            detail="Model feature list is missing or empty. Please check the model bundle."
        )

    missing_features = [feature for feature in required_features if feature not in input_dict]

    if missing_features:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Missing required input features. Prediction cannot be performed.",
                "missing_features_count": len(missing_features),
                "missing_features": missing_features,
                "required_features_count": len(required_features),
                "submitted_features_count": len(input_dict),
                "submitted_features": list(input_dict.keys())
            }
        )

    extra_features = [feature for feature in input_dict.keys() if feature not in required_features]

    if extra_features:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Unknown input features were submitted. Please send only model-required features.",
                "extra_features": extra_features,
                "required_features": required_features
            }
        )

    try:
        result = predict_apnea_risk(model_bundle, input_dict)

        result["threshold_used"] = float(
            result.get("threshold_used", model_bundle.get("threshold", 0.5))
        )

        result = normalize_model_status(result)

        return {
            "prediction": result["prediction"],
            "probability": float(result["probability"]),
            "status": result["status"],
            "action": result["action"],
            "threshold_used": float(result["threshold_used"]),
            "features_submitted": list(input_dict.keys()),
            "missing_features": []
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Prediction error: {str(e)}"
        )


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="127.0.0.1",
        port=8000,
        reload=True
    )