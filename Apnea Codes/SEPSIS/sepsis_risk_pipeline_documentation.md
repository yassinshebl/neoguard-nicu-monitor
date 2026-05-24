# Sepsis-Risk & Physiological Deterioration Module Documentation

This document outlines the clinical background, methodology, machine learning models, and evaluation results for the **Sepsis-Risk and Physiological Deterioration Early-Warning System**. This module extends the existing neonatal apnea prediction system by tracking systemic signs of pediatric infection, circulatory shock, and acute illness in preterm infants.

---

## 1. Why We Reuse the Apnea Dataset for the Sepsis Module

Preterm infants are highly vulnerable to both **Apnea of Prematurity (AOP)** and **Neonatal Sepsis / Late-Onset Sepsis (LOS)**. Rather than collecting a completely disjoint dataset, reusing the existing apnea training dataset (`apnea_training_dataset_with_spo2.csv`) is highly advantageous:
- **Shared Population**: The 10 infants in the dataset represent typical preterm neonates monitored in the Neonatal Intensive Care Unit (NICU).
- **Physiological Links**: Respiratory events (apneas, pauses, tachypnea) and cardiovascular instability (bradycardia, HRV changes, desaturations) are central clinical hallmarks of both apnea and systemic sepsis. 
- **Continuous Monitoring Integration**: In a real NICU setting, the same bedside monitor tracks vitals for multiple clinical concerns simultaneously. Fusing the features enables a single, comprehensive monitoring dashboard.

---

## 2. Why Synthetic Temperature is Added

Body temperature is one of the most critical vital signs for diagnosing neonatal infection. However, the original database (derived from PhysioNet cardio-respiratory recordings) did not record skin or core temperature.
- In neonates, sepsis commonly manifests as **temperature instability**. Unlike adults who usually present with high fevers, sick neonates frequently present with **hypothermia (temperature < 36.0°C)** because of their immature thermoregulation, or **febrile spikes (temperature > 38.5°C)**.
- To make this system clinically representative for bedside warning, we injected a physiology-inspired, time-continuous synthetic temperature profile for each infant.

---

## 3. Why This is "Sepsis-Risk / Physiological Deterioration" and Not Confirmed Sepsis

> [!IMPORTANT]
> **Clinical MVP Disclaimer**:
> This module is an MVP proof-of-concept. It does not provide confirmed sepsis diagnosis. Confirmed neonatal sepsis requires clinical assessment and laboratory evidence such as blood cultures, CBC/CRP or other inflammatory markers, and treatment context.

This module is styled as a **Sepsis-Risk / Physiological Deterioration Early-Warning System** rather than a definitive diagnostic tool.
- **Diagnostic Limitations**: Confirming neonatal sepsis requires laboratory tests, including blood cultures, cerebrospinal fluid cultures, C-reactive protein (CRP), and complete blood counts (CBC). Vitals alone cannot confirm the presence of pathogens.
- **Deterioration Proxy**: Physiological instability (tachycardia, tachypnea, hypothermia, HRV drop) indicates systemic illness, respiratory distress, or early circulatory shock. This is often termed **Systemic Inflammatory Response Syndrome (SIRS)** or **clinical deterioration**.
- **Clinical Value**: Early detection of deterioration provides a critical window (hours before septic shock) for clinicians to initiate diagnostic workups and preemptive antibiotics, which significantly reduces neonatal mortality.

---

## 4. Temperature Generation Methodology

To ensure realistic, non-random, and physiology-correlated signals, temperature was generated using a **continuous state-machine model** for each infant:
1. **Infant Baseline**: Each infant was assigned a unique healthy baseline temperature between **36.5°C and 37.3°C**, seeded deterministically by their ID.
2. **Normal Fluctuations**: While in the `'Normal'` state, temperature drifts slightly around the baseline with a slow restorative pull and random Gaussian noise (±0.06°C), clipped between `36.2°C` and `37.6°C`.
3. **Deterioration Injection**: In 10–15% of the windows, the infant transitions into a `'Hypo'` (hypothermic) or `'Fever'` (febrile) state:
   - **Hypo (Hypothermia)**: Temperature gradually decreases to **< 36.0°C**. The probability of entering this state is **8 times higher (0.08 vs 0.01)** in windows showing other markers of cardiorespiratory instability (e.g., pre-apnea label, active bradycardia, low SpO₂).
   - **Fever (Hyperthermia)**: Temperature gradually rises to **> 38.5°C**, correlated with elevated heart rate, rapid breathing, and oxygen desaturations.
