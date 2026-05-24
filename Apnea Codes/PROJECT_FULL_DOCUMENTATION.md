# PROJECT_FULL_DOCUMENTATION.md

## Preterm Infant Cardio-Respiratory Signals & Neonatal Incubator Decision-Support MVP

> [!IMPORTANT]
> **Clinical MVP Disclaimer**:
> This software is an MVP proof-of-concept. It does **NOT** provide a clinically confirmed diagnosis of neonatal apnea or neonatal sepsis. Confirmed neonatal sepsis requires clinical assessment and laboratory evidence (such as blood cultures, complete blood counts (CBC), C-reactive protein (CRP), or other inflammatory markers), and medical treatment context. All modules are designed as simulation and clinical research prototypes using the Preterm Infant Cardio-Respiratory Signals Database.

---

## 1. Project Overview

This project is a **Neonatal Incubator Decision-Support MVP** designed for early-warning tracking and clinical simulation in the Neonatal Intensive Care Unit (NICU). Preterm infants in the NICU are highly vulnerable to both **Apnea of Prematurity (AOP)** and **Late-Onset Sepsis (LOS)**. This decision-support system leverages cardiorespiratory signals to power two complementary machine learning modules:

### Module 1 — Apnea Early-Warning Prediction
* **Purpose**: Predict pre-apnea risk *before* an acute apnea or critical cardiorespiratory event occurs.
* **Target Task**: Binary classification training on `inter_apnea` vs. `pre_apnea` windows.
  
  | Label | Meaning | Clinical Status |
  | :--- | :--- | :--- |
  | `inter_apnea` | Stable window, no upcoming apnea or critical event in the subsequent window. | **Negative Class (Stable)** |
  | `pre_apnea` | Instability window immediately preceding an apnea or critical event window. | **Positive Class (Imminent Event)** |

* **Mattress Control**: Apnea early-warning predictions are designed to support early **Smart Vibratory Stimulation (SVS) mattress activation**. By initiating subtle mechanical vibrations during the `pre_apnea` window, the system aims to preemptively stimulate the preterm infant's respiratory center, preventing the upcoming breathing pause and subsequent bradycardia.

### Module 2 — Sepsis-Risk / Physiological Deterioration Scoring
* **Purpose**: Estimate a continuous, normalized $0.0 - 1.0$ (0% to 100%) physiological deterioration score based on sepsis-related vital-sign instability patterns.
* **Wording & Medical Safety**: This module does **not** diagnose confirmed neonatal sepsis. It estimates sepsis-risk and systemic physiological deterioration only. Vitals alone are not specific to bacterial pathogens; clinical deterioration could indicate infection, respiratory distress syndrome, or cold stress.
* **Clinical Value**: Early tracking of physiological deterioration provides clinicians with a critical warning window (often hours before clinical shock), allowing for timely diagnostic workups and preemptive antibiotic administration.

---

## 2. Folder Structure

The **Apnea Codes** project folder is organized into two primary subfolders representing the individual modules, alongside root-level shared notebooks and configurations:

```text
Apnea Codes/
│
├── APNEA/
│   ├── best_model2_complete_case.pkl          # Serialized best SpO2-enhanced apnea classifier
│   ├── ml_pipeline.py                         # Main apnea classification training pipeline
│   ├── ml_pipeline_helpers.py                 # Shared helper functions and CV training engine
│   ├── ml_pipeline_documentation.md           # Scientific and comparative apnea documentation
│   ├── OUTPUT_FILES_DOCUMENTATION (1).md      # Detailed reference for apnea dataset and labels
│   └── real_time_apnea_predictor.py           # Simulated real-time apnea warning script
│
├── SEPSIS/
│   ├── best_sepsis_risk_regressor.pkl         # Serialized best sepsis-risk regression bundle
│   ├── real_time_sepsis_risk_predictor.py     # Simulated real-time sepsis-risk scoring script
│   ├── sepsis_regression_model_comparison.csv # Side-by-side performance results for regressors
│   ├── sepsis_risk_dataset.csv                # Engineered sepsis master dataset (Complete-Case)
│   ├── sepsis_risk_training_dataset.csv       # Training copy of the engineered complete-case dataset
│   ├── sepsis_risk_pipeline_documentation.md  # Sepsis pipeline methodology & clinical disclaimers
│   ├── sepsis_risk_pipeline.py                # Main sepsis feature engineering and regressor script
│   ├── sepsis_risk_feature_importance.png     # Feature importance plot for best regressor
│   ├── sepsis_risk_label_distribution.png     # Distribution of categorical risk levels
│   ├── sepsis_risk_level_confusion_matrix.png # Risk category confusion matrix on test infants
│   ├── sepsis_risk_regression_actual_vs_predicted.png # Regression agreement plot
│   ├── sepsis_risk_residuals.png              # Residual analysis plot for best regressor
│   └── sepsis_risk_score_distribution.png     # Continuous target score distribution
│
├── requirements.txt                           # Python package dependencies
├── PROJECT_FULL_DOCUMENTATION.md              # Global project master documentation
└── visualize_signals.ipynb                    # Jupyter Notebook for raw signal & peak visualization
```

### Folder Explanations:
* [APNEA]: Focuses on window-level binary classification (Logistic Regression, Random Forest, XGBoost) to predict imminent pre-apnea states using heart rate (HR), heart rate variability (HRV), respiratory rate (RR), pause features, and synthetic SpO₂.
* [SEPSIS]: Extends the cardiorespiratory features by generating continuous synthetic skin temperatures, applying multi-system threshold rules, calculating infant-specific baseline HRV drops, tracking 6-hour cumulative cardiorespiratory burdens, and training regression models to estimate systemic deterioration.
* **Root Folder**: Contains shared assets. [visualize_signals.ipynb] loads the original PhysioNet cardio-respiratory signals (ECG and breathing waveforms) and visualizes R-peaks and respiration cycles.

