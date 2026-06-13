# Apnea Detection — Documentation (Rule-Based v3)

> [!IMPORTANT]
> **Clinical MVP Disclaimer**: This software is an MVP proof-of-concept. It does **NOT** provide a clinically confirmed diagnosis of neonatal apnea. The detection system is designed as a simulation and clinical research prototype. All clinical decisions must be made by qualified medical personnel.

---

## 1. Overview: Prediction vs Detection

The apnea module contains **two independent, parallel systems** working together:

| Component | Method | Purpose | Target | Window |
|---|---|---|---|---|
| **Prediction** | ML Model | Early warning / prevention | `inter_apnea` vs `pre_apnea` | 7.5 minutes |
| **Detection** | **Rule-Based** | Active event identification | 5 states (see below) | 1 minute |

### Why Two Systems?

- **Prediction** = the infant is at risk of entering an apnea event in the near future. This allows **preventive** action (e.g., activating the Smart Vibratory Stimulation mattress before the event occurs). Uses a trained ML model.
- **Detection** = an apnea event is happening **right now**. This triggers **reactive** action (e.g., clinical alarm, emergency SVS activation). Uses clinical threshold rules.

The detection system does **NOT** replace the prediction model. Both run in parallel.

---

## 2. Architecture Change: ML → Rule-Based Detection

### Version History

1. **v1 (initial)**: Detection model trained on `new/final_all_windows.csv` — 7.5-min windows, no SpO2, ML-based (3 classes)
2. **v2 (SpO2-enhanced)**: Detection model trained with synthetic SpO2 features — 7.5-min windows, ML-based (3 classes)
3. **v2.1**: 1-minute window detection dataset created from sub-windowed 7.5-min data, ML model trained (XGBoost, AUC=1.000)
4. **v3 (current)**: **Rule-based detection** replaces ML-based detection for real-time use

### Why Rule-Based?

The architecture was changed from ML-based to rule-based for these reasons:

1. **Clear clinical thresholds**: Active apnea detection has well-established clinical threshold rules in neonatal medicine. Breathing pauses ≥ 20 sec, HR < 60 bpm, and SpO₂ < 80% are universally recognized critical thresholds.

2. **Severe class imbalance**: The 1-minute detection dataset is highly imbalanced:
   | Class | Count | Percentage |
   |---|---|---|
   | `no_apnea` | 40,443 | 99.0% |
   | `apnea_event` | 223 | 0.5% |
   | `critical_event` | 186 | 0.5% |
   
   This makes ML models prone to over-confidence on the majority class.

3. **Safety and transparency**: For real-time safety-critical applications, deterministic rules are more trustworthy, explainable, and auditable than probabilistic ML outputs. Every detection decision can be traced to exactly which threshold was triggered and what value caused it.

4. **No retraining needed**: Rule-based detection does not require model retraining when clinical thresholds are updated.

### ML Detection Files (Retained for Research)

The following files remain in the project for documentation and comparison history but are **not used** by the real-time service:

| File | Description | Status |
|---|---|---|
| `APNEA/best_apnea_detection_model.pkl` | 7.5-min ML detection model (LR) | Research only |
| `APNEA/best_apnea_detection_1min_model.pkl` | 1-min ML detection model (XGBoost) | Research only |
| `APNEA/apnea_detection_pipeline.py` | ML detection training pipeline | Research only |
| `APNEA/apnea_detection_dataset.csv` | ML detection dataset (7.5-min) | Research only |
| `APNEA/apnea_detection_1min_windows_with_spo2.csv` | ML detection dataset (1-min) | Research only |
| `APNEA/apnea_detection_model_comparison.csv` | ML model comparison results | Research only |
| `APNEA/apnea_detection_1min_model_comparison.csv` | 1-min ML model comparison | Research only |

---

## 3. Detection States

The rule-based detector classifies the infant's current state into **5 states**:

| State | Severity | Description |
|---|---|---|
| `no_apnea` | Normal | All readings within normal range |
| `warning_pause` | Warning | Breathing pause ≥ 10 sec, not confirmed apnea |
| `cardiorespiratory_warning` | Warning | HR or SpO₂ abnormal, but no detected apnea pause |
| `apnea_event` | High | Active apnea confirmed (pause-based or ABH) |
| `critical_event` | Critical | Life-threatening event requiring immediate response |

### Difference: apnea_event vs cardiorespiratory_warning

- **`apnea_event`** requires a pause-based apnea condition: either a confirmed long pause (≥ 20s) or a short pause (10–20s) with concurrent bradycardia or desaturation (ABH = Apnea-Bradycardia-Hypoxemia).
- **`cardiorespiratory_warning`** is abnormal HR (< 100 bpm) or SpO₂ (< 88%) **without** a detected apnea breathing pause. It indicates physiological instability that is not necessarily apnea, but still requires clinical attention.

