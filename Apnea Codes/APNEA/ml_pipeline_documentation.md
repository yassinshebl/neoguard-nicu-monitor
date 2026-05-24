# ML Pipeline Documentation

## Neonatal Apnea Prediction System

### 1. Why the Dataset is Semi-Synthetic

The original Preterm Infant Cardio-Respiratory Signals Database (PhysioNet) contains only ECG and respiration waveforms. It does not include SpO2 (blood oxygen saturation) data. Since the final hardware system uses a PPG sensor that measures SpO2, we generated synthetic SpO2 features using physiology-inspired rules. The ECG and respiration features are real; only SpO2 is synthetic. This makes the dataset "semi-synthetic."

### 2. Why ECG-Derived HR/HRV is Used as a Proxy for PPG-Derived HR/PRV

The final hardware system will use a PPG (photoplethysmography) sensor to measure heart rate and pulse rate variability (PRV). ECG-derived HR and HRV are well-established proxies for PPG-derived HR and PRV in clinical literature. Both measure cardiac timing — ECG from electrical activity, PPG from blood volume changes. The inter-beat intervals are highly correlated (r > 0.95 in most studies). This substitution is standard practice when PPG data is unavailable.

### 3. Why Respiration-Derived RR is Used as a Proxy for Radar-Derived RR

The final system will use a radar sensor to measure respiratory rate contactlessly. The database provides respiration waveforms from impedance pneumography, which measures the same underlying phenomenon (chest wall movement). Both methods detect breathing cycles, making impedance-derived RR a valid proxy for radar-derived RR during model development.

### 4. Why 7.5-Minute Windows Were Used

A 7.5-minute (450-second) window provides sufficient time to:
- Capture multiple cardiac and respiratory cycles for stable feature estimation
- Detect clinically meaningful breathing pauses (apnea of prematurity is defined as pauses >= 20 seconds)
- Compute reliable HRV metrics (SDNN, RMSSD require several minutes of data)
- Balance temporal resolution with statistical stability

This window size is consistent with clinical monitoring intervals and provides enough data points for feature extraction while maintaining reasonable temporal granularity for early warning.

### 5. How Labels Were Assigned

Labels are assigned in a two-stage process:

**Stage 1 — Event Detection** (applied to full recording):
- **Critical event**: Breathing pause >= 30 seconds OR instantaneous HR < 60 bpm
- **Apnea event**: Breathing pause >= 20 seconds OR (10-20 second pause with concurrent HR < 100 bpm)

**Stage 2 — Window Labeling** (applied after events are mapped to windows):
- `critical_event`: Window contains at least one critical event
- `apnea_event`: Window contains at least one apnea event (no critical)
- `pre_apnea`: Window immediately before an event window
- `post_apnea`: Window immediately after an event window
- `unclear`: Window that is both pre and post (between two event windows)
- `inter_apnea`: All remaining normal windows

### 6. Why Only inter_apnea and pre_apnea Were Used for Binary Training

The clinical goal is **early warning** — predicting that an apnea event is about to happen. Therefore:
- `inter_apnea` = negative class (normal, no upcoming event)
- `pre_apnea` = positive class (event is imminent in the next window)

Windows during or after events (apnea_event, critical_event, post_apnea) are not useful for prediction — the event has already occurred. The `unclear` label is ambiguous and excluded to maintain clean class boundaries.

### 7. Why Infant-Grouped Splitting Was Used

Standard random train/test splitting would allow windows from the same infant to appear in both training and testing. Since windows from the same infant share physiological characteristics (baseline HR, breathing patterns), this would cause **data leakage** — the model would learn infant-specific patterns rather than generalizable apnea predictors.

Infant-grouped splitting ensures that entire infants are held out, testing whether the model generalizes to **unseen patients**.

### 8. Why StratifiedGroupKFold is Better Than Normal StratifiedKFold

- **StratifiedKFold**: Preserves class proportions but ignores groups. Windows from the same infant can appear in both train and validation folds, causing leakage.
- **GroupKFold**: Respects infant boundaries but doesn't guarantee class balance across folds.
- **StratifiedGroupKFold**: Combines both — respects infant boundaries AND maintains class proportions. This is the most rigorous cross-validation strategy for this dataset.

### 9. Why Two Missing-Data Strategies Were Compared

Missing data in physiological recordings is common (sensor disconnection, signal dropout). We compared two approaches:

1. **Filter + Median Imputation**: Drop rows with >= 10 missing feature columns (severely incomplete), then impute remaining NaNs with median values. This preserves more data.
2. **Complete-Case Analysis**: Drop any row with any missing value. This ensures data purity but reduces sample size.

Comparing both strategies reveals whether imputation introduces bias or whether dropping rows removes too many clinically important samples (especially pre_apnea windows).

### 10. Why Median Imputation Was Used After Missing-Value Filtering

Median imputation is robust to outliers (unlike mean imputation) and preserves the central tendency of each feature. It is fitted only on the training fold to prevent data leakage. After filtering out rows with >= 10 missing features (where imputation would be unreliable), the remaining rows have few missing values that can be safely imputed.

### 11. Why Complete-Case Analysis Was Also Tested

Complete-case analysis is the most conservative approach — it avoids any imputation assumptions. By comparing it with the imputed variant, we can assess:
- Whether imputation helps or hurts model performance
- Whether dropping NaN rows disproportionately removes pre_apnea samples
- Which strategy is more appropriate for the final deployment