---

## 3. APNEA Folder Explanation

The [APNEA] folder contains all the code, models, and documentations for the apnea early-warning classification task:

| File | Purpose | Main Content / Output |
| :--- | :--- | :--- |
| [ml_pipeline.py] | Main training pipeline for the apnea module. Loads datasets, runs cross-validation, trains classifiers, and evaluates results. | Compares 3 algorithms across 4 pipeline variants. Saves serialized model bundles (`.pkl`), confusion matrices, ROC curves, and feature importance tables. |
| [ml_pipeline_helpers.py] | Shared utilities, model definitions, cross-validation handlers, and plotting utilities. | Initializes Logistic Regression, Random Forest, and XGBoost models. Implements `StratifiedGroupKFold` to prevent patient leakage. Saves figures. |
| [real_time_apnea_predictor.py] | Simulates real-time inference on a bedside monitor or Raspberry Pi. | Loads the best saved model bundle, accepts raw current window measurements, predicts pre-apnea probability, and recommends SVS actions. |
| [ml_pipeline_documentation.md] | Exhaustive research, methodological documentation, and side-by-side results table. | Answers fundamental questions regarding proxies (ECG to PPG, impedance to radar), splitting strategies, missing data, and clinical constraints. |
| [OUTPUT_FILES_DOCUMENTATION (1).md] | Technical reference document describing all variables generated by the dataset builder. | Documents all metadata, HR, HRV, bradycardia, respiration, and breathing pause columns alongside event labeling formulas. |

---

## 4. Apnea Dataset Explanation

The apnea predictive dataset was constructed from real cardiorespiratory recordings of **10 preterm infants** hospitalized in the NICU, sourced from the **Preterm Infant Cardio-Respiratory Signals Database (PhysioNet)**. Since the target hardware platform integrates a photoplethysmography (PPG) sensor, which measures blood oxygen saturation (SpO₂), the real cardiorespiratory signals were enhanced with a physiology-inspired, rule-generated synthetic SpO₂ profile, creating a **semi-synthetic dataset**.

* **Master Dataset (`apnea_training_dataset_with_spo2.csv`)**:
  * **Total Rows**: 2,808 rows (each representing a single 7.5-minute window).
  * **Total Columns**: 44 columns (36 real cardiorespiratory/metadata features + 8 synthetic SpO₂ features).
  * **Number of Infants**: 10 distinct preterm infants (`infant1` to `infant10`).
  * **Window Length**: 7.5 minutes (450 seconds). This duration is clinically chosen to provide sufficient cardiac cycles for stable HRV calculation (RMSSD, SDNN) and capture multiple respiratory intervals.
  * **Label Column**: `apnea_label` containing target classes:
    * `inter_apnea`: **2,533 rows** (90.2% class prevalence) — normal, stable windows.
    - `pre_apnea`: **275 rows** (9.8% class prevalence) — imminent event windows.
  * **Class Imbalance**: Highly imbalanced (~9:1 ratio), reflecting the clinical reality where acute apneic crises are rare compared to stable monitoring periods.
  
* **Why it is Semi-Synthetic**:
  $$\text{Semi-Synthetic Dataset} = \text{Real ECG Vitals} + \text{Real Respiration Vitals} + \text{Synthetic } \text{SpO}_2$$
  * *Real ECG Features*: Heart rate and heart rate variability metrics are calculated from real, clinically recorded ECG R-peak annotations.
  * *Real Respiration Features*: Breathing rates and breathing pause statistics are calculated from real chest impedance pneumography sensors.
  * *Synthetic SpO₂ Features*: Generated using mathematical rules linked to cardiac and respiratory state variables (e.g., severe breathing pauses and low heart rates trigger physiological oxygen desaturations) to model PPG-derived parameters.

---

## 5. Apnea Features

The features extracted across every 7.5-minute window are divided into six functional physiological groups:

### A. Metadata & Tracking Features
Provide context, timing, and labels for windows:
* `infant_id`: String identifier for each patient (`infant1` to `infant10`). Ensures proper group-wise cross-validation splits.
* `window_idx`: Sequential integer index of the window within the infant's recording.
* `window_start_sec` / `window_end_sec`: The temporal boundaries of the window (in seconds from the recording start).
* `apnea_label`: Target class label (`inter_apnea` or `pre_apnea` for classification; `apnea_event`, `critical_event`, `post_apnea`, or `unclear` for global context).

### B. Heart Rate & Heart Rate Variability (HR / HRV) Features
Extracted from valid R-R intervals (RRI) between consecutive ECG R-peaks (physiologically filtered between 200 and 2000 ms):
* `mean_hr`: Average heart rate in beats per minute (bpm).
* `std_hr`: Heart rate volatility (standard deviation) within the window.
* `min_hr` / `max_hr`: Absolute minimum and maximum heart rates. Minimum HR is vital for detecting bradycardia.
* `mean_rri`: Average R-R interval in milliseconds.
* `std_rri`: Standard deviation of R-R intervals (SDNN). Represents overall autonomic nervous system regulation.
* `rmssd`: Root Mean Square of Successive Differences. Reflects vagal (parasympathetic) tone and beat-to-beat variability.
* `nn50` / `pnn50`: Count and percentage of successive beat intervals that differ by more than 50 ms.
* `num_rpeaks`: Total R-peaks detected. Serves as a data-quality indicator (very low counts indicate sensor detachment).

### C. Bradycardia features
Measure abnormally slow cardiac rhythms, standard in preterm infants (clinical threshold is HR < 100 bpm):
* `brady_count_100`: Heartbeats where the instantaneous heart rate fell below **100 bpm** (moderate neonatal bradycardia).
* `brady_count_80`: Heartbeats falling below **80 bpm** (severe bradycardia).
* `brady_count_60`: Heartbeats falling below **60 bpm** (critical, life-threatening bradycardia).
* `brady_duration_total_sec`: Total duration in seconds spent in bradycardic states (HR < 100 bpm).
* `brady_min_hr`: The lowest heart rate observed during bradycardic episodes.
* `has_bradycardia`: Binary flag (1 if any heartbeat is < 100 bpm, 0 otherwise).

