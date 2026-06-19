import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi import APIRouter, HTTPException
from backend.db import influx_client
from backend.routes import predictions
from backend import config

router = APIRouter()

def build_status(heart_rate: float, spo2: float, skin_temp: float, resp_rate: float) -> str:
    """Build patient alarm status based on clinical threshold rules."""
    # Do not report STABLE just because every vital is missing — that would
    # make a fully disconnected patient look clinically fine.
    if heart_rate is None and spo2 is None and skin_temp is None and resp_rate is None:
        return "NO_DATA"

    if (spo2 is not None and spo2 < 90) or \
       (heart_rate is not None and (heart_rate < 100 or heart_rate > 180)) or \
       (skin_temp is not None and (skin_temp < 35.5 or skin_temp > 38.5)) or \
       (resp_rate is not None and resp_rate < 20):
        return "EMERGENCY"
        
    if (spo2 is not None and spo2 < 94) or \
       (skin_temp is not None and (skin_temp < 36.0 or skin_temp > 38.0)) or \
       (resp_rate is not None and resp_rate < 30):
        return "WARNING"
        
    return "STABLE"


@router.get("/api/patients")
def get_patients():
    """
    Exposes a list of patients with their latest vitals, real-time time-series history
    from InfluxDB, and ML model predictions.
    Matches the exact layout of the legacy Flask backend to ensure frontend backward-compatibility.
    """
    patient_id = config.PATIENT_ID
    
    try:
        # 1. Fetch latest vitals
        vitals = influx_client.query_latest_sensor_values(patient_id)
        heart_rate = int(vitals["heart_rate"]) if vitals.get("heart_rate") is not None else None
        spo2 = int(vitals["spo2"]) if vitals.get("spo2") is not None else None
        resp_rate = int(vitals["respiration_rate"]) if vitals.get("respiration_rate") is not None else None
        skin_temp = float(vitals["skin_temp"]) if vitals.get("skin_temp") is not None else None
        
        # 2. Fetch latest incubator environment readings
        incubator = influx_client.query_latest_incubator_values(patient_id)
        air_temp = float(incubator["air_temp"]) if incubator.get("air_temp") is not None else None
        humidity = int(incubator["humidity"]) if incubator.get("humidity") is not None else None

        # 3. Compile real time-series history from the last 10 minutes
        history = []
        window_points = influx_client.query_sensor_window(patient_id, minutes=10)
        for pt in window_points:
            t_str = "Now"
            if pt.get("timestamp"):
                try:
                    # e.g., '2026-05-24T05:24:12.986636+00:00' -> '05:24'
                    t_parts = pt["timestamp"].split("T")[1].split(":")
                    t_str = f"{t_parts[0]}:{t_parts[1]}"
                except Exception:
                    t_str = "Now"

            history.append({
                "time": t_str,
                "heartRate": int(pt["heart_rate"]) if pt.get("heart_rate") is not None else None,
                "spO2": int(pt["spo2"]) if pt.get("spo2") is not None else None,
                "temp": float(pt["skin_temp"]) if pt.get("skin_temp") is not None else None
            })

        if not history:
            # No points in the last 10-minute window — do NOT copy the
            # latest/last-known reading in here. That would make the chart
            # and vitals look like there's current live data when there
            # isn't. Show explicit "no current data" instead.
            history = [{
                "time": "Now",
                "heartRate": None,
                "spO2": None,
                "temp": None
            }]

        # 4. Fetch latest ML predictions (if available)
        ml_data = {
            "apnea": None,
            "sepsis": None
        }

        # NOTE: ml_data stays None for apnea/sepsis unless the backend actually
        # stored a successful prediction — never default to a fake "Low Risk".
        preds = predictions.get_latest_predictions(patient_id)
        if preds:
            if preds.get("apnea") and preds["apnea"].get("success"):
                ml_data["apnea"] = {
                    "prediction": preds["apnea"]["prediction"],
                    "probability": preds["apnea"]["probability"],
                    "status": preds["apnea"]["status"],
                    "timestamp": preds["apnea"].get("timestamp"),
                    "data_status": preds["apnea"].get("data_status"),
                    "window_points": preds["apnea"].get("window_points"),
                }
            if preds.get("sepsis") and preds["sepsis"].get("success"):
                ml_data["sepsis"] = {
                    "score": preds["sepsis"]["physiological_deterioration_score"],
                    "percentage": preds["sepsis"]["physiological_deterioration_percentage"],
                    "risk_level": preds["sepsis"]["risk_level"],
                    "timestamp": preds["sepsis"].get("timestamp"),
                    "data_status": preds["sepsis"].get("data_status"),
                    "window_points": preds["sepsis"].get("window_points"),
                }

        status = build_status(heart_rate, spo2, skin_temp, resp_rate)

        # Get central state statuses (READ-ONLY — no actuator side effects)
        # NOTE: Access via module reference so initialize_hardware() replacements
        # are reflected on the Pi.
        from backend.control import system_state
        from backend.routes.apnea_detection import get_latest_detection
        prev_status = system_state.prevention_manager.get_status()
        thermal_status = system_state.thermal_controller.get_status()
        humidity_status = system_state.humidity_monitor.get_status()
        detection_status = get_latest_detection()
        actuators_status = system_state.driver.get_state().to_dict()
        
        hw_status = influx_client.query_latest_system_status()

        # 5. Build final patient object structure
        baby = {
            "id": patient_id,
            "name": "Baby 01",
            "vibrationActivity": 42 if system_state.prevention_manager.vibration_active else 0,
            "heartRate": heart_rate,
            "spO2": spo2,
            "temperature": skin_temp,
            "respRate": resp_rate,
            "status": status,
            "thresholds": {
                "vibrationLimit": 20
            },
            "incubatorReadings": {
                "temp": air_temp,
                "humidity": humidity
                # oxygen removed
            },
            "sensors": {
                "respiratory": hw_status.get("ppg_status") == "online",
                "heartRate": hw_status.get("ppg_status") == "online",
                "temperature": hw_status.get("temperature_sensor_status") == "online"
            },
            "ml": ml_data,
            "history": history,
            "systemStatus": {
                "prevention": prev_status,
                "thermal": thermal_status,
                "humidity": humidity_status,
                "detection": detection_status,
                "actuators": actuators_status,
                "hardware": hw_status
            }
        }

        return [baby]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database aggregation error: {str(e)}")


@router.get("/api/alerts")
def get_alerts():
    """Stub alerts endpoint to satisfy compatibility and prevent frontend fallback mode."""
    return []
