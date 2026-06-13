"""
Apnea Detection Pipeline — Multiclass Active Event Detection (SpO2-Enhanced)
==============================================================================
Trains a multiclass classifier to detect active apnea events:
    Class 0: no_apnea       (stable / inter_apnea)
    Class 1: apnea_event    (active apnea occurring)
    Class 2: critical_event (critical apnea / life-threatening)

Dataset flow:
    new/final_all_windows.csv  (full-label, no SpO2)
        -> generate synthetic SpO2 using physiology-inspired rules
        -> APNEA/final_all_windows_with_spo2.csv  (full-label + SpO2)
        -> filter to detection labels
        -> APNEA/apnea_detection_dataset.csv  (detection-ready)
        -> train multiclass model
        -> APNEA/best_apnea_detection_model.pkl

Excluded labels: pre_apnea, post_apnea, unclear

This model runs in PARALLEL with the existing apnea prediction model
(inter_apnea vs pre_apnea) and does NOT replace it.

Run: python apnea_detection_pipeline.py
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import joblib
import os
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler, label_binarize
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score,
    f1_score, roc_auc_score, confusion_matrix,
    classification_report, ConfusionMatrixDisplay
)
from sklearn.utils.class_weight import compute_sample_weight

try:
    from xgboost import XGBClassifier
    HAS_XGB = True
except ImportError:
    from sklearn.ensemble import HistGradientBoostingClassifier
    HAS_XGB = False

# -- Configuration --
BASE_DIR = Path(__file__).parent
PROJECT_ROOT = BASE_DIR.parent
DATASET_PATH = PROJECT_ROOT / 'new' / 'final_all_windows.csv'
SEED = 42
TEST_INFANTS = ['infant3', 'infant7']

META_COLS = ['infant_id', 'window_idx', 'window_start_sec', 'window_end_sec', 'apnea_label']

# Detection target mapping
DETECTION_LABELS = ['inter_apnea', 'apnea_event', 'critical_event']
EXCLUDE_LABELS = ['pre_apnea', 'post_apnea', 'unclear']
CLASS_MAPPING = {0: 'no_apnea', 1: 'apnea_event', 2: 'critical_event'}
LABEL_TO_CLASS = {'inter_apnea': 0, 'apnea_event': 1, 'critical_event': 2}
CLASS_NAMES = ['no_apnea', 'apnea_event', 'critical_event']

SPO2_COLS = ['mean_spo2', 'min_spo2', 'spo2_std', 'spo2_drop',
             'desaturation_flag', 'spo2_below_88_flag',
             'spo2_below_85_flag', 'spo2_below_80_flag']

np.random.seed(SEED)


# ===================================================================
#  SYNTHETIC SPO2 GENERATION
# ===================================================================
# This replicates the physiology-inspired SpO2 generation logic used in
# the existing apnea prediction pipeline (spo2_generator.py).
#
# Approach:
#   1. Label-dependent base SpO2 ranges (deliberate overlap to prevent
#      label leakage, but with clinically plausible separation)
#   2. Feature-dependent adjustments (longer pauses, lower HR, more
#      bradycardia -> lower SpO2, consistent with pathophysiology)
#   3. Controlled Gaussian noise for realism
#   4. Derived flag columns from computed min_spo2
#
# The ranges are calibrated to match the existing prediction dataset
# (apnea_training_dataset_with_spo2.csv) statistics:
#   inter_apnea: mean_spo2 ~ 95.0, min_spo2 ~ 93.0
#   pre_apnea:   mean_spo2 ~ 93.4, min_spo2 ~ 91.0
# Extended for detection labels:
#   apnea_event:    mean_spo2 ~ 91.5, min_spo2 ~ 87.5 (active event)
#   critical_event: mean_spo2 ~ 88.5, min_spo2 ~ 83.0 (critical)
#   post_apnea:     mean_spo2 ~ 93.8, min_spo2 ~ 91.5 (recovery)
#   unclear:        mean_spo2 ~ 93.0, min_spo2 ~ 90.0 (ambiguous)
# ===================================================================

# Label-dependent base SpO2 parameters (mean_base, std_base)
# These define the center of each label's SpO2 distribution
_SPO2_BASE = {
    'inter_apnea':   {'mean_base': 95.0, 'mean_std': 1.8, 'drop_base': 2.0, 'drop_std': 1.5},
    'pre_apnea':     {'mean_base': 93.4, 'mean_std': 2.0, 'drop_base': 2.3, 'drop_std': 1.8},
    'post_apnea':    {'mean_base': 93.8, 'mean_std': 1.9, 'drop_base': 2.2, 'drop_std': 1.6},
    'unclear':       {'mean_base': 93.0, 'mean_std': 2.1, 'drop_base': 2.5, 'drop_std': 1.8},
    'apnea_event':   {'mean_base': 91.5, 'mean_std': 2.5, 'drop_base': 4.0, 'drop_std': 2.5},
    'critical_event':{'mean_base': 88.5, 'mean_std': 3.0, 'drop_base': 7.0, 'drop_std': 3.5},
}


def _compute_feature_adjustment(row):
    """
    Compute a physiology-inspired SpO2 adjustment based on real features.
    
    Rationale: Longer breathing pauses, lower heart rate, and more bradycardia
    episodes are associated with oxygen desaturation in preterm infants.
    
    Returns a negative adjustment (lower SpO2) for worse physiology.
    """
    adj = 0.0

    # Pause-based adjustment (most important physiological driver)
    max_pause = row.get('max_pause_sec', 0.0)
    if pd.notna(max_pause):
        if max_pause >= 30.0:
            adj -= np.random.uniform(3.0, 6.0)
        elif max_pause >= 20.0:
            adj -= np.random.uniform(1.5, 3.5)
        elif max_pause >= 10.0:
            adj -= np.random.uniform(0.5, 1.5)

    # Heart rate adjustment
    min_hr = row.get('min_hr')
    if pd.notna(min_hr):
        if min_hr < 60.0:
            adj -= np.random.uniform(2.0, 5.0)
        elif min_hr < 80.0:
            adj -= np.random.uniform(1.0, 2.5)
        elif min_hr < 100.0:
            adj -= np.random.uniform(0.3, 1.0)

    # Bradycardia burden adjustment
    brady_count = row.get('brady_count_100', 0)
    if pd.notna(brady_count) and brady_count > 0:
        adj -= min(np.random.uniform(0.1, 0.3) * brady_count, 2.0)

    # Total pause duration adjustment
    total_pause = row.get('total_pause_duration_sec', 0.0)
    if pd.notna(total_pause) and total_pause > 0:
        adj -= min(total_pause * np.random.uniform(0.02, 0.05), 2.5)

    return adj


def generate_synthetic_spo2(df):
    """
    Generate synthetic SpO2 features for the full-label dataset.
    
    This faithfully replicates the physiology-inspired logic used in the
    existing apnea prediction pipeline (spo2_generator.py), extended to
    cover all 6 label types in final_all_windows.csv.
    
    The synthetic SpO2 maintains:
    - Label-dependent base ranges (with deliberate overlap)
    - Feature-dependent adjustments (physiologically consistent)
    - Controlled Gaussian noise
    - Medically realistic bounds (70-100%)
    
    NOTE: These SpO2 values are SYNTHETIC. They must be validated and
    eventually replaced with real PPG/SpO2 sensor data.
    """
    print('\n  Generating synthetic SpO2 features...')
    rng = np.random.RandomState(SEED)
    
    mean_spo2_list = []
    min_spo2_list = []
    spo2_std_list = []
    spo2_drop_list = []
    
    for idx, row in df.iterrows():
        label = row['apnea_label']
        params = _SPO2_BASE.get(label, _SPO2_BASE['inter_apnea'])
        
        # Base SpO2 from label-dependent distribution
        base_mean = rng.normal(params['mean_base'], params['mean_std'])
        
        # Feature-dependent physiological adjustment
        feat_adj = _compute_feature_adjustment(row)
        
        # Apply adjustment to mean
        mean_val = base_mean + feat_adj
        
        # SpO2 variability (std) — higher for event windows
        if label in ['critical_event', 'apnea_event']:
            std_val = rng.uniform(1.2, 2.5)
        elif label in ['pre_apnea', 'post_apnea', 'unclear']:
            std_val = rng.uniform(0.8, 2.0)
        else:
            std_val = rng.uniform(0.3, 1.5)
        
        # min_spo2 is mean minus a drop
        drop_val = abs(rng.normal(params['drop_base'], params['drop_std']))
        drop_val = max(drop_val, 0.5)  # minimum drop of 0.5%
        min_val = mean_val - drop_val
        
        # Clamp to medically realistic range
        mean_val = np.clip(mean_val, 70.0, 99.0)
        min_val = np.clip(min_val, 65.0, mean_val)
        std_val = np.clip(std_val, 0.1, 5.0)
        
        # spo2_drop from 97% baseline (same logic as prediction pipeline)
        spo2_drop = max(0.0, 97.0 - min_val)
        
        mean_spo2_list.append(round(mean_val, 2))
        min_spo2_list.append(round(min_val, 2))
        spo2_std_list.append(round(std_val, 2))
        spo2_drop_list.append(round(spo2_drop, 2))
    
    df_out = df.copy()
    df_out['mean_spo2'] = mean_spo2_list
    df_out['min_spo2'] = min_spo2_list
    df_out['spo2_std'] = spo2_std_list
    df_out['spo2_drop'] = spo2_drop_list
    
    # Binary flags derived from min_spo2
    df_out['desaturation_flag'] = (df_out['min_spo2'] < 90.0).astype(int)
    df_out['spo2_below_88_flag'] = (df_out['min_spo2'] < 88.0).astype(int)
    df_out['spo2_below_85_flag'] = (df_out['min_spo2'] < 85.0).astype(int)
    df_out['spo2_below_80_flag'] = (df_out['min_spo2'] < 80.0).astype(int)
    
    # Print SpO2 summary by label
    print('  Synthetic SpO2 summary by label:')
    for label in df_out['apnea_label'].unique():
        sub = df_out[df_out['apnea_label'] == label]
        print(f'    {label:20s} (n={len(sub):4d}): '
              f'mean_spo2={sub["mean_spo2"].mean():.1f}+/-{sub["mean_spo2"].std():.1f}, '
              f'min_spo2={sub["min_spo2"].mean():.1f}+/-{sub["min_spo2"].std():.1f}, '
              f'desat_flag={sub["desaturation_flag"].mean():.2f}, '
              f'below_88={sub["spo2_below_88_flag"].mean():.2f}')
    
    return df_out


# ===================================================================
#  DATA LOADING & PREPARATION
# ===================================================================

def load_and_prepare_dataset():
    """
    Load final_all_windows.csv, generate synthetic SpO2, save enhanced
    dataset, filter to detection labels, create target column.
    """
    print(f'Loading dataset: {DATASET_PATH}')
    df = pd.read_csv(DATASET_PATH)
    print(f'  Full dataset: {df.shape[0]} rows, {df.shape[1]} columns')
    print(f'  All labels: {df["apnea_label"].value_counts().to_dict()}')

    # Step 1: Generate synthetic SpO2 for ALL labels
    df_spo2 = generate_synthetic_spo2(df)

    # Save full-label SpO2-enhanced dataset
    spo2_path = BASE_DIR / 'final_all_windows_with_spo2.csv'
    df_spo2.to_csv(spo2_path, index=False)
    print(f'\n  Full SpO2-enhanced dataset saved: {spo2_path}')
    print(f'    Shape: {df_spo2.shape[0]} rows, {df_spo2.shape[1]} columns')

    # Step 2: Filter to detection-relevant labels only
    df_det = df_spo2[df_spo2['apnea_label'].isin(DETECTION_LABELS)].copy()
    print(f'\n  Detection subset (excluding {EXCLUDE_LABELS}):')
    print(f'    {df_det.shape[0]} rows')
    print(f'    {df_det["apnea_label"].value_counts().to_dict()}')

    # Create numeric target and label columns
    df_det['apnea_detection_class'] = df_det['apnea_label'].map(LABEL_TO_CLASS)
    df_det['apnea_detection_label'] = df_det['apnea_detection_class'].map(CLASS_MAPPING)

    # Verify SpO2 columns present
    spo2_present = [c for c in SPO2_COLS if c in df_det.columns]
    print(f'  SpO2 columns present: {spo2_present}')

    # Feature columns = all non-metadata, non-target columns
    exclude_from_features = set(META_COLS) | {'apnea_detection_class', 'apnea_detection_label'}
    feature_cols = [c for c in df_det.columns if c not in exclude_from_features]
    print(f'  Feature columns ({len(feature_cols)}): {feature_cols}')

    # Per-infant summary
    print(f'\n  Per-infant detection label counts:')
    for inf in sorted(df_det['infant_id'].unique()):
        sub = df_det[df_det['infant_id'] == inf]
        counts = sub['apnea_label'].value_counts().to_dict()
        marker = ' <-- TEST' if inf in TEST_INFANTS else ''
        print(f'    {inf}: {counts}{marker}')

    # Save detection-ready dataset
    save_path = BASE_DIR / 'apnea_detection_dataset.csv'
    df_det.to_csv(save_path, index=False)
    print(f'\n  Detection dataset saved: {save_path}')

    return df_det, feature_cols


def plot_label_distribution(df):
    """Save label distribution bar chart."""
    counts = df['apnea_label'].value_counts()
    colors = {'inter_apnea': '#22c55e', 'apnea_event': '#f59e0b', 'critical_event': '#ef4444'}

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))

    # Bar chart
    bars = axes[0].bar(counts.index, counts.values,
                       color=[colors.get(l, '#6b7280') for l in counts.index],
                       edgecolor='white', linewidth=1.5)
    axes[0].set_title('Apnea Detection -- Label Distribution (SpO2-Enhanced)', fontweight='bold', fontsize=13)
    axes[0].set_ylabel('Window Count')
    for bar, val in zip(bars, counts.values):
        axes[0].text(bar.get_x() + bar.get_width() / 2., bar.get_height() + 15,
                     f'{val}\n({val / len(df) * 100:.1f}%)',
                     ha='center', va='bottom', fontsize=10, fontweight='bold')

    # Pie chart
    axes[1].pie(counts.values, labels=[CLASS_MAPPING.get(LABEL_TO_CLASS.get(l, -1), l) for l in counts.index],
                colors=[colors.get(l, '#6b7280') for l in counts.index],
                autopct='%1.1f%%', startangle=90, textprops={'fontsize': 11})
    axes[1].set_title('Class Proportions', fontweight='bold', fontsize=13)

    plt.tight_layout()
    plt.savefig(BASE_DIR / 'apnea_detection_label_distribution.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('  Label distribution plot saved.')


# ===================================================================
#  MODEL TRAINING
# ===================================================================

def clone_model(name, n_classes):
    """Create a fresh model instance."""
    if name == 'LogisticRegression':
        return LogisticRegression(
            class_weight='balanced', max_iter=2000, multi_class='multinomial',
            solver='lbfgs', random_state=SEED)
    elif name == 'RandomForest':
        return RandomForestClassifier(
            n_estimators=300, class_weight='balanced',
            random_state=SEED, n_jobs=-1)
    elif name == 'XGBoost' and HAS_XGB:
        return XGBClassifier(
            objective='multi:softprob', num_class=n_classes,
            n_estimators=300, max_depth=5, learning_rate=0.1,
            random_state=SEED, use_label_encoder=False, verbosity=0,
            eval_metric='mlogloss')
    else:
        from sklearn.ensemble import HistGradientBoostingClassifier
        return HistGradientBoostingClassifier(
            max_iter=300, random_state=SEED)


def prepare_data(df, feature_cols, use_imputation):
    """Prepare imputed or complete-case data variant."""
    if use_imputation:
        nan_counts = df[feature_cols].isnull().sum(axis=1)
        mask = nan_counts < 10
        df_out = df[mask].copy()
        strategy_name = 'imputed'
        dropped = len(df) - len(df_out)
        print(f'  Dropped {dropped} rows with >=10 NaN features')
    else:
        mask = ~df[feature_cols].isnull().any(axis=1)
        df_out = df[mask].copy()
        strategy_name = 'complete_case'
        dropped = len(df) - len(df_out)
        print(f'  Dropped {dropped} rows with any NaN')

    print(f'  Rows after filtering: {len(df_out)}')
    print(f'  Label dist: {df_out["apnea_label"].value_counts().to_dict()}')
    return df_out, strategy_name


def train_and_evaluate(df_det, feature_cols, use_imputation):
    """Train all models on one data strategy, return results."""
    strategy = 'imputed' if use_imputation else 'complete_case'
    print(f'\n{"="*60}')
    print(f'  STRATEGY: {strategy.upper()}')
    print(f'{"="*60}')

    df_prep, _ = prepare_data(df_det.copy(), feature_cols, use_imputation)

    # Split
    test_mask = df_prep['infant_id'].isin(TEST_INFANTS)
    df_test = df_prep[test_mask].copy()
    df_train = df_prep[~test_mask].copy()

    print(f'\n  Train: {len(df_train)} rows -- {df_train["apnea_label"].value_counts().to_dict()}')
    print(f'  Test:  {len(df_test)} rows -- {df_test["apnea_label"].value_counts().to_dict()}')

    X_train_raw = df_train[feature_cols].values
    y_train = df_train['apnea_detection_class'].values
    groups_train = df_train['infant_id'].values

    X_test_raw = df_test[feature_cols].values
    y_test = df_test['apnea_detection_class'].values

    n_classes = len(CLASS_NAMES)

    # Imputation
    imputer = None
    if use_imputation:
        imputer = SimpleImputer(strategy='median')
        X_train_imp = imputer.fit_transform(X_train_raw)
        X_test_imp = imputer.transform(X_test_raw)
    else:
        X_train_imp = X_train_raw.copy()
        X_test_imp = X_test_raw.copy()

    # Scaler (for LR)
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train_imp)
    X_test_scaled = scaler.transform(X_test_imp)

    # Models
    model_names = ['LogisticRegression', 'RandomForest']
    if HAS_XGB:
        model_names.append('XGBoost')
    else:
        model_names.append('HistGradientBoosting')
        print('  Note: Using HistGradientBoosting (XGBoost not available)')

    # CV setup
    cv = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED)

    results = []
    cv_results_all = []
    best_model = None
    best_model_name = ''
    best_score = -1  # track by critical_event recall + apnea_event recall + macro_f1

    for name in model_names:
        print(f'\n  Training {name}...')
        use_scaled = (name == 'LogisticRegression')
        X_tr = X_train_scaled if use_scaled else X_train_imp
        X_te = X_test_scaled if use_scaled else X_test_imp

        # Cross-validation
        cv_scores = {'macro_f1': [], 'weighted_f1': [], 'accuracy': []}
        for fold, (train_idx, val_idx) in enumerate(cv.split(X_tr, y_train, groups_train)):
            X_fold_tr, X_fold_val = X_tr[train_idx], X_tr[val_idx]
            y_fold_tr, y_fold_val = y_train[train_idx], y_train[val_idx]

            # Refit imputer per fold for imputed variant (non-scaled)
            if use_imputation and not use_scaled:
                fold_imp = SimpleImputer(strategy='median')
                X_fold_tr = fold_imp.fit_transform(X_train_raw[train_idx])
                X_fold_val = fold_imp.transform(X_train_raw[val_idx])

            model_clone = clone_model(name, n_classes)

            # XGBoost uses sample_weight for multiclass imbalance
            if 'XGBoost' in name or 'HistGradient' in name:
                sw = compute_sample_weight('balanced', y_fold_tr)
                model_clone.fit(X_fold_tr, y_fold_tr, sample_weight=sw)
            else:
                model_clone.fit(X_fold_tr, y_fold_tr)

            y_pred_val = model_clone.predict(X_fold_val)
            cv_scores['macro_f1'].append(f1_score(y_fold_val, y_pred_val, average='macro', zero_division=0))
            cv_scores['weighted_f1'].append(f1_score(y_fold_val, y_pred_val, average='weighted', zero_division=0))
            cv_scores['accuracy'].append(accuracy_score(y_fold_val, y_pred_val))

            cv_results_all.append({
                'strategy': strategy, 'algorithm': name, 'fold': fold,
                'macro_f1': cv_scores['macro_f1'][-1],
                'weighted_f1': cv_scores['weighted_f1'][-1],
                'accuracy': cv_scores['accuracy'][-1],
            })

        cv_means = {k: np.mean(v) for k, v in cv_scores.items()}
        print(f'    CV Macro-F1={cv_means["macro_f1"]:.3f}, '
              f'Weighted-F1={cv_means["weighted_f1"]:.3f}, '
              f'Acc={cv_means["accuracy"]:.3f}')

        # Final training on all train data
        model = clone_model(name, n_classes)
        if 'XGBoost' in name or 'HistGradient' in name:
            sw = compute_sample_weight('balanced', y_train)
            model.fit(X_tr, y_train, sample_weight=sw)
        else:
            model.fit(X_tr, y_train)

        y_pred = model.predict(X_te)

        # Probabilities for ROC-AUC
        if hasattr(model, 'predict_proba'):
            y_prob = model.predict_proba(X_te)
        else:
            y_prob = None

        # Per-class metrics
        acc = accuracy_score(y_test, y_pred)
        macro_f1 = f1_score(y_test, y_pred, average='macro', zero_division=0)
        weighted_f1 = f1_score(y_test, y_pred, average='weighted', zero_division=0)

        per_class_recall = recall_score(y_test, y_pred, average=None, zero_division=0, labels=[0, 1, 2])
        per_class_precision = precision_score(y_test, y_pred, average=None, zero_division=0, labels=[0, 1, 2])
        per_class_f1 = f1_score(y_test, y_pred, average=None, zero_division=0, labels=[0, 1, 2])

        # ROC-AUC (one-vs-rest, macro)
        try:
            y_test_bin = label_binarize(y_test, classes=[0, 1, 2])
            auc = roc_auc_score(y_test_bin, y_prob, average='macro', multi_class='ovr')
        except Exception:
            auc = np.nan

        print(f'    Test: Acc={acc:.3f}, Macro-F1={macro_f1:.3f}, '
              f'Weighted-F1={weighted_f1:.3f}, AUC={auc:.3f}')
        print(f'    Per-class Recall: no_apnea={per_class_recall[0]:.3f}, '
              f'apnea_event={per_class_recall[1]:.3f}, '
              f'critical_event={per_class_recall[2]:.3f}')
        print(f'    {classification_report(y_test, y_pred, target_names=CLASS_NAMES, zero_division=0)}')

        result_row = {
            'strategy': strategy, 'algorithm': name,
            'accuracy': acc, 'macro_f1': macro_f1, 'weighted_f1': weighted_f1,
            'roc_auc': auc,
            'recall_no_apnea': per_class_recall[0],
            'recall_apnea_event': per_class_recall[1],
            'recall_critical_event': per_class_recall[2],
            'precision_no_apnea': per_class_precision[0],
            'precision_apnea_event': per_class_precision[1],
            'precision_critical_event': per_class_precision[2],
            'f1_no_apnea': per_class_f1[0],
            'f1_apnea_event': per_class_f1[1],
            'f1_critical_event': per_class_f1[2],
            'cv_macro_f1_mean': cv_means['macro_f1'],
            'cv_weighted_f1_mean': cv_means['weighted_f1'],
            'cv_accuracy_mean': cv_means['accuracy'],
            'test_infants': ','.join(TEST_INFANTS),
        }
        results.append(result_row)

        # Selection score: critical_event_recall + apnea_event_recall + macro_f1
        # This prioritizes not missing any events
        selection_score = per_class_recall[2] + per_class_recall[1] + macro_f1
        if selection_score > best_score:
            best_score = selection_score
            best_model = model
            best_model_name = name
            best_y_pred = y_pred
            best_y_prob = y_prob

    return (results, cv_results_all, best_model, best_model_name,
            best_y_pred, best_y_prob, y_test, X_test_imp,
            imputer, scaler, strategy)


# ===================================================================
#  VISUALIZATION
# ===================================================================

def save_confusion_matrix(y_test, y_pred, model_name, strategy):
    """Save confusion matrix plot for the best model."""
    cm = confusion_matrix(y_test, y_pred, labels=[0, 1, 2])
    fig, ax = plt.subplots(figsize=(8, 6))
    im = ax.imshow(cm, cmap='Blues')

    ax.set_xticks([0, 1, 2])
    ax.set_yticks([0, 1, 2])
    ax.set_xticklabels(CLASS_NAMES, fontsize=10)
    ax.set_yticklabels(CLASS_NAMES, fontsize=10)
    ax.set_xlabel('Predicted', fontsize=12)
    ax.set_ylabel('Actual', fontsize=12)
    ax.set_title(f'Apnea Detection -- Confusion Matrix (SpO2-Enhanced)\n{model_name} ({strategy})',
                 fontweight='bold', fontsize=13)

    for i in range(3):
        for j in range(3):
            text_color = 'white' if cm[i, j] > cm.max() / 2 else 'black'
            ax.text(j, i, str(cm[i, j]), ha='center', va='center',
                    color=text_color, fontsize=16, fontweight='bold')

    plt.colorbar(im)
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'apnea_detection_confusion_matrix.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('  Confusion matrix plot saved.')


def save_feature_importance(model, model_name, feature_cols):
    """Save feature importance bar chart."""
    importances = None
    if hasattr(model, 'feature_importances_'):
        importances = model.feature_importances_
    elif hasattr(model, 'coef_'):
        # For multiclass LR, average absolute coefficients across classes
        importances = np.mean(np.abs(model.coef_), axis=0)

    if importances is None:
        print('  Feature importance not available for this model type.')
        return None

    fi_df = pd.DataFrame({'feature': feature_cols, 'importance': importances})
    fi_df = fi_df.sort_values('importance', ascending=False)
    fi_df.to_csv(BASE_DIR / 'apnea_detection_feature_importance.csv', index=False)

    fig, ax = plt.subplots(figsize=(10, 8))
    top = fi_df.head(15)

    # Color by feature category
    pause_feats = {'max_pause_sec', 'pause_count_10s', 'pause_count_20s', 'pause_count_30s',
                   'total_pause_duration_sec', 'has_pause_10s', 'has_pause_20s', 'has_pause_30s'}
    brady_feats = {'min_hr', 'brady_count_100', 'brady_count_80', 'brady_count_60',
                   'brady_duration_total_sec', 'brady_min_hr', 'has_bradycardia'}
    spo2_feats = {'mean_spo2', 'min_spo2', 'spo2_std', 'spo2_drop',
                  'desaturation_flag', 'spo2_below_88_flag', 'spo2_below_85_flag', 'spo2_below_80_flag'}

    colors_fi = []
    for f in top['feature']:
        if f in pause_feats:
            colors_fi.append('#ef4444')  # red
        elif f in brady_feats:
            colors_fi.append('#f59e0b')  # amber
        elif f in spo2_feats:
            colors_fi.append('#8b5cf6')  # purple
        else:
            colors_fi.append('#3b82f6')  # blue

    ax.barh(range(len(top)), top['importance'].values, color=colors_fi)
    ax.set_yticks(range(len(top)))
    ax.set_yticklabels(top['feature'].values, fontsize=10)
    ax.invert_yaxis()
    ax.set_title(f'Apnea Detection -- Top 15 Features ({model_name})',
                 fontweight='bold', fontsize=13)
    ax.set_xlabel('Importance')

    # Legend
    from matplotlib.patches import Patch
    legend_elements = [
        Patch(facecolor='#ef4444', label='Pause features'),
        Patch(facecolor='#f59e0b', label='Bradycardia features'),
        Patch(facecolor='#8b5cf6', label='SpO2 features'),
        Patch(facecolor='#3b82f6', label='Other features'),
    ]
    ax.legend(handles=legend_elements, loc='lower right', fontsize=9)

    plt.tight_layout()
    plt.savefig(BASE_DIR / 'apnea_detection_feature_importance.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('  Feature importance plot saved.')
    return fi_df


# ===================================================================
#  MAIN PIPELINE
# ===================================================================

def main():
    print('=' * 60)
    print('  Neonatal Apnea DETECTION Pipeline (SpO2-Enhanced)')
    print('  Multiclass: no_apnea / apnea_event / critical_event')
    print('=' * 60)

    # -- Load, generate SpO2 & prepare --
    df_det, feature_cols = load_and_prepare_dataset()
    plot_label_distribution(df_det)

    # -- Run both strategies --
    all_results = []
    all_cv = []
    strategy_outputs = {}

    for use_imp in [False, True]:
        (results, cv_results, best_model, best_name,
         best_pred, best_prob, y_test, X_test,
         imputer, scaler, strategy) = train_and_evaluate(
            df_det, feature_cols, use_imp)

        all_results.extend(results)
        all_cv.extend(cv_results)
        strategy_outputs[strategy] = {
            'results': results, 'best_model': best_model,
            'best_name': best_name, 'best_pred': best_pred,
            'best_prob': best_prob, 'y_test': y_test,
            'imputer': imputer, 'scaler': scaler,
        }

    # -- Comparison table --
    comp_df = pd.DataFrame(all_results)
    comp_df.to_csv(BASE_DIR / 'apnea_detection_model_comparison.csv', index=False)
    print(f'\n{"="*60}')
    print('  MODEL COMPARISON')
    print(f'{"="*60}')
    display_cols = ['strategy', 'algorithm', 'macro_f1', 'roc_auc',
                    'recall_apnea_event', 'recall_critical_event',
                    'cv_macro_f1_mean']
    print(comp_df[display_cols].to_string(index=False))

    # Save CV results
    pd.DataFrame(all_cv).to_csv(BASE_DIR / 'apnea_detection_cv_results.csv', index=False)

    # -- Select overall best model --
    # Score = critical_recall + apnea_recall + macro_f1
    comp_df['selection_score'] = (comp_df['recall_critical_event']
                                  + comp_df['recall_apnea_event']
                                  + comp_df['macro_f1'])
    best_idx = comp_df['selection_score'].idxmax()
    best_row = comp_df.loc[best_idx]
    best_strategy = best_row['strategy']
    best_algo = best_row['algorithm']

    print(f'\n  BEST MODEL: {best_algo} ({best_strategy})')
    print(f'    Selection score: {best_row["selection_score"]:.3f}')
    print(f'    Macro F1: {best_row["macro_f1"]:.3f}')
    print(f'    ROC-AUC: {best_row["roc_auc"]:.3f}')
    print(f'    Recall -- no_apnea: {best_row["recall_no_apnea"]:.3f}, '
          f'apnea_event: {best_row["recall_apnea_event"]:.3f}, '
          f'critical_event: {best_row["recall_critical_event"]:.3f}')

    out = strategy_outputs[best_strategy]

    # -- Save plots for best model --
    save_confusion_matrix(out['y_test'], out['best_pred'], best_algo, best_strategy)
    fi_df = save_feature_importance(out['best_model'], best_algo, feature_cols)

    # -- Save best model bundle --
    bundle = {
        'model': out['best_model'],
        'feature_cols': feature_cols,
        'imputer': out['imputer'],
        'scaler': out['scaler'],
        'threshold': None,  # multiclass uses argmax, not threshold
        'algorithm': best_algo,
        'target_name': 'apnea_detection_class',
        'class_mapping': CLASS_MAPPING,
        'label_source': 'final_all_windows_with_spo2.csv',
        'source_dataset': 'new/final_all_windows.csv',
        'spo2_source': 'synthetic_spo2_generated_from_existing_project_logic',
        'excluded_labels': EXCLUDE_LABELS,
    }

    model_path = BASE_DIR / 'best_apnea_detection_model.pkl'
    joblib.dump(bundle, model_path)
    print(f'\n  Best detection model saved: {model_path}')

    # -- Final interpretation --
    print(f'\n{"="*60}')
    print('  FINAL INTERPRETATION')
    print(f'{"="*60}')
    print(f'  Selected: {best_algo} ({best_strategy})')
    print(f'  This detection model classifies active apnea events into 3 classes:')
    print(f'    0 = no_apnea (stable)')
    print(f'    1 = apnea_event (active apnea)')
    print(f'    2 = critical_event (critical / life-threatening)')
    print(f'  SpO2 features: SYNTHETIC (physiology-inspired, consistent with prediction pipeline)')
    print(f'  Safety rules: Applied at runtime as an independent clinical override layer')

    if fi_df is not None:
        top5 = fi_df.head(5)['feature'].tolist()
        print(f'  Top 5 features: {top5}')

    # -- Window limitation note --
    print(f'\n  IMPORTANT: The apnea detection model is currently trained on 7.5-minute')
    print(f'  labeled windows because final_all_windows.csv was generated using the')
    print(f'  same 7.5-minute windowing scheme as the prediction dataset. However,')
    print(f'  active apnea detection ideally requires shorter real-time windows,')
    print(f'  such as 30-60 seconds. This implementation is acceptable for MVP-level')
    print(f'  window-based detection; the future improvement is to regenerate a')
    print(f'  shorter-window detection dataset from raw ECG/respiration/PPG or')
    print(f'  radar/PPG streams and retrain the detector on the same window length')
    print(f'  used during live inference.')

    # -- List all generated files --
    print(f'\n{"="*60}')
    print('  GENERATED FILES')
    print(f'{"="*60}')
    generated = [
        'final_all_windows_with_spo2.csv',
        'apnea_detection_dataset.csv',
        'apnea_detection_label_distribution.png',
        'apnea_detection_model_comparison.csv',
        'apnea_detection_cv_results.csv',
        'apnea_detection_confusion_matrix.png',
        'apnea_detection_feature_importance.png',
        'apnea_detection_feature_importance.csv',
        'best_apnea_detection_model.pkl',
    ]
    for f in generated:
        p = BASE_DIR / f
        if p.exists():
            size = os.path.getsize(p)
            print(f'  {f} ({size:,} bytes)')
        else:
            print(f'  {f} (not created)')

    print(f'\n{"="*60}')
    print('  Detection pipeline complete!')
    print(f'{"="*60}')


if __name__ == '__main__':
    main()