---

## 4. Clinical Thresholds

### All Thresholds (Exact Values)

| Category | Threshold | Value |
|---|---|---|
| Warning pause | `max_pause_sec` | ≥ 10 sec |
| Confirmed apnea | `max_pause_sec` | ≥ 20 sec |
| Short pause ABH | `max_pause_sec` 10–20 sec AND (HR < 100 OR SpO₂ < 88%) | Combined |
| Bradycardia | `min_hr` or `brady_min_hr` | < 100 bpm |
| Moderate bradycardia | `min_hr` or `brady_min_hr` | < 80 bpm |
| Severe bradycardia | `min_hr` or `brady_min_hr` | < 60 bpm |
| Desaturation | `min_spo2` | < 88% |
| High desaturation | `min_spo2` | < 85% |
| Critical desaturation | `min_spo2` | < 80% |
| Critical long pause | `max_pause_sec` | ≥ 30 sec |

### Rule Priority (Classification Order)

```
Step 1 — critical_event (highest priority):
    max_pause_sec >= 30
    OR min_hr < 60 OR brady_min_hr < 60
    OR min_spo2 < 80

Step 2 — apnea_event:
    max_pause_sec >= 20
    OR (10 <= max_pause_sec < 20 AND (min_hr < 100 OR brady_min_hr < 100 OR min_spo2 < 88))

Step 3 — warning_pause:
    max_pause_sec >= 10
    (but apnea_event and critical_event conditions NOT met)

Step 4 — cardiorespiratory_warning:
    No pause >= 10 sec, but:
    min_hr < 100 OR brady_min_hr < 100 OR min_spo2 < 88

Step 5 — no_apnea:
    None of the above conditions are true
```

> [!IMPORTANT]
> **critical_event overrides all other states.** Even if pause/RR looks normal, HR < 60 or SpO₂ < 80 triggers critical_event. If the event is caused by HR/SpO₂ without a pause, it is described as a critical cardiorespiratory event in the `reasons` field.

---

## 5. Input Features

### Required Features (used by rule-based detector)

| Feature | Type | Used For |
|---|---|---|
| `max_pause_sec` | float | Pause detection (primary) |
| `min_hr` | float | Bradycardia detection |
| `brady_min_hr` | float | Bradycardia detection (may be lower than min_hr) |
| `min_spo2` | float | Desaturation detection |
| `mean_rr` | float | Respiratory rate context |
| `min_rr` | float | Respiratory rate context |
| `max_rr` | float | Respiratory rate context |
| `mean_hr` | float | Heart rate context |
| `mean_spo2` | float | SpO₂ context |
| `has_bradycardia` | int | Binary bradycardia flag |
| `brady_count_100` | int | Bradycardia burden |
| `brady_count_80` | int | Moderate bradycardia burden |
| `brady_count_60` | int | Severe bradycardia burden |
| `desaturation_flag` | int | Binary desaturation flag |
| `spo2_below_88_flag` | int | SpO₂ < 88% flag |
| `spo2_below_85_flag` | int | SpO₂ < 85% flag |
| `spo2_below_80_flag` | int | SpO₂ < 80% flag |

### Live Detection (camera + PPG)

The `detect_apnea_live()` function in `apnea_service.py` accepts camera + PPG readings directly:

| Feature | Source | Description |
|---|---|---|
| `time_since_last_breath_sec` | Camera | **Primary live pause value** — grows in real-time |
| `max_pause_sec` | Camera | Longest completed pause in rolling window |
| `mean_rr`, `min_rr`, `max_rr` | Camera | Respiratory rate statistics |
| `heart_rate` | PPG (optional) | Used for bradycardia rules |
| `spo2` | PPG (optional) | Used for desaturation rules |

The effective pause for live detection is `max(time_since_last_breath_sec, max_pause_sec)`. If PPG is unavailable, HR/SpO₂ rules are skipped safely.

### Missing Value Handling

The detector **never crashes** due to missing values:

- If **SpO₂ is missing**: SpO₂-based rules are skipped. Pause and HR rules still apply.
- If **HR is missing**: HR-based rules are skipped. Pause and SpO₂ rules still apply.
- If **pause is missing**: Treated as 0 (no detected pause). HR and SpO₂ rules still apply.
- All values default to safe assumptions when unavailable.

---

## 6. Output Format

### Full Detection Output

