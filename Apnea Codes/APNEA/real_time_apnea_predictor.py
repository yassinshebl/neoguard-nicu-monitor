"""
Real-Time Apnea Predictor (Part E)
====================================
Simulates how the final Raspberry Pi system will use
live sensor readings to predict apnea risk.

The final system expects inputs from:
  - PPG sensor: HR, HRV/PRV, SpO2
  - Radar sensor: RR / breathing features
"""

import numpy as np
import joblib
from pathlib import Path

BASE_DIR = Path(__file__).parent

# Feature order must match training
META_COLS = ['infant_id', 'window_idx', 'window_start_sec', 'window_end_sec', 'apnea_label']


def load_model(model_path=None):
    """Load the trained model and preprocessing objects."""
    if model_path is None:
        # Try Model 2 imputed first (recommended), fallback to others
        candidates = [
            'best_model2_complete_case.pkl'
        ]
        for c in candidates:
            p = BASE_DIR / c
            if p.exists():
                model_path = p
                break

    if model_path is None:
        raise FileNotFoundError('No trained model found. Run ml_pipeline.py first.')

    bundle = joblib.load(model_path)
    print(f'Loaded model: {model_path.name}')
    print(f'  Algorithm: {bundle["algorithm"]}')
    print(f'  Variant: {bundle["variant"]}')
    print(f'  Threshold: {bundle["threshold"]}')
    print(f'  Features: {len(bundle["feature_cols"])} columns')
    return bundle


def predict_apnea_risk(bundle, readings):
    """
    Predict apnea risk from a single window of sensor readings.

    Parameters
    ----------
    bundle : dict
        Loaded model bundle from load_model().
    readings : dict
        Dictionary of feature values for one 7.5-minute window.
        Keys must match the feature columns used during training.

    Returns
    -------
    dict with prediction results.
    """
    feature_cols = bundle['feature_cols']
    model = bundle['model']
    imputer = bundle.get('imputer')
    scaler = bundle.get('scaler')
    threshold = bundle.get('threshold', 0.5)

    # Build feature vector in correct order
    X = np.array([[readings.get(col, np.nan) for col in feature_cols]])

    # Apply preprocessing
    if imputer is not None:
        X = imputer.transform(X)

    # Check if model needs scaling (LogisticRegression)
    algo = bundle.get('algorithm', '')
    if 'Logistic' in algo and scaler is not None:
        X = scaler.transform(X)

    # Predict
    prob = model.predict_proba(X)[0, 1]
    prediction = 'pre_apnea' if prob >= threshold else 'inter_apnea'

    # Risk level
    if prob < 0.4:
        status = 'Low Risk'
        action = 'Continue monitoring. No immediate action needed.'
    elif prob < 0.7:
        status = 'Medium Risk'
        action = 'Increase monitoring frequency. Prepare for possible intervention.'
    else:
        status = 'High Risk'
        action = 'ALERT: High apnea risk detected. Immediate clinical attention recommended.'

    return {
        'prediction': prediction,
        'probability': prob,
        'status': status,
        'action': action,
        'threshold_used': threshold,
    }


