"""
Real-Time Sepsis-Risk & Physiological Deterioration Predictor
=============================================================
Simulates how a bedside Raspberry Pi device uses live stream sensor readings
(PPG, chest impedance/radar) to predict a continuous deterioration score.
"""

import numpy as np
import joblib
from pathlib import Path

BASE_DIR = Path(__file__).parent


def load_model(model_path=None):
    """Load the trained sepsis risk regression bundle."""
    if model_path is None:
        model_path = BASE_DIR / 'best_sepsis_risk_regressor.pkl'
        
    if not model_path.exists():
        raise FileNotFoundError(
            f"No trained sepsis-risk model found at {model_path}. Run sepsis_risk_pipeline.py first."
        )
        
    bundle = joblib.load(model_path)
    print(f"Loaded Sepsis Risk Regressor: {model_path.name}")
    print(f"  Algorithm: {bundle['algorithm']}")
    print(f"  Variant: {bundle['variant']}")
    print(f"  Features: {len(bundle['feature_cols'])} columns")
    return bundle


def get_main_contributors(readings):
    """Identify which physiological thresholds are violated to provide clinical context."""
    contributors = []
    
    # 1. Temperature
    temp = readings.get('temperature_c', 37.0)
    if temp < 36.0:
        contributors.append(f"Hypothermia detected ({temp:.1f}°C)")
    elif temp > 38.5:
        contributors.append(f"Fever/Hyperthermia detected ({temp:.1f}°C)")
        
    # 2. HR Abnormalities
    mean_hr = readings.get('mean_hr', 140.0)
    max_hr = readings.get('max_hr', 140.0)
    min_hr = readings.get('min_hr', 140.0)
    has_brady = readings.get('has_bradycardia', 0) == 1
    
    if mean_hr > 180 or max_hr > 180:
        contributors.append(f"Tachycardia (Elevated HR, mean={mean_hr:.0f}, max={max_hr:.0f} bpm)")
    if min_hr < 100 or has_brady:
        contributors.append(f"Bradycardia (Reduced HR, min={min_hr:.0f} bpm)")
        
    # 3. RR Abnormalities
    mean_rr = readings.get('mean_rr', 45.0)
    max_rr = readings.get('max_rr', 45.0)
    if mean_rr > 60 or max_rr > 60:
        contributors.append(f"Tachypnea (Rapid breathing, mean={mean_rr:.0f}, max={max_rr:.0f} br/min)")
        
    # 4. SpO2 Instability
    min_spo2 = readings.get('min_spo2', 95.0)
    mean_spo2 = readings.get('mean_spo2', 96.0)
    if min_spo2 < 80:
        contributors.append(f"Severe SpO2 Instability (Critical desaturation down to {min_spo2:.0f}%)")
    elif min_spo2 < 90 or mean_spo2 < 90:
        contributors.append(f"Moderate SpO2 Instability (Oxygen desaturation, min={min_spo2:.0f}%)")
        
    # 5. HRV Deterioration
    rmssd = readings.get('rmssd', 8.0)
    baseline = readings.get('hrv_baseline', 8.0)
    if baseline > 0:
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


def predict_sepsis_risk(bundle, readings):
    """
    Predict physiological deterioration score (0.0 to 1.0) and map to a clinical dashboard category.
    """
    feature_cols = bundle['feature_cols']
    model = bundle['model']
    imputer = bundle.get('imputer')
    scaler = bundle.get('scaler')
    
    # Assemble feature vector in correct ordered format
    X = np.array([[readings.get(col, np.nan) for col in feature_cols]])
    
    # Impute if imputer is present
    if imputer is not None:
        X = imputer.transform(X)
        
    # Scale if scaler is present (Ridge model)
    algo = bundle.get('algorithm', '')
    if 'Ridge' in algo and scaler is not None:
        X = scaler.transform(X)
        
    # Predict continuous score
    pred_score = model.predict(X)[0]
    pred_score = np.clip(pred_score, 0.0, 1.0)
    
    # Translate score to clinical risk level and recommendations
    pct = pred_score * 100.0
    if pct <= 30.0:
        risk_level = 'Low'
        rec = "Routine nursing care. Keep monitoring patient vitals."
    elif pct <= 60.0:
        risk_level = 'Moderate'
        rec = "Increase frequency of clinical observations. Notify bedside nurse."
    elif pct <= 80.0:
        risk_level = 'High'
        rec = "Urgent clinical review requested. Assess for early signs of sepsis or pneumonia."
    else:
        risk_level = 'Critical'
        rec = "CRITICAL ALERT: High risk of shock or severe organ dysfunction. Immediate medical intervention required."
        
    # Get threshold contributors
    contributors = get_main_contributors(readings)
    
    return {
        'physiological_deterioration_score': pred_score,
        'physiological_deterioration_percentage': pct,
        'risk_level': risk_level,
        'clinical_recommendation': rec,
        'main_contributors': contributors
    }