```python
{
    "detection_class": "apnea_event",           # Primary classification
    "severity": "High",                          # Normal/Warning/High/Critical
    "warning_pause": True,                       # Pause >= 10s detected?
    "confirmed_apnea": True,                     # Apnea confirmed?
    "critical_event": False,                     # Critical event?
    "cardiorespiratory_warning": False,          # CR warning?
    "warning_type": [],                          # ["bradycardia","desaturation"] for CR warning
    "reasons": [                                 # Human-readable explanations
        "Short pause ABH detected: pause 15 sec with HR 92 bpm (<100 bpm)"
    ],
    "thresholds_triggered": {                    # All threshold flags
        "warning_pause": True,
        "confirmed_apnea": False,
        "short_pause_abh": True,
        "bradycardia": True,
        "moderate_bradycardia": False,
        "severe_bradycardia": False,
        "desaturation": False,
        "high_desaturation": False,
        "critical_desaturation": False,
        "critical_long_pause": False
    },
    "key_values": {                              # Actual sensor readings
        "max_pause_sec": 15.0,
        "min_hr": 92.0,
        "brady_min_hr": 92.0,
        "min_spo2": 91.0,
        "mean_spo2": 94.0,
        "mean_rr": 30.0,
        "min_rr": 22.0,
        "max_rr": 45.0
    },
    "recommended_action": "Trigger apnea alert/action and recheck after intervention.",
    "requires_recheck": True,
    "recheck_recommended_after_sec": 10,
    "escalation_rule": "If apnea persists after action/recheck, escalate to critical_event."
}
```

### Severity Mapping

| State | Severity |
|---|---|
| `no_apnea` | Normal |
| `warning_pause` | Warning |
| `cardiorespiratory_warning` | Warning |
| `apnea_event` | High |
| `critical_event` | Critical |

### Recommended Actions

| State | Action |
|---|---|
| `no_apnea` | Continue routine monitoring. |
| `warning_pause` | Warning pause detected. Continue close monitoring and recheck breathing pattern. |
| `cardiorespiratory_warning` | Cardiorespiratory warning detected. Review HR/SpO₂ and continue close monitoring. |
| `apnea_event` | Trigger apnea alert/action and recheck after intervention. |
| `critical_event` | CRITICAL ALERT: Immediate clinical response required. |

### Recheck Logic

| State | requires_recheck | recheck_sec |
|---|---|---|
| `no_apnea` | False | None |
| `warning_pause` | True | 15 |
| `cardiorespiratory_warning` | True | 15 |
| `apnea_event` | True | 10 |
| `critical_event` | True | 10 |

All events include: `escalation_rule = "If apnea persists after action/recheck, escalate to critical_event."`

---

## 7. Cardiorespiratory Warning — Detailed Output

For `cardiorespiratory_warning`, the output always includes **which reading triggered it and the actual value**:

```python
# Single trigger
{
    "detection_class": "cardiorespiratory_warning",
    "warning_type": ["bradycardia"],
    "reasons": ["Bradycardia warning: HR 92 bpm (<100 bpm)"],
}

# Multiple triggers
{
    "detection_class": "cardiorespiratory_warning",
    "warning_type": ["bradycardia", "desaturation"],
    "reasons": [
        "Bradycardia warning: HR 92 bpm (<100 bpm)",
        "Desaturation warning: SpO₂ 86% (<88%)"
    ],
}
```

This is important for the dashboard — clinicians need to see exactly which physiological parameter triggered the warning.

---

## 8. Integration with `new/apnea_service.py`

### API Functions

| Function | Purpose | Method | Window |
|---|---|---|---|
| `predict_apnea(patient_id, 7.5)` | Early warning prediction | ML model | 7.5 min |
| `detect_apnea(patient_id, 1.0)` | Active event detection | **Rule-based** | 1 min |
| `apply_apnea_detection_rules(features)` | Core rule engine | **Rule-based** | N/A |
| `run_apnea_module(patient_id)` | Combined prediction + detection + decision | Both | Both |

### Detection Output from `detect_apnea()`

```python
{
    "success": True,
    "patient_id": "patient_001",
    "timestamp": "2026-06-02T18:00:00Z",
    "detection_method": "rule_based",
    "final_detection_class": "apnea_event",
    "severity": "High",
    "warning_pause": True,
    "confirmed_apnea": True,
    "critical_event": False,
    "cardiorespiratory_warning": False,
    "warning_type": [],
    "reasons": ["Confirmed apnea: breathing pause 22 sec (>=20 sec)"],
    "thresholds_triggered": { ... },
    "key_values": { ... },
    "recommended_action": "Trigger apnea alert/action and recheck after intervention.",
    "requires_recheck": True,
    "recheck_recommended_after_sec": 10,
    "escalation_rule": "If apnea persists after action/recheck, escalate to critical_event.",
    "svs_mode": "Emergency/Termination Mode",
    "detection_window_minutes": 1.0,
    "feature_quality": { ... }
}
```

### Combined Decision from `run_apnea_module()`

Decision priority (highest to lowest):