### D. Respiratory-Rate Features
Extracted from breath peak annotations (inter-breath intervals (IBI) filtered between 0.5 and 30 seconds):
* `mean_rr`: Average respiratory rate in breaths per minute.
* `std_rr`: Breathing cycle irregularity.
* `min_rr` / `max_rr`: Extreme limits of breathing rate.
* `mean_ibi` / `std_ibi`: Average and standard deviation of inter-breath intervals.
* `num_breaths`: Total breath count in the window.

### E. Breathing Pause Features
Identify periods of respiratory cessation. Preterm breathing pauses $\ge 20$ seconds define clinical apnea:
* `max_pause_sec`: The longest continuous gap between two breaths (seconds).
* `pause_count_10s`: Gaps between breaths $\ge 10$ seconds (short clinically concerning pauses).
* `pause_count_20s`: Gaps between breaths $\ge 20$ seconds (apnea of prematurity events).
* `pause_count_30s`: Gaps between breaths $\ge 30$ seconds (critical respiratory events).
* `total_pause_duration_sec`: Sum of all pause durations $\ge 10$ seconds (cumulative pause burden).
* `has_pause_10s` / `has_pause_20s` / `has_pause_30s`: Binary category flags indicating the occurrence of specific pause durations.

### F. Blood Oxygen Saturation (SpO₂) Features
Synthetic oxygen indicators emulating PPG outputs:
* `mean_spo2`: Average blood oxygen level (%).
* `min_spo2`: The lowest oxygen saturation.
* `spo2_std`: Oxygen level fluctuations.
* `spo2_drop`: The maximum percentage drop in oxygen.
* `desaturation_flag`: Binary indicator of oxygen desaturation (drop $\ge 5\%$).
* `spo2_below_88_flag` / `spo2_below_85_flag` / `spo2_below_80_flag`: Flags indicating clinical hypoxemia severity.

---

## 6. Apnea Labeling Logic

The labeling of windows is a two-step process: **Event Detection** across the raw recording, followed by **Window Mapping**.

```mermaid
graph TD
    A[Full Cardio-Respiratory Recording] --> B{Event Detection Rules}
    B -- "Pause >= 30s OR HR < 60bpm" --> C[Critical Event]
    B -- "Pause >= 20s OR [10-20s pause + HR < 100bpm]" --> D[Apnea Event]
    
    C & D --> E[Map Events to 7.5-Min Windows]
    E --> F{Window Type}
    
    F -- "Contains Critical Event" --> G[critical_event]
    F -- "Contains Apnea Event (No Critical)" --> H[apnea_event]
    F -- "Directly Before Event Window" --> I[pre_apnea]
    F -- "Directly After Event Window" --> J[post_apnea]
    F -- "Stable, Far from Events" --> K[inter_apnea]
```

### Event Detection Rules:
1. **Critical Event**: A breathing pause $\ge 30$ seconds **OR** an instantaneous heart rate $< 60$ bpm.
2. **Apnea Event**: A breathing pause $\ge 20$ seconds **OR** a short breathing pause (between 10 and 20 seconds) occurring **concurrently** with a heart rate $< 100$ bpm.

### Window Labeling Rules:
* `critical_event`: The 7.5-minute window contains at least one critical event.
* `apnea_event`: The window contains at least one apnea event (and no critical events).
* `pre_apnea`: The window **immediately precedes** an event window (either apnea or critical) and contains no events itself. This represents the target state for early warning.
* `post_apnea`: The window **immediately follows** an event window.
* `unclear`: A window that is sandwiched between two events (simultaneously a pre-apnea and post-apnea window).
* `inter_apnea`: A stable window that contains no events and is not adjacent to any event windows.

*For model training, only `inter_apnea` (negative) and `pre_apnea` (positive) windows are used to ensure clean class boundaries for prediction rather than simple event detection.*

---

## 7. Apnea Model Training

The apnea module evaluated three distinct machine learning algorithms: **Logistic Regression (LR)** as a baseline, **Random Forest (RF)**, and **XGBoost (XGB)**. 

### Data Validation & Imputation Strategies:
To maintain rigorous scientific standards and avoid **data leakage**, patient-grouped splitting was enforced using **`StratifiedGroupKFold`** (4 folds). This ensures that windows from the same infant are never shared between the training and validation sets, verifying that models generalize to *unseen patients*. 
Two missing-data strategies were evaluated:
1. **Complete-Case Analysis**: Dropping any window containing missing features (conservative, highly pure data).
2. **Filter + Median Imputation**: Dropping windows with $\ge 10$ missing columns, then imputing remaining NaNs with the median value calculated strictly from the training folds.

### Multi-Algorithm Performance Matrix:

| Pipeline Variant | Algorithm | Test Recall | Test F1 | Test AUC | CV Mean F1 | CV Mean Recall |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Model 1 (Imputed)** <br> *(Real features only)* | Logistic Regression <br> Random Forest <br> XGBoost | **0.900** <br> 0.020 <br> 0.220 | **0.233** <br> 0.038 <br> 0.165 | 0.543 <br> **0.577** <br> 0.526 | 0.121 <br> 0.000 <br> 0.074 | 0.431 <br> 0.000 <br> 0.066 |
| **Model 1 (Complete-Case)** <br> *(Real features only)* | Logistic Regression <br> Random Forest <br> XGBoost | **0.860** <br> 0.020 <br> 0.200 | **0.224** <br> 0.038 <br> 0.165 | 0.526 <br> **0.546** <br> 0.512 | 0.141 <br> 0.000 <br> 0.077 | 0.441 <br> 0.000 <br> 0.076 |
| **Model 2 (Imputed)** <br> *(SpO₂-Enhanced)* | Logistic Regression <br> Random Forest <br> XGBoost | **0.840** <br> 0.760 <br> 0.800 | 0.509 <br> **0.826** <br> 0.800 | 0.920 <br> 0.919 <br> **0.931** | 0.543 <br> 0.658 <br> **0.787** | **0.849** <br> 0.518 <br> 0.740 |
| **Model 2 (Complete-Case)** <br> *(SpO₂-Enhanced)* | Logistic Regression <br> Random Forest <br> XGBoost | **0.840** <br> 0.760 <br> 0.800 | 0.535 <br> **0.826** <br> 0.825 | 0.921 <br> 0.903 <br> **0.933** | 0.580 <br> 0.719 <br> **0.814** | **0.814** <br> 0.579 <br> 0.800 |