def demo():
    """Run simulated medical scenarios to demonstrate real-time predictor functionality."""
    print("=" * 70)
    print("  Real-Time Neonatal Sepsis-Risk & Deterioration Predictor Demo")
    print("=" * 70)
    print("  DISCLAIMER: This module is an MVP proof-of-concept.")
    print("  It does NOT provide confirmed sepsis diagnosis.")
    print("  Confirmed neonatal sepsis requires clinical assessment and laboratory")
    print("  evidence such as blood cultures, CBC/CRP or other inflammatory markers,")
    print("  and treatment context.")
    print("=" * 70)
    
    try:
        bundle = load_model()
    except FileNotFoundError as e:
        print(f"Error: {e}")
        return
        
    # ── CASE 1: Clinically Stable Neonate ──
    stable_readings = {
        'temperature_c': 36.8,
        'mean_hr': 148.0, 'std_hr': 6.2, 'min_hr': 135.0, 'max_hr': 160.0,
        'mean_rri': 405.0, 'std_rri': 18.0, 'rmssd': 7.8,
        'nn50': 2, 'pnn50': 0.15, 'num_rpeaks': 1110,
        'brady_count_100': 0, 'brady_count_80': 0, 'brady_count_60': 0,
        'brady_duration_total_sec': 0.0, 'brady_min_hr': 135.0, 'has_bradycardia': 0,
        'mean_rr': 48.0, 'std_rr': 10.0, 'min_rr': 28.0, 'max_rr': 70.0,
        'mean_ibi': 1.25, 'std_ibi': 0.45, 'num_breaths': 360,
        'max_pause_sec': 3.2, 'pause_count_10s': 0, 'pause_count_20s': 0,
        'pause_count_30s': 0, 'total_pause_duration_sec': 0.0,
        'has_pause_10s': 0, 'has_pause_20s': 0, 'has_pause_30s': 0,
        'mean_spo2': 97.2, 'min_spo2': 94.8, 'spo2_std': 0.5,
        'spo2_drop': 1.8, 'desaturation_flag': 0,
        'spo2_below_88_flag': 0, 'spo2_below_85_flag': 0, 'spo2_below_80_flag': 0,
        
        # Baselines and 6h rolling
        'hrv_baseline': 7.5,
        'apnea_event_count_6h': 0, 'brady_burden_6h': 0,
        'pause_burden_6h': 0.0, 'desat_burden_6h': 0, 'spo2_instability_count_6h': 0
    }
    
    # ── CASE 2: Moderate Deterioration (Mild Fever + Tachypnea + HRV Drop) ──
    moderate_readings = {
        'temperature_c': 38.6,  # Fever threshold is 38.5°C
        'mean_hr': 165.0, 'std_hr': 12.0, 'min_hr': 120.0, 'max_hr': 185.0,  # Max HR elevated
        'mean_rri': 363.0, 'std_rri': 24.0, 'rmssd': 5.1,  # Baseline RMSSD was 8.0, so this is >35% drop
        'nn50': 1, 'pnn50': 0.05, 'num_rpeaks': 1240,
        'brady_count_100': 1, 'brady_count_80': 0, 'brady_count_60': 0,
        'brady_duration_total_sec': 2.5, 'brady_min_hr': 120.0, 'has_bradycardia': 0,
        'mean_rr': 64.0, 'std_rr': 15.0, 'min_rr': 30.0, 'max_rr': 92.0,  # Tachypnea
        'mean_ibi': 0.94, 'std_ibi': 0.35, 'num_breaths': 480,
        'max_pause_sec': 5.8, 'pause_count_10s': 0, 'pause_count_20s': 0,
        'pause_count_30s': 0, 'total_pause_duration_sec': 0.0,
        'has_pause_10s': 0, 'has_pause_20s': 0, 'has_pause_30s': 0,
        'mean_spo2': 94.5, 'min_spo2': 90.2, 'spo2_std': 1.5,
        'spo2_drop': 3.1, 'desaturation_flag': 0,
        'spo2_below_88_flag': 0, 'spo2_below_85_flag': 0, 'spo2_below_80_flag': 0,
        
        # Baselines and 6h rolling
        'hrv_baseline': 8.0,
        'apnea_event_count_6h': 1, 'brady_burden_6h': 4,
        'pause_burden_6h': 5.0, 'desat_burden_6h': 1, 'spo2_instability_count_6h': 1
    }
    
    # ── CASE 3: Critical Medical Alert (Hypothermia + Severe SpO2 Drops + 45% HRV Drop + High Burden) ──
    critical_readings = {
        'temperature_c': 35.2,  # Hypothermia (<36.0°C)
        'mean_hr': 130.0, 'std_hr': 22.0, 'min_hr': 82.0, 'max_hr': 175.0,  # Bradycardia counts
        'mean_rri': 461.0, 'std_rri': 68.0, 'rmssd': 3.9,  # Baseline RMSSD was 8.0, so this is >50% drop
        'nn50': 0, 'pnn50': 0.0, 'num_rpeaks': 975,
        'brady_count_100': 18, 'brady_count_80': 5, 'brady_count_60': 0,
        'brady_duration_total_sec': 28.4, 'brady_min_hr': 82.0, 'has_bradycardia': 1,
        'mean_rr': 28.0, 'std_rr': 24.0, 'min_rr': 4.0, 'max_rr': 80.0,
        'mean_ibi': 3.2, 'std_ibi': 4.2, 'num_breaths': 195,
        'max_pause_sec': 22.0, 'pause_count_10s': 4, 'pause_count_20s': 1,
        'pause_count_30s': 0, 'total_pause_duration_sec': 65.0,
        'has_pause_10s': 1, 'has_pause_20s': 1, 'has_pause_30s': 0,
        'mean_spo2': 88.5, 'min_spo2': 74.0, 'spo2_std': 4.8,  # Severe SpO2 drop (<80%)
        'spo2_drop': 8.5, 'desaturation_flag': 1,
        'spo2_below_88_flag': 1, 'spo2_below_85_flag': 1, 'spo2_below_80_flag': 1,
        
        # Baselines and 6h rolling
        'hrv_baseline': 8.0,
        'apnea_event_count_6h': 4, 'brady_burden_6h': 45,  # High clinical burdens
        'pause_burden_6h': 120.0, 'desat_burden_6h': 6, 'spo2_instability_count_6h': 8
    }
    
    scenarios = [
        ("SCENARIO 1: Clinically Stable Infant", stable_readings),
        ("SCENARIO 2: Moderate Physiological Deterioration", moderate_readings),
        ("SCENARIO 3: CRITICAL Sepsis-Risk / Physiological Deterioration Alert", critical_readings)
    ]
    
    for title, readings in scenarios:
        print(f"\n>>> {title}")
        res = predict_sepsis_risk(bundle, readings)
        print(f"  Sepsis-Risk / Physiological Deterioration: {res['physiological_deterioration_percentage']:.1f}% — {res['risk_level']}")
        print(f"  Clinical Recommendation      : {res['clinical_recommendation']}")
        print(f"  Identified Risk Contributors :")
        for cont in res['main_contributors']:
            print(f"    - {cont}")
            
    print("\n" + "=" * 70)
    print("  Real-time prediction demo complete.")
    print("=" * 70)


if __name__ == '__main__':
    demo()