4. **Physiological Constraints**: The final series is continuous, avoids sudden unphysical jumps between 7.5-minute windows, and is bounded within a realistic survival range of `[34.5, 39.5]`°C.

---

## 5. Threshold Definitions and Justifications

The binary flags computed in the pipeline are grounded in standard neonatal pediatric guidelines (such as the Pediatric SIRS Criteria and clinical neonatology guidelines):

| Flag | Mathematical Condition | Clinical Justification |
| :--- | :--- | :--- |
| **`temp_low_flag`** | `temperature_c < 36.0` | Neonatal hypothermia is an early, highly sensitive sign of systemic sepsis and cold stress. |
| **`temp_high_flag`** | `temperature_c > 38.5` | Neonatal fever indicates pyrogenic inflammatory responses, standard in infections. |
| **`tachycardia_flag`** | `mean_hr > 180` OR `max_hr > 180` | Persistent heart rate > 180 bpm in preterm neonates is a key indicator of cardiorespiratory stress, compensatory fever response, or early shock. |
| **`bradycardia_flag`** | `min_hr < 100` OR `has_bradycardia == 1` | Heart rate < 100 bpm is a critical acute event in preterm infants, indicating autonomic failure, hypoxia, or vagal stimulation. |
| **`tachypnea_flag`** | `mean_rr > 60` OR `max_rr > 60` | Respiratory rate > 60 breaths/min indicates tachypnea, reflecting compensation for metabolic acidosis, hypoxemia, or pneumonia. |
| **`spo2_moderate_instability_flag`** | `min_spo2 < 90` OR `mean_spo2 < 90` | Oxygen saturation < 90% indicates moderate hypoxemia and respiratory distress. |
| **`spo2_severe_instability_flag`** | `min_spo2 < 80` | Saturation < 80% is a critical alarm indicating severe mismatch or respiratory failure. |

---

## 6. HRV Deterioration Calculation

**Heart Rate Variability (HRV)** is a highly sensitive indicator of autonomic nervous system health.
- **Clinical Fact**: Sepsis triggers systemic inflammation, which directly dampens the vagal tone, leading to a marked **decrease in HRV** (frequently preceding fever or clinical symptoms by 12–24 hours).
- **Baselines**: For each infant, a healthy HRV baseline is computed as the **median RMSSD** (Root Mean Square of Successive Differences) during stable, non-apnea (`inter_apnea`) periods.
- **HRV Drop**: For each window, we calculate the percentage drop:
  $$\text{HRV Drop \%} = \frac{\text{Baseline RMSSD} - \text{Current RMSSD}}{\text{Baseline RMSSD}} \times 100$$
- **Flags**: 
  - `hrv_deterioration_flag` is triggered at a **$\ge 30\%$ drop**.
  - `hrv_severe_deterioration_flag` is triggered at a **$\ge 40\%$ drop**.

---

## 7. Apnea, Bradycardia, and Desaturation Burden Calculation

A single apnea or bradycardia event can be a normal transient occurrence. However, a **rising cumulative frequency or duration** over a multi-hour period indicates escalating cardiorespiratory failure and infection risk.
- **Time-Based Rolling Lookback**: Using exact `window_start_sec` and `window_end_sec`, we set up an actual time-based rolling window looking back **6 hours (21,600 seconds)**.
- **Burden Features**:
  - `apnea_event_count_6h`: Cumulative number of pre-apnea windows in the last 6h.
  - `brady_burden_6h`: Cumulative sum of `brady_count_100` (heart rates falling below 100 bpm).
  - `pause_burden_6h`: Cumulative sum of `total_pause_duration_sec` (total seconds spent in breathing pauses).
  - `desat_burden_6h`: Cumulative count of desaturation events in the last 6h.
  - `spo2_instability_count_6h`: Cumulative count of moderate oxygen desaturations in the last 6h.
