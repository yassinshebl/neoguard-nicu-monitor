"""
Reusable test payloads for the Neonatal Apnea Prediction API.
These feature names match the SensorReadings model in app.py and the 39 feature_cols inside best_model2_complete_case.pkl.
"""

NORMAL = {
    "mean_hr": 155.0, "std_hr": 6.5, "min_hr": 138.0, "max_hr": 172.0,
    "mean_rri": 387.0, "std_rri": 16.0, "rmssd": 5.2, "nn50": 1.0,
    "pnn50": 0.1, "num_rpeaks": 1150.0,
    "brady_count_100": 0.0, "brady_count_80": 0.0, "brady_count_60": 0.0,
    "brady_duration_total_sec": 0.0, "brady_min_hr": 138.0, "has_bradycardia": 0.0,
    "mean_rr": 55.0, "std_rr": 12.0, "min_rr": 30.0, "max_rr": 80.0,
    "mean_ibi": 1.1, "std_ibi": 0.5, "num_breaths": 400.0,
    "max_pause_sec": 4.5, "pause_count_10s": 0.0, "pause_count_20s": 0.0,
    "pause_count_30s": 0.0, "total_pause_duration_sec": 0.0,
    "has_pause_10s": 0.0, "has_pause_20s": 0.0, "has_pause_30s": 0.0,
    "mean_spo2": 96.5, "min_spo2": 94.0, "spo2_std": 0.8, "spo2_drop": 2.5,
    "desaturation_flag": 0.0, "spo2_below_88_flag": 0.0,
    "spo2_below_85_flag": 0.0, "spo2_below_80_flag": 0.0,
}

MODERATE_APNEA = {
    "mean_hr": 130.0, "std_hr": 18.0, "min_hr": 88.0, "max_hr": 165.0,
    "mean_rri": 465.0, "std_rri": 55.0, "rmssd": 28.0,
    "nn50": 35.0, "pnn50": 3.5, "num_rpeaks": 980.0,
    "brady_count_100": 25.0, "brady_count_80": 8.0, "brady_count_60": 0.0,
    "brady_duration_total_sec": 18.5, "brady_min_hr": 88.0, "has_bradycardia": 1.0,
    "mean_rr": 32.0, "std_rr": 22.0, "min_rr": 6.0, "max_rr": 75.0,
    "mean_ibi": 2.8, "std_ibi": 3.5, "num_breaths": 150.0,
    "max_pause_sec": 16.0, "pause_count_10s": 3.0, "pause_count_20s": 0.0,
    "pause_count_30s": 0.0, "total_pause_duration_sec": 42.0,
    "has_pause_10s": 1.0, "has_pause_20s": 0.0, "has_pause_30s": 0.0,
    "mean_spo2": 91.5, "min_spo2": 87.0, "spo2_std": 2.8, "spo2_drop": 4.5,
    "desaturation_flag": 1.0, "spo2_below_88_flag": 1.0,
    "spo2_below_85_flag": 0.0, "spo2_below_80_flag": 0.0,
}

CONFIRMED_APNEA = {
    "mean_hr": 105.0, "std_hr": 25.0, "min_hr": 65.0, "max_hr": 155.0,
    "mean_rri": 570.0, "std_rri": 80.0, "rmssd": 45.0,
    "nn50": 80.0, "pnn50": 8.0, "num_rpeaks": 820.0,
    "brady_count_100": 70.0, "brady_count_80": 25.0, "brady_count_60": 0.0,
    "brady_duration_total_sec": 55.0, "brady_min_hr": 65.0, "has_bradycardia": 1.0,
    "mean_rr": 22.0, "std_rr": 26.0, "min_rr": 0.0, "max_rr": 65.0,
    "mean_ibi": 4.5, "std_ibi": 6.0, "num_breaths": 95.0,
    "max_pause_sec": 24.0, "pause_count_10s": 5.0, "pause_count_20s": 2.0,
    "pause_count_30s": 0.0, "total_pause_duration_sec": 95.0,
    "has_pause_10s": 1.0, "has_pause_20s": 1.0, "has_pause_30s": 0.0,
    "mean_spo2": 88.0, "min_spo2": 82.0, "spo2_std": 4.5, "spo2_drop": 9.0,
    "desaturation_flag": 1.0, "spo2_below_88_flag": 1.0,
    "spo2_below_85_flag": 1.0, "spo2_below_80_flag": 0.0,
}

CRITICAL_APNEA = {
    "mean_hr": 90.0, "std_hr": 30.0, "min_hr": 48.0, "max_hr": 150.0,
    "mean_rri": 670.0, "std_rri": 110.0, "rmssd": 70.0,
    "nn50": 140.0, "pnn50": 14.0, "num_rpeaks": 700.0,
    "brady_count_100": 120.0, "brady_count_80": 60.0, "brady_count_60": 15.0,
    "brady_duration_total_sec": 120.0, "brady_min_hr": 48.0, "has_bradycardia": 1.0,
    "mean_rr": 14.0, "std_rr": 30.0, "min_rr": 0.0, "max_rr": 60.0,
    "mean_ibi": 7.0, "std_ibi": 9.0, "num_breaths": 60.0,
    "max_pause_sec": 36.0, "pause_count_10s": 8.0, "pause_count_20s": 4.0,
    "pause_count_30s": 1.0, "total_pause_duration_sec": 180.0,
    "has_pause_10s": 1.0, "has_pause_20s": 1.0, "has_pause_30s": 1.0,
    "mean_spo2": 84.0, "min_spo2": 76.0, "spo2_std": 6.0, "spo2_drop": 16.0,
    "desaturation_flag": 1.0, "spo2_below_88_flag": 1.0,
    "spo2_below_85_flag": 1.0, "spo2_below_80_flag": 1.0,
}

MINIMAL_VALID = {
    "mean_hr": 130.0,
    "mean_rr": 35.0,
    "mean_spo2": 92.0,
}

INVALID_TYPE = {
    "mean_hr": "very high",
    "mean_rr": 35.0,
}

IMPOSSIBLE_NEGATIVE_VALUES = {
    "mean_hr": -120.0,
    "mean_rr": -30.0,
    "mean_spo2": -95.0,
    "max_pause_sec": -10.0,
}

SCENARIOS = {
    "normal": NORMAL,
    "moderate_apnea": MODERATE_APNEA,
    "confirmed_apnea": CONFIRMED_APNEA,
    "critical_apnea": CRITICAL_APNEA,
    "minimal_valid": MINIMAL_VALID,
}