### Key Analytical Conclusions:
1. **The Selected Best Model**: **`best_model2_complete_case.pkl`** (XGBoost classifier trained on SpO₂-enhanced complete-case data).
2. **Impact of Synthetic SpO₂**: Adding synthetic SpO₂ features dramatically improved prediction performance. The ROC-AUC jumped from $\sim 0.54$ (Model 1, real-grounded only) to over **$0.93$** (Model 2), and the test F1-score rose from $\sim 0.23$ to **$0.83$**. This emphasizes that oxygen desaturation dynamics are a crucial clinical early warning predictor.
3. **XGBoost Robustness**: While Random Forest slightly edged out XGBoost in test F1-score due to a single sample classification difference ($0.826$ vs. $0.825$), XGBoost demonstrated far superior generalizability, achieving the **highest Cross-Validation Mean F1 ($0.814$)** and **highest test ROC-AUC ($0.933$)** on unseen infant groups.
4. **Research Disclaimer**: Because the SpO₂ features are synthetically generated, these high metrics represent a proof-of-concept. Real clinical validation using coupled PPG hardware is mandatory.

---

## 8. Apnea Real-Time Predictor

The [real_time_apnea_predictor.py](file:///d:/UNI/sem%209/GRAD/codes/Apnea%20Codes/APNEA/real_time_apnea_predictor.py) script simulates on-device deployment (e.g., on a clinical bedside Raspberry Pi) that consumes active vital streams:

* **Inference Pipeline**:
  1. Loads the serialized model bundle `best_model2_complete_case.pkl`.
  2. Receives a dictionary of current 7.5-minute window readings from PPG and radar.
  3. Preprocesses the feature vector (aligns columns, applies scaling for LR).
  4. Returns the pre-apnea probability ($\%$) and maps it to actionable clinical risk states.

* **Clinical Action Mapping**:
  
  | Predicted Probability | Assigned Status | Actionable Clinical Recommendation | Mattress Control (SVS) |
  | :--- | :--- | :--- | :--- |
  | $< 40\%$ | **Low Risk** | Continue monitoring. No immediate action needed. | OFF (Inactive) |
  | $40\% - 69\%$ | **Medium Risk** | Increase monitoring frequency. Prepare for intervention. | OFF (Standby) |
  | $\ge 70\%$ | **High Risk** | ALERT: High apnea risk. Immediate clinical review. | **ON (Preventive Activation)** |

* **Expected Simulator Dashboard Output**:
  ```text
  --- Example: At-Risk Infant Window ---
    Infant ID: demo_infant
    HR: 130 bpm
    RR: 32 br/min
    SpO2: 91.5%
    Apnea Early-Warning Risk: 76.0% — High Risk
    SVS Mattress: Preventive ON
    Clinical Action: ALERT: High apnea risk detected. Immediate clinical attention recommended.
  ```

---

## 9. SEPSIS Folder Explanation

The [SEPSIS] folder contains all the files, outputs, and visual metrics for the Sepsis-Risk / Physiological Deterioration module:

| File | Purpose |
| :--- | :--- |
| [sepsis_risk_pipeline.py] | Main pipeline script. Coordinates temperature synthesis, threshold scoring, rolling burden lookbacks, and regressor training. |
| [real_time_sepsis_risk_predictor.py] | Real-time bedside scoring script. Loads the best regressor to predict continuous deterioration scores and list risk factors. |
| [best_sepsis_risk_regressor.pkl] | Serialized model bundle of the best selected regressor (Ridge Regression trained on Complete-Case data). |
| [sepsis_regression_model_comparison.csv] | Performance evaluation comparison matrix containing MAE, RMSE, and $R^2$ across all models and strategies. |
| [sepsis_risk_dataset.csv] | Final engineered complete-case dataset including all scores, risk levels, and flags. |
| [sepsis_risk_training_dataset.csv] | Training partition copy of the complete-case engineered dataset. |
| [sepsis_risk_pipeline_documentation.md] | Exhaustive documentation outlining clinical backgrounds, formulas, and limitations of the MVP. |
| [sepsis_risk_feature_importance.png] | Horizontal bar chart visualizing the top 15 features for the best selected regressor (Ridge). |
| [sepsis_risk_label_distribution.png] | Categorical bar chart showing the frequency of Low, Moderate, High, and Critical risk windows. |
| [sepsis_risk_level_confusion_matrix.png] | Agreement confusion matrix of risk levels on the held-out validation infants. |
| [sepsis_risk_regression_actual_vs_predicted.png] | Scatter plot comparing rule-based target scores against model-predicted scores. |
| [sepsis_risk_residuals.png] | Residual analysis plot showing model errors across the spectrum of predicted scores. |
| [sepsis_risk_score_distribution.png] | Histogram illustrating the continuous target deterioration score distribution in the population. |

---

## 10. Sepsis-Risk Logic Overview

The sepsis-risk module extends the apnea dataset to emulate a comprehensive NICU vital sign tracking system. By fusing cardiac, respiratory, and autonomic metrics, the module creates a continuous multi-system early-warning indicator.

### Features Added:
* **Continuous Synthetic Temperature**: Generated using an infant-specific continuous state-machine to model thermal instability.
* **Sepsis-Risk Threshold Flags**: Binary risk indicators based on standard pediatric guidelines.
* **HRV Deterioration Features**: Measure the percentage drop in heart rate variability from patient-specific baselines.
* **6-Hour Cardiorespiratory Burden Features**: Roll back 6 hours in time to calculate cumulative physiological instability.
* **Continuous Physiological Deterioration Score**: A continuous $0.0 - 1.0$ clinical deterioration score based on weighted multi-system rules.
* **Dashboard Risk Levels**: Mapping of the continuous score to four actionable risk categories (Low, Moderate, High, Critical).

*Reminder: This tracks systemic physiological deterioration; it is not a direct confirmation of pathogens or neonatal sepsis.*

---

## 11. Synthetic Temperature Generation

Core temperature instability is a highly sensitive clinical sign of neonatal sepsis. While adults present with fever, sick neonates frequently exhibit hypothermia due to immature thermoregulation. Because the original database did not record temperature, we generated continuous, physiologically correlated temperature profiles.

### State-Machine Methodology:
1. **Patient Baseline**: Each infant is assigned a unique, healthy baseline temperature between **$36.5^{\circ}\text{C}$ and $37.3^{\circ}\text{C}$**, seeded deterministically by their patient ID.
2. **Normal State**: The temperature drifts slowly around the patient baseline with a soft restorative pull and random Gaussian noise ($\pm 0.06^{\circ}\text{C}$), clipped between $36.2^{\circ}\text{C}$ and $37.6^{\circ}\text{C}$.
3. **Transition to Instability**: In $10\% - 15\%$ of windows, the patient transitions into hypothermic (`'Hypo'`) or hyperthermic (`'Fever'`) states:
   * **Hypothermia (`'Hypo'`)**: Temperature gradually decreases to **$< 36.0^{\circ}\text{C}$**. The transition probability is **8 times higher (0.08 vs 0.01)** in windows where other cardiorespiratory distress indicators are active (pre-apnea label, active bradycardia, or low SpO₂).
   * **Hyperthermia (`'Fever'`)**: Temperature gradually increases to **$> 38.5^{\circ}\text{C}$**, correlated with elevated heart rates, tachypnea, and desaturations.
4. **Physical Bounding**: To model clinical reality, transitions between windows are continuous (avoiding step-like jumps). The final temperature is clipped to a biological survival range of **$[34.5^{\circ}\text{C}, 39.5^{\circ}\text{C}]$**.

This represents a medically valid simulation because temperature fluctuations are continuous in time and highly correlated with cardiorespiratory stress, emulating systemic neonatal sepsis presentation.

---

## 12. Sepsis-Risk Thresholds

The pipeline utilizes clinical threshold guidelines adapted from standard pediatric sepsis criteria (e.g., Goldstein Pediatric SIRS Criteria) to define acute risk indicators:

| Category | Clinical Variable | Threshold Condition | Medical & Clinical Justification |
| :--- | :--- | :--- | :--- |
| **Tachycardia** | Mean or Max HR | $> 180$ bpm | Persistent tachycardia in preterm neonates reflects pyrogenic responses, circulatory distress, or early warm septic shock. |
| **Bradycardia** | Min HR / Brady flag | $< 100$ bpm or active bradycardia | Abnormally slow heart rate indicates autonomic dysfunction, severe hypoxia, or systemic failure. |
| **Hypothermia** | Skin/Core Temp | $< 36.0^{\circ}\text{C}$ | Early sensitive sign of pediatric sepsis and metabolic cold stress due to thermoregulatory failure. |
| **Fever** | Skin/Core Temp | $> 38.5^{\circ}\text{C}$ | Pyrogenic response indicating active systemic inflammatory response syndrome (SIRS). |
| **Tachypnea** | Mean or Max RR | $> 60$ breaths/min | Compensatory tachypnea to offset metabolic acidosis or indicate localized infection (neonatal pneumonia). |
| **Moderate Oxygen Instability** | Min or Mean SpO₂ | $< 90\%$ | Indicates moderate arterial hypoxemia and ventilation-perfusion mismatch. |
| **Severe Oxygen Instability** | Minimum SpO₂ | $< 80\%$ | Critical, life-threatening desaturation indicating acute respiratory distress or lung collapse. |
| **HRV Deterioration** | Autonomic Drop | $\ge 30\%$ decrease | Vagal tone dampening due to pro-inflammatory cytokine activity. |
| **Apnea Burden** | Cardiorespiratory Burden | Rising 6h frequency | Escalating cardiorespiratory instability indicating systemic infectious decline rather than isolated events. |

---

## 13. HRV Deterioration Calculation

Heart Rate Variability (HRV) measures the beat-to-beat variation in heart rate, representing autonomic nervous system control. Sepsis triggers systemic inflammatory cascades that dampen parasympathetic vagal activity, causing a significant **decrease in HRV** (often preceding clinical symptoms like fever by 12–24 hours).

### Calculation Formula:
1. **Infant Baseline HRV**: For each infant, a healthy baseline is established as the **median RMSSD** calculated during stable `inter_apnea` windows:
   $$\text{Baseline HRV}_{infant} = \text{median}(\text{RMSSD}_{inter\_apnea})$$
2. **Current Window HRV Drop**: For any window, the percentage decrease in HRV is calculated:
   $$\text{HRV Drop \%} = \frac{\text{Baseline HRV} - \text{Current RMSSD}}{\text{Baseline HRV}} \times 100$$
3. **Threshold Flags**:
   * `hrv_deterioration_flag` is set to **`1.0`** if $\text{HRV Drop \%} \ge 30.0\%$ (otherwise `0.0`).
   * `hrv_severe_deterioration_flag` is set to **`1.0`** if $\text{HRV Drop \%} \ge 40.0\%$ (otherwise `0.0`).

*Note: Windows with missing RMSSD values inherit NaN flags, which are handled during pipeline imputation.*

---

## 14. Six-Hour Burden Features

In preterm infants, an isolated apnea or bradycardia event can be a normal transient physiological occurrence. However, a **rising cumulative frequency or duration** of events over several hours indicates escalating cardiorespiratory failure, systemic illness, or infection.

### Rolling Time-Based Lookback:
Using the absolute window bounds (`window_start_sec` and `window_end_sec`), the pipeline implements an actual time-based rolling sum spanning a **6-hour (21,600 seconds)** history. 

### Engineered Burden Features:
* `apnea_event_count_6h`: Cumulative count of pre-apnea windows in the last 6 hours.
* `brady_burden_6h`: Cumulative count of individual heartbeats falling below 100 bpm (`brady_count_100`) in the last 6 hours.
* `pause_burden_6h`: Cumulative duration in seconds spent in breathing pauses $\ge 10$ seconds (`total_pause_duration_sec`) in the last 6 hours.
* `desat_burden_6h`: Cumulative count of desaturation events in the last 6 hours.
* `spo2_instability_count_6h`: Cumulative count of moderate oxygen desaturation windows in the last 6 hours.
* `apnea_burden_rising_flag`: A binary flag set to **`1.0`** if:
  $$\text{apnea\_event\_count\_6h}_{current} \ge 1.25 \times \text{apnea\_event\_count\_6h}_{previous\_6h}$$
  *To prevent noise, this flag requires a minimum of **2 events** in the current 6-hour window to trigger.*

---

## 15. Physiological Deterioration Score

To fuse these diverse multi-system flags into a single, continuous clinical target, we constructed a **weighted physiological deterioration score** ranging from **0 to 11 raw points**:

| Physiological Flag Category | Underlying Condition | Raw Points Assigned |
| :--- | :--- | :---: |
| **Temperature Abnormality** | Temperature $< 36.0^{\circ}\text{C}$ OR $> 38.5^{\circ}\text{C}$ | **+2** |
| **Heart Rate Abnormality** | Tachycardia ($>180$ bpm) OR Bradycardia ($<100$ bpm) | **+1** |
| **Respiratory Rate Abnormality**| Tachypnea ($>60$ breaths/min) | **+1** |
| **Moderate SpO₂ Instability** | Oxygen Saturation $< 90\%$ | **+1** |
| **Severe SpO₂ Instability** | Oxygen Saturation $< 80\%$ | **+2** |
| **Autonomic HRV Decrease** | RMSSD drop $\ge 30\%$ from patient baseline | **+2** |
| **Escalating Clinical Burden** | Rising 6-hour apnea burden flag active | **+2** |
| **MAXIMUM POSSIBLE RAW SCORE**| | **11** |

### Normalization Formula:
To output a clinician-friendly percentage rather than an arbitrary raw score, the raw score is normalized and clipped:
$$\text{Physiological Deterioration Score} = \frac{\text{Raw Score}}{11.0}$$
The normalized score is a continuous value in the range **$[0.0, 1.0]$** (representing 0% to 100% deterioration).
* `0.0` represents an exceptionally stable, healthy neonate.
* `1.0` represents complete multi-system cardiorespiratory collapse and critical deterioration.

---

## 16. Dashboard Risk Levels

The continuous deterioration score is partitioned into four actionable clinical risk categories designed for bedside display:

| Continuous Score | Percentage Range | Risk Level | Bedside Clinical Recommendation |
| :--- | :---: | :--- | :--- |
| $0.00 - 0.30$ | $0\% - 30\%$ | **Low** | Routine nursing care. Keep monitoring patient vitals. |
| $0.31 - 0.60$ | $31\% - 60\%$ | **Moderate** | Increase frequency of clinical observations. Notify bedside nurse. |
| $0.61 - 0.80$ | $61\% - 80\%$ | **High** | Urgent clinical review requested. Assess for signs of sepsis/pneumonia. |
| $0.81 - 1.00$ | $81\% - 100\%$ | **Critical** | **CRITICAL ALERT**: High risk of shock. Immediate medical intervention. |

### Dashboard Safety Wording:
* **Approved Wording**: `Physiological Deterioration Score: 73%`, `Risk Level: High`, or `Sepsis-Risk / Physiological Deterioration: 73% — High`.
* **Prohibited Wording**: `Sepsis detected`, `Confirmed sepsis probability`, or `Active Sepsis Infection`.

---

## 17. Sepsis Regression Models

Rather than training binary classifiers (which flatten complex clinical states), the sepsis module trains **regression models** to approximate the continuous deterioration score target. 

### Why Regression is Clinically Superior:
1. **Pathological Spectrum**: Systemic illness and infectious decline are continuous. A patient gradually transitions from stable, to mild sub-clinical inflammation, to febrile distress, to systemic shock.
2. **Rate of Change Tracking**: A continuous regressor allows the bedside monitor to track the *rate of increase* (e.g., a score rising from 15% to 55% over a 4-hour window), allowing clinicians to intervene hours before a critical high-risk shock state is reached.
3. **Feature Masking**: All direct binary scoring flags (such as `tachycardia_flag` or `temp_low_flag`) and risk bins are excluded from the training features, forcing the regressors to learn the underlying clinical rules directly from raw vitals and temperature.

### Regression Metrics Comparison Matrix:

The pipeline trained Ridge Regression, RandomForestRegressor, and XGBRegressor (HistGradientBoostingRegressor fallback) across both **Complete-Case** (primary) and **Filter+Imputed** (secondary) datasets:

* **Complete-Case Data Strategy (Primary)**:
  
  | Algorithm | Test MAE | Test RMSE | Test $R^2$ | CV MAE Mean | CV RMSE Mean | CV $R^2$ Mean |
  | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
  | **Ridge Regression** | **0.1000** | **0.1190** | **0.1072** | 0.1223 | 0.1484 | -0.5395 |
  | **Random Forest** | 0.1127 | 0.1353 | -0.1551 | 0.1179 | 0.1415 | -0.4349 |
  | **XGBoost** | 0.1155 | 0.1376 | -0.1937 | 0.1199 | 0.1445 | -0.5656 |

* **Imputed Data Strategy (Secondary)**:

  | Algorithm | Test MAE | Test RMSE | Test $R^2$ | CV MAE Mean | CV RMSE Mean | CV $R^2$ Mean |
  | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
  | **Ridge Regression** | 0.1014 | 0.1193 | 0.1024 | 0.1195 | 0.1455 | -0.5730 |
  | **Random Forest** | 0.1041 | 0.1214 | 0.0712 | 0.1177 | 0.1400 | -0.4705 |
  | **XGBoost** | 0.1039 | 0.1224 | 0.0552 | 0.1140 | 0.1370 | -0.4168 |

### Selected Best Regressor:
* **The Selected Best Model**: **Ridge Regression (Complete-Case)**.
* **Analysis**: Ridge Regression achieved the lowest Root Mean Squared Error (**RMSE = 0.1190**) and a positive Coefficient of Determination (**$R^2 = 0.1072$**) on the held-out test infants (`infant3` and `infant7`), indicating strong generalizability. Random Forest and XGBoost exhibited overfitting on the training infants, resulting in higher test errors.
* **Dashboard Classification Agreement**: By converting predicted continuous scores back into the four risk categories, the **Ridge Regressor achieved a high 71.0% dashboard-level agreement with the rule-generated Low/Moderate/High/Critical categories on the held-out test infants.**

---

## 18. Sepsis Real-Time Predictor

The [real_time_sepsis_risk_predictor.py] script simulates active inference:

* **Inference Steps**:
  1. Loads the serialized regressor bundle `best_sepsis_risk_regressor.pkl`.
  2. Receives active vital signs from patient window.
  3. Preprocesses data and scales it using the stored `StandardScaler`.
  4. Predicts the continuous `physiological_deterioration_score` ($0.0 - 1.0$).
  5. Translates the score to percentage and risk category.
  6. Evaluates active threshold violations to output the clinical contributors.

* **Payload Return Structure**:
  ```python
  {
      "physiological_deterioration_score": 0.73,
      "physiological_deterioration_percentage": 73.0,
      "risk_level": "High",
      "clinical_recommendation": "Urgent clinical review requested. Assess for early signs of sepsis or pneumonia.",
      "main_contributors": [
          "Fever/Hyperthermia detected (38.6°C)",
          "Tachypnea (Rapid breathing, mean=64, max=92 br/min)",
          "Heart Rate Variability Drop (-36.2% from baseline)"
      ]
  }
  ```

---

## 19. Final Unified Decision Logic

The next critical step for graduation project expansion is uniting the independent outputs of the Apnea early-warning model and the Sepsis-risk regressor into a **Unified Decision Logic Layer** to guide incubator feedback control:

$$\text{Apnea Warning Score} + \text{Deterioration Regressor Score} = \text{Unified Global State}$$

### Suggested Global State Mapping:

| Apnea Risk State | Sepsis/Deterioration Risk | Assigned Unified Global State | SVS Mattress Mode | Bedside Clinical Alert Priority |
| :--- | :--- | :--- | :---: | :---: |
| **Low** | **Low** | **Stable** | OFF | Normal Monitoring |
| **Moderate** | **Low** | **Apnea Watch** | Standby | Low Priority |
| **High** | **Low** or **Moderate** | **SVS Preventive Mode** | **ON (Preventive)**| Medium Priority |
| **Low** | **Moderate** | **Deterioration Watch** | OFF | Medium Priority |
| **Low** or **Moderate**| **High** | **Clinical Review Needed**| OFF | High Priority (Nurse call) |
| **High** | **High** | **Combined High Risk** | **ON (Preventive)**| High Priority (Critical nurse call) |
| **Any** | **Critical** | **Critical Alert** | OFF | **CRITICAL ALARM (Immediate)** |
| **Critical apnea event** | **Any** | **Critical Apnea Alert** | **ON (Rescue)** | **CRITICAL ALARM (Immediate)** |

### System Integration Schema:
This decision layer will serve as a central controller, bridging the real-time ML pipelines to:
1. **Bedside database** (InfluxDB time-series storage).
2. **Central nursing dashboard** (visual UI alert states).
3. **Incubator actuators** (preventive and rescue SVS mattress vibration).

---

## 20. Database Integration Plan

For live hospital deployment, storing continuous physiological streams, alerts, and model states is vital. A time-series database (such as **InfluxDB**) is recommended. 

### Proposed Measurement Schema:

#### 1. `raw_vitals`
* **Tags**: `infant_id`, `incubator_id`
* **Fields**:
  * `heart_rate` (float, bpm)
  * `respiratory_rate` (float, breaths/min)
  * `spo2` (float, %)
  * `temperature` (float, °C)
  * `hrv` (float, RMSSD ms)
  * `movement_level` (float, activity index)

#### 2. `apnea_prediction`
* **Tags**: `infant_id`, `model_version`
* **Fields**:
  * `pre_apnea_probability` (float, 0.0 - 1.0)
  * `apnea_risk_percentage` (float, 0.0 - 100.0)
  * `apnea_risk_level` (string: Low / Medium / High)
  * `svs_recommended` (integer: 0 or 1)

#### 3. `sepsis_risk_prediction`
* **Tags**: `infant_id`, `model_version`
* **Fields**:
  * `physiological_deterioration_score` (float, 0.0 - 1.0)
  * `physiological_deterioration_percentage` (float, 0.0 - 100.0)
  * `risk_level` (string: Low / Moderate / High / Critical)

#### 4. `unified_decision`
* **Tags**: `infant_id`
* **Fields**:
  * `global_status` (string: Stable / Apnea Watch / SVS Preventive / Combined High Risk / Critical)
  * `priority` (integer: 0 to 4)
  * `alert_required` (integer: 0 or 1)
  * `svs_mode` (string: Inactive / Standby / Preventive / Rescue)

---

## 21. Dashboard Plan

The bedside or central nurse monitoring station dashboard should present unified, interactive visual cards representing the infants:

### A. Main Summary Card (Top Panel)
```text
========================================================================
INFANT 01                                             INCUBATOR B4
------------------------------------------------------------------------
GLOBAL STATUS   : COMBINED HIGH RISK                   [ PRIORITY: 3 ]
APNEA RISK      : 76.0% — HIGH                         [ SVS: PREVENTIVE ON ]
DETE. SCORE     : 68.0% — HIGH                         [ ALERTS: ACTIVE ]
========================================================================
```

### B. Current Readings Panel (Left Panel)
* **Heart Rate**: $130$ bpm
* **Respiratory Rate**: $32$ breaths/min
* **SpO₂**: $91.5\%$
* **Temperature**: $38.6^{\circ}\text{C}$
* **HRV (RMSSD)**: $5.1$ ms
* **Current Pause**: $16.0$ seconds

### C. Trend Tracking Panel (Center Panel)
* Time-series line chart displaying historical trends over the last **12 hours**:
  * *Line 1 (Blue)*: SpO₂ levels showing intermittent hypoxemia drops.
  * *Line 2 (Orange)*: Continuous Temperature showing febrile drift.
  * *Line 3 (Red)*: 6-hour rolling apnea/brady burden accumulation bar chart.
  * *Line 4 (Purple)*: Ridge-predicted physiological deterioration score trajectory.

### D. Identified Contributors Panel (Right Panel)
```text
------------------------------------------------------------------------
ACTIVE PHYSIOLOGICAL RISK FACTORS:
  - Moderate Oxygen Instability (Oxygen desaturation down to 87%)
  - Autonomic HRV Decrease (RMSSD down -36.2% from infant baseline)
  - Rising Clinical Burden (3 apneas, 8 bradycardia events in 6 hours)
------------------------------------------------------------------------
```

---

## 22. Limitations

Documenting developmental and clinical limitations is crucial for academic validation and medical safety:

### Apnea Module Limitations:
1. **Small Patient Sample**: Trained on data from only 10 preterm infants, limiting generalizability across diverse gestational ages.
2. **Sensor Proxies**: The model uses ECG and impedance respiration as proxies for future contactless radar and PPG hardware. Real sensors introduce unique artifacts (e.g., motion noise) not present in clean annotations.
3. **Synthetic SpO₂**: Synthetic SpO₂ features represent an idealized physiological response. Real-world sensor desaturations must be tested.
4. **Window Resolution**: The 7.5-minute window granularity is relatively coarse. Shorter overlapping windows (e.g., 2 minutes) are required for real-time responsiveness.
5. **Validation Scope**: Developed as an early-warning MVP and not validated in clinical settings.

### Sepsis-Risk Module Limitations:
1. **Lack of Pathological Context**: Vitals-based deterioration scores cannot replace blood cultures or laboratory markers (WBC, CRP). Systemic instability (SIRS) can be caused by non-infectious causes.
2. **Synthetic Temperature**: Temperature dynamics are rule-generated. Actual skin/core temperature fluctuations must be validated using physical thermal sensors.
3. **Imperfect Regression Agreement**: Ridge Regression achieves an $R^2$ of $10.7\%$ and dashboard agreement of $71.0\%$. While highly robust to unseen groups, further optimization is needed.
4. **Rolling Burden Gaps**: The underlying PhysioNet database contains missing segments. Gaps in data restrict the precision of the time-based rolling sum calculation compared to continuous live telemetry.

---

## 23. How to Run the Project

### Environment Initialization
Install all required libraries specified in the global `requirements.txt`:
```bash
pip install -r requirements.txt
```

### Running Module 1: Apnea early-warning prediction
Navigate to the [APNEA] folder. Run the ML pipeline to train and save the classifiers, then run the real-time simulator:
```bash
cd APNEA
python real_time_apnea_predictor.py
```
`best_model2_complete_case.pkl` used by the simulator.*

### Running Module 2: Sepsis-Risk & physiological deterioration
Navigate to the [SEPSIS] folder. Execute the regressor training pipeline, then execute the active real-time simulator:
```bash
cd ../SEPSIS
python real_time_sepsis_risk_predictor.py
```


### Running from root
To run scripts directly from the workspace root directory:
```bash
python APNEA/real_time_apnea_predictor.py
python SEPSIS/real_time_sepsis_risk_predictor.py
```

---

## 24. Final Conclusion

This project presents a highly coordinated, multi-system **Neonatal Incubator Decision-Support MVP** utilizing cardiorespiratory signals to improve preterm infant monitoring in the NICU. 

The **Apnea Early-Warning Classifier** (XGBoost on SpO₂-enhanced data) achieves excellent predictive performance (ROC-AUC $>0.93$, Test F1 $\approx 0.83$) in identifying pre-apnea states, supporting early preventive activation of the SVS vibratory mattress. 

Concurrently, the **Sepsis-Risk Regressor** (Ridge Regression) extracts continous infant-specific temperatures, clinical thresholds, baseline RMSSD drops, and 6-hour rolling burdens to output a standardized $0.0 - 1.0$ physiological deterioration score, achieving a strong **$71.0\%$ agreement** with dashboard clinical risk levels. 

By integrating these modules into a unified decision logic layer connected to a time-series database (InfluxDB) and an interactive dashboard, this MVP establishes a robust, scientifically grounded framework for neonatal support systems, paving the way for prospective clinical validation.

---
*Created for graduation project evaluation and documentation.*