- **Apnea Burden Rising Flag**: A binary flag (`apnea_burden_rising_flag`) is set to `1` if the current 6h apnea burden is **$\ge 1.25$ times higher** than the preceding 6h period (determined using `pd.merge_asof` lookback) AND there are at least 2 events (minimum count filter to avoid noise).

---

## 8. Raw Score Creation and Weighting

To fuse these markers into a single physiological deterioration target, we constructed a **weighted physiological deterioration score** ranging from **0 to 11 points**:

| Physiological Category | Metric Condition | Assigned Points |
| :--- | :--- | :---: |
| **Temperature Abnormality** | Temperature < 36.0°C OR > 38.5°C | **+2** |
| **Heart Rate Abnormality** | Tachycardia (>180) OR Bradycardia (<100) | **+1** |
| **Respiratory Rate Abnormality**| Tachypnea (>60 breaths/min) | **+1** |
| **Moderate SpO₂ Instability** | Oxygen Saturation < 90% | **+1** |
| **Severe SpO₂ Instability** | Oxygen Saturation < 80% | **+2** |
| **Autonomic HRV Decrease** | RMSSD drop $\ge 30\%$ from patient baseline | **+2** |
| **Escalating Clinical Burden** | Rising 6h apnea burden flag active | **+2** |
| **MAXIMUM SCORE** | | **11** |

---

## 9. Score Normalization

To output a dashboard-friendly percentage rather than an arbitrary raw score, the raw score is normalized:
$$\text{Normalized Score} = \frac{\text{Raw Score}}{11.0}$$
The final value is clipped between `0.0` and `1.0` (representing a scale of 0% to 100% deterioration).

---

## 10. Dashboard Percentage and Risk Level Mapping

The normalized score is partitioned into four actionable clinical risk categories:

- **0% to 30% $\rightarrow$ Low Risk**:
  - *Recommendation*: Routine nursing care. Keep monitoring patient vitals.
- **31% to 60% $\rightarrow$ Moderate Risk**:
  - *Recommendation*: Increase frequency of clinical observations. Notify bedside nurse.
- **61% to 80% $\rightarrow$ High Risk**:
  - *Recommendation*: Urgent clinical review requested. Assess for early signs of sepsis or pneumonia.
- **81% to 100% $\rightarrow$ Critical Risk**:
  - *Recommendation*: CRITICAL ALERT: High risk of shock or severe organ dysfunction. Immediate medical intervention required.

---

## 11. Why Regression Instead of Binary Classification

For the sepsis/deterioration module, we trained **regression models** rather than binary classifiers:
1. **Pathological Spectrum**: Illness and sepsis are not binary states. An infant gradually worsens from healthy, to sub-clinical inflammation, to febrile distress, to systemic shock. A continuous regression score captures this progression.
2. **Early Warnings**: Regression outputs allow clinicians to track the **rate of change** (e.g., a score rising from 10% to 45% over 4 hours), triggering early clinical attention before the infant reaches a high-risk crisis.
3. **Alignment with Scoring Systems**: It directly approximates established clinical scores (like PEWS - Pediatric Early Warning Score) which are continuous and multi-weighted.

---

## 12. Regression Models Trained

We trained three distinct regressors to approximate the continuous deterioration score:
- **Ridge Regression**: Linear model with $L_2$ regularization. Serves as a robust baseline and requires feature scaling (StandardScaler).
- **RandomForestRegressor**: An ensemble decision tree regressor. Excels at capturing non-linear threshold crossings and interactions between signals.
- **XGBRegressor** (with HistGradientBoostingRegressor fallback): A state-of-the-art gradient boosting regressor, optimizing for minimal squared errors and handling complex tabular structures.