def demo():
    """Run a demonstration with example sensor readings."""
    print('=' * 60)
    print('  Real-Time Apnea Risk Predictor')
    print('  (Simulation Mode)')
    print('=' * 60)

    bundle = load_model()
    feature_cols = bundle['feature_cols']

    # ── Example 1: Normal window ──
    normal_readings = {
        'mean_hr': 155.0, 'std_hr': 6.5, 'min_hr': 138.0, 'max_hr': 172.0,
        'mean_rri': 387.0, 'std_rri': 16.0, 'rmssd': 5.2,
        'nn50': 1, 'pnn50': 0.1, 'num_rpeaks': 1150,
        'brady_count_100': 0, 'brady_count_80': 0, 'brady_count_60': 0,
        'brady_duration_total_sec': 0.0, 'brady_min_hr': 138.0, 'has_bradycardia': 0,
        'mean_rr': 55.0, 'std_rr': 12.0, 'min_rr': 30.0, 'max_rr': 80.0,
        'mean_ibi': 1.1, 'std_ibi': 0.5, 'num_breaths': 400,
        'max_pause_sec': 4.5, 'pause_count_10s': 0, 'pause_count_20s': 0,
        'pause_count_30s': 0, 'total_pause_duration_sec': 0.0,
        'has_pause_10s': 0, 'has_pause_20s': 0, 'has_pause_30s': 0,
    }
    # Add SpO2 features if Model 2
    if any('spo2' in c for c in feature_cols):
        normal_readings.update({
            'mean_spo2': 96.5, 'min_spo2': 94.0, 'spo2_std': 0.8,
            'spo2_drop': 2.5, 'desaturation_flag': 0,
            'spo2_below_88_flag': 0, 'spo2_below_85_flag': 0, 'spo2_below_80_flag': 0,
        })

    print('\n--- Example 1: Normal Infant Window ---')
    result = predict_apnea_risk(bundle, normal_readings)
    print(f'  Infant ID: demo_infant')
    print(f'  HR: {normal_readings["mean_hr"]:.0f} bpm')
    print(f'  RR: {normal_readings["mean_rr"]:.0f} br/min')
    if 'mean_spo2' in normal_readings:
        print(f'  SpO2: {normal_readings["mean_spo2"]:.1f}%')
    print(f'  Apnea Risk: {result["probability"]*100:.1f}%')
    print(f'  Status: {result["status"]}')
    print(f'  Action: {result["action"]}')

    # ── Example 2: At-risk window ──
    risky_readings = {
        'mean_hr': 130.0, 'std_hr': 18.0, 'min_hr': 88.0, 'max_hr': 165.0,
        'mean_rri': 465.0, 'std_rri': 55.0, 'rmssd': 28.0,
        'nn50': 35, 'pnn50': 3.5, 'num_rpeaks': 980,
        'brady_count_100': 25, 'brady_count_80': 8, 'brady_count_60': 0,
        'brady_duration_total_sec': 18.5, 'brady_min_hr': 88.0, 'has_bradycardia': 1,
        'mean_rr': 32.0, 'std_rr': 22.0, 'min_rr': 6.0, 'max_rr': 75.0,
        'mean_ibi': 2.8, 'std_ibi': 3.5, 'num_breaths': 150,
        'max_pause_sec': 16.0, 'pause_count_10s': 3, 'pause_count_20s': 0,
        'pause_count_30s': 0, 'total_pause_duration_sec': 42.0,
        'has_pause_10s': 1, 'has_pause_20s': 0, 'has_pause_30s': 0,
    }
    if any('spo2' in c for c in feature_cols):
        risky_readings.update({
            'mean_spo2': 91.5, 'min_spo2': 87.0, 'spo2_std': 2.8,
            'spo2_drop': 4.5, 'desaturation_flag': 1,
            'spo2_below_88_flag': 1, 'spo2_below_85_flag': 0, 'spo2_below_80_flag': 0,
        })

    print('\n--- Example 2: At-Risk Infant Window ---')
    result = predict_apnea_risk(bundle, risky_readings)
    print(f'  Infant ID: demo_infant')
    print(f'  HR: {risky_readings["mean_hr"]:.0f} bpm')
    print(f'  RR: {risky_readings["mean_rr"]:.0f} br/min')
    if 'mean_spo2' in risky_readings:
        print(f'  SpO2: {risky_readings["mean_spo2"]:.1f}%')
    print(f'  Apnea Risk: {result["probability"]*100:.1f}%')
    print(f'  Status: {result["status"]}')
    print(f'  Action: {result["action"]}')

    print(f'\n{"="*60}')
    print('Demo complete.')
    print(f'{"="*60}')


if __name__ == '__main__':
    demo()