1. `critical_event` detection → Critical priority
2. `apnea_event` detection → High priority
3. `warning_pause` / `cardiorespiratory_warning` → Medium-High priority
4. High pre-apnea prediction (≥ 0.7) → Medium-High priority
5. Medium pre-apnea prediction (≥ 0.4) → Medium priority
6. Stable / no apnea → Low priority

Detection always takes priority over prediction because detection means something is happening **now**.

---

## 9. RR / Pause Estimation Note

> [!WARNING]
> **Pause Detection — Historical vs Live**:
>
> **Historical/InfluxDB path** (apnea prediction, sepsis-risk):
> When querying InfluxDB for camera respiration data, `RR < 15 breaths/min` may still
> appear as a proxy in the old `extract_base_physiological_features()` function.
> The new `extract_camera_respiratory_features()` function uses true breath-by-breath
> features from the camera module instead.
>
> **Live path** (real-time apnea detection):
> The camera module provides `time_since_last_breath_sec` which is a **real-time growing value**
> that captures the ongoing pause while it is still happening. This is the primary pause value
> used by `detect_apnea_live()` for immediate detection.
>
> The clinical apnea thresholds remain:
> - Pause ≥ 10 sec: warning
> - Pause ≥ 20 sec: confirmed apnea
> - Pause ≥ 30 sec: critical
>
> **Implementation (2026-06-11)**: Camera marker tracking → breath peak detection → true
> inter-breath intervals → true `max_pause_sec` + real-time `time_since_last_breath_sec`.

---

## 10. Dashboard Display

The dashboard should show:

| Field | Source |
|---|---|
| **Apnea Detection State** | `detection_class` |
| **Severity** | `severity` (Normal / Warning / High / Critical) |
| **Reasons** | `reasons` list — exact triggered reading and value |
| **Key Values** | `key_values` — max_pause_sec, min_hr, min_spo2, etc. |
| **Thresholds Triggered** | `thresholds_triggered` — all boolean flags |
| **Requires Recheck** | `requires_recheck` and `recheck_recommended_after_sec` |
| **Recommended Action** | `recommended_action` |

Example reason strings:
```
"Desaturation warning: SpO₂ 86% (<88%)"
"Bradycardia warning: HR 92 bpm (<100 bpm)"
"Critical desaturation: SpO₂ 78% (<80%)"
"Critical long pause: pause 31 sec (>=30 sec)"
"Confirmed apnea: breathing pause 22 sec (>=20 sec)"
"Short pause ABH detected: pause 15 sec with HR 92 bpm (<100 bpm)"
```

---

## 11. Limitations

1. **Synthetic SpO₂ in historical ML models**: The ML detection models (v1, v2, v2.1) used synthetic SpO₂. The rule-based detector uses real SpO₂ from the PPG sensor when available.
2. **Pause estimation**: Live pause detection relies on `RR < 15 breaths/min` proxy until raw radar waveform breath-peak extraction is implemented.
3. **No temporal context**: The rule-based detector evaluates each 1-minute window independently. It does not track trends across consecutive windows.
4. **Small patient sample**: The original datasets were built from only 10 preterm infants. Clinical validation on larger populations is required.
5. **Rule granularity**: Rule-based detection uses fixed thresholds. Individual patients may have different baseline values. Adaptive thresholds could improve specificity.
6. **Recheck logic placeholder**: `requires_recheck` and `escalation_rule` are designed for the app/control layer — not yet implemented as automatic re-query.

---

## 12. Files

### Active (Used by Real-Time Service)

| File | Purpose |
|---|---|
| `new/apnea_service.py` | `apply_apnea_detection_rules()`, `detect_apnea()`, `run_apnea_module()` |
| `new/feature_extraction.py` | `extract_apnea_detection_features()` (returns all base features) |
| `new/model_loader.py` | Prediction model loader (detection model loader kept for research) |

### Research / History (Not Used by Real-Time Service)

| File | Purpose |
|---|---|
| `APNEA/apnea_detection_pipeline.py` | ML detection training pipeline (7.5-min, SpO₂-enhanced v2) |
| `APNEA/best_apnea_detection_model.pkl` | ML detection model (7.5-min, LR) |
| `APNEA/best_apnea_detection_1min_model.pkl` | ML detection model (1-min, XGBoost) |
| `APNEA/apnea_detection_dataset.csv` | ML detection dataset (7.5-min) |
| `APNEA/apnea_detection_1min_windows_with_spo2.csv` | ML detection dataset (1-min) |
| `APNEA/create_apnea_detection_1min_dataset.py` | 1-min dataset builder |
| `APNEA/train_apnea_detection_1min_model.py` | 1-min model trainer |

---

*This documentation is part of the Neonatal Incubator Decision-Support MVP.*
*Detection v3: Rule-based clinical threshold detection for real-time use.*
*ML detection models retained as research history.*