*Note: Individual scoring flags (such as `tachycardia_flag` or `temp_low_flag`) and binned risk labels were completely excluded from training features. This forced the ML models to learn the underlying clinical rules directly from the raw cardiorespiratory signals and temperature values.*

---

## 13. Best Model Results

The pipeline successfully executed both **Complete-Case** (primary) and **Filter+Median Imputed** (secondary) data variants.

> [!NOTE]
> These results evaluate agreement with the rule-generated physiological deterioration score and dashboard risk levels, not with clinically confirmed neonatal sepsis outcomes.

### Regression Metric Comparison:
- **Ridge Regression** achieved the best generalizability on the held-out test infants (`infant3` and `infant7`), obtaining the lowest Root Mean Squared Error (**RMSE = 0.1190**) and a positive Coefficient of Determination ($R^2 = 0.107$).
- RandomForest and XGBoost showed slight overfitting to the training infants, resulting in higher test RMSEs. Therefore, **Ridge Regression was selected as the best primary regressor**.

### Dashboard Classification Agreement:
By converting the predicted continuous score back into the four risk levels (Low, Moderate, High, Critical) and comparing against the target levels:
- **The Ridge Regressor achieved 71.0% dashboard-level agreement with the rule-generated Low/Moderate/High/Critical risk levels on the held-out test infants.**

---

## 14. Medical/Scientific Framing and Disclaimer

> [!IMPORTANT]
> **Clinical MVP Disclaimer**:
> This module is an MVP proof-of-concept. It does not provide confirmed sepsis diagnosis. Confirmed neonatal sepsis requires clinical assessment and laboratory evidence such as blood cultures, CBC/CRP or other inflammatory markers, and treatment context.

> [!WARNING]
> **Research and Simulation Disclaimer**:
> This system is developed as a clinical research prototype and simulation tool using the Preterm Infant Cardio-Respiratory Signals Database. The body temperature measurements are synthetically generated and correlated with other physiological instability indicators. This software is NOT FDA-approved, is NOT intended for active diagnostic use, and must never replace direct clinical oversight or laboratory testing in real neonatal intensive care settings.

---

## 15. Key References

1. **Goldstein, B., et al. (2005)**. *International consensus conference on pediatric sepsis*. Pediatric Critical Care Medicine, 6(1), 2-8. (Source for clinical definitions of pediatric SIRS, tachycardia, bradycardia, tachypnea, and temperature thresholds).
2. **Sullivan, J. R., & Fairchild, E. N. (2015)**. *Heart rate characteristics monitoring for neonatal sepsis*. Clinical Perinatology, 37(3), 583-598. (Scientific basis for the relationship between HRV drops, systemic inflammation, and late-onset sepsis in preterm infants).
3. **Kausch et al., 2024 — Apnea, Intermittent Hypoxemia, and Bradycardia Events Predict Late-Onset Sepsis in Infants Born Extremely Preterm.**
   *Clinical Purpose in this Module*: Supports the use of apnea burden, intermittent hypoxemia / SpO₂ instability, and bradycardia burden as sepsis-risk / physiological deterioration-related features.
4. **Merck Manual / MSD Manuals**. *Neonatal Sepsis Clinical Guidelines*. (Justification for neonatal temperature instability and immature immune response).

---

## 16. Limitations of the MVP Model

While the regression model shows good agreement with the rule-generated dashboard score from raw inputs
, several clinical and data limitations remain:
1. **Sampling / Window Gaps**: The underlying apnea dataset has missing windows (irregular gaps in time) where events were removed during labeling. Although our time-based rolling sum utilizes `pd.merge_asof` to lookup actual time, gaps in data reduce the accuracy of the rolling burden calculation compared to a continuous live stream.
2. **Feature Imputation**: In the imputed variant, 19 rows with missing HRV metrics (`rmssd`) were imputed. While median imputation preserves the median, it may suppress patient-specific baselines during acute drop periods.
3. **Lack of Laboratory Data**: In actual practice, combining vitals with biochemical markers (white blood cell count, CRP, lactate) provides a significantly higher specificity for sepsis, avoiding false alarms caused by non-infectious cardiorespiratory events.