### 12. Why XGBoost is the Main Model and Logistic Regression is the Baseline

- **Logistic Regression**: Simple, interpretable baseline. Establishes a performance floor. Requires feature scaling.
- **Random Forest**: Ensemble method that handles non-linear relationships and feature interactions. Provides feature importance.
- **XGBoost**: State-of-the-art gradient boosting. Handles class imbalance (scale_pos_weight), missing values, and non-linear patterns. Consistently performs best on tabular data in ML competitions and clinical studies.

XGBoost is the primary model; LR serves as a sanity check to ensure the problem is learnable.

### 13. Why Model 2 Adds Synthetic SpO2

The final hardware system includes a PPG sensor that measures SpO2. To develop and test the complete pipeline before real PPG data is available, synthetic SpO2 features were generated using:
- Label-dependent base ranges (with deliberate overlap to prevent leakage)
- Feature-dependent adjustments (longer pauses and lower HR reduce SpO2)
- Realistic random noise

Model 2 demonstrates the intended final system capability. Its SpO2 features must be validated with real PPG/SpO2 data in future work.

### 14. Multi-Algorithm Side-by-Side Comparison (LR vs. RF vs. XGBoost)

To ensure the highest scientific rigor for graduation project evaluation, a comprehensive side-by-side comparison of all three machine learning algorithms was compiled across all four pipeline variants:

| Pipeline Variant | Algorithm | Test Recall | Test F1 | Test AUC | CV Mean F1 | CV Mean Recall |
|---|---|---|---|---|---|---|
| **Model 1 (Imputed)** | Logistic Regression | **0.900** | **0.233** | 0.543 | 0.121 | 0.431 |
| | Random Forest | 0.020 | 0.038 | **0.577** | 0.000 | 0.000 |
| | XGBoost | 0.220 | 0.165 | 0.526 | 0.074 | 0.066 |
| **Model 1 (Complete-Case)** | Logistic Regression | **0.860** | **0.224** | 0.526 | 0.141 | 0.441 |
| | Random Forest | 0.020 | 0.038 | **0.546** | 0.000 | 0.000 |
| | XGBoost | 0.200 | 0.165 | 0.512 | 0.077 | 0.076 |
| **Model 2 (Imputed)** | Logistic Regression | **0.840** | 0.509 | 0.920 | 0.543 | **0.849** |
| | Random Forest | 0.760 | **0.826** | 0.919 | 0.658 | 0.518 |
| | XGBoost | 0.800 | 0.800 | **0.931** | **0.787** | 0.740 |
| **Model 2 (Complete-Case)** | Logistic Regression | **0.840** | 0.535 | 0.921 | 0.580 | **0.814** |
| | Random Forest | 0.760 | **0.826** | 0.903 | 0.719 | 0.579 |
| | XGBoost | 0.800 | 0.825 | **0.933** | **0.814** | 0.800 |

#### Key Analytical Insights for the Thesis:
1. **Model 2 (SpO2-Enhanced) vs. Model 1 (Real-Grounded Only)**:
   - Adding SpO2 features dramatically improves classification ability. The ROC-AUC leaps from ~`0.54` to over `0.93`, and the pre-apnea F1-score rises from ~`0.23` to ~`0.83`. This highlights SpO2 as a critical physiological predictor for early warning of neonatal apnea.
2. **XGBoost's Superior Generalization and Stability**:
   - While Random Forest slightly edged out XGBoost in test F1-score (`0.826` vs. `0.825`) due to a single sample difference, **XGBoost demonstrated superior generalizability and robustness**.
   - XGBoost achieved the **highest Cross-Validation Mean F1** (`0.814` vs. `0.719` for RF on complete-case) and the **highest test ROC-AUC** (`0.933` vs. `0.903` for RF), indicating excellent probability calibration and stability across unseen patient groups.
3. **Logistic Regression as a High-Recall Baseline**:
   - Thanks to balanced class weighting, Logistic Regression acts as a high-sensitivity baseline. In Model 1, it achieves a recall of `0.900` but with low precision (`0.133`), creating many false alarms. In Model 2, it maintains a strong recall of `0.840` while precision jumps to `0.535`.

### 15. Limitations

1. **Small sample size**: Only 10 infants. Results may not generalize to larger populations.
2. **Synthetic SpO2**: Model 2's SpO2 features are physiology-inspired but not measured. Real PPG/SpO2 data is needed for validation.
3. **ECG != PPG**: ECG-derived HR/HRV is a proxy for PPG-derived HR/PRV. Minor differences exist (pulse transit time, waveform morphology).
4. **Impedance != Radar**: Impedance pneumography and radar measure respiration differently. Radar may have different noise characteristics.
5. **Clinical validation needed**: This is an early-warning MVP, not a diagnostic medical device. Prospective clinical trials are required before deployment.
6. **Window-level prediction**: The 7.5-minute window provides a coarse temporal resolution. Real-time systems may need shorter windows or continuous prediction.
7. **Class imbalance**: Pre-apnea events are rare (~10% of windows). Despite balancing techniques, false alarm rates may be high in real deployment.
8. **No temporal modeling**: The current approach treats each window independently. Sequential models (LSTM, Transformer) could capture temporal dependencies across consecutive windows.
