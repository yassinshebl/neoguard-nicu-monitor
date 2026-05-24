"""
Sepsis Risk / Physiological Deterioration Pipeline
===================================================
Trains 3 regression models to predict physiological deterioration risk in neonates.
Implements time-based rolling burden features and physiology-inspired temperature generation.
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import joblib
import os
from pathlib import Path

from sklearn.base import clone
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score, accuracy_score, classification_report, confusion_matrix

try:
    from xgboost import XGBRegressor
    HAS_XGB = True
except ImportError:
    from sklearn.ensemble import HistGradientBoostingRegressor
    HAS_XGB = False

# Import shared configurations from the apnea pipeline
from ml_pipeline_helpers import BASE_DIR, SEED, TEST_INFANTS

# Define columns to exclude from regressor features
EXCLUDE_COLS = [
    'infant_id', 'window_idx', 'window_start_sec', 'window_end_sec', 'apnea_label',
    'temp_low_flag', 'temp_high_flag', 'tachycardia_flag', 'bradycardia_flag',
    'tachypnea_flag', 'spo2_moderate_instability_flag', 'spo2_severe_instability_flag',
    'hrv_baseline', 'hrv_drop_percent', 'hrv_deterioration_flag', 'hrv_severe_deterioration_flag',
    'apnea_burden_rising_flag', 'raw_deterioration_score', 'normalized_deterioration_score', 'risk_level'
]


def load_dataset():
    """Load the SpO2-enhanced apnea dataset."""
    csv_path = BASE_DIR / 'apnea_training_dataset_with_spo2.csv'
    if not csv_path.exists():
        raise FileNotFoundError(f"Could not find dataset at {csv_path}. Please verify path.")
    df = pd.read_csv(csv_path)
    print(f"Loaded dataset: {df.shape[0]} rows, {df.shape[1]} columns")
    return df


def add_synthetic_temperature(df):
    """
    Generate physiology-inspired synthetic temperature using a continuous state-machine per infant.
    Temperature fluctuates normally, but exhibits hypo/hyperthermia periods correlated with clinical instability.
    """
    df_sorted = df.sort_values(by=['infant_id', 'window_start_sec']).copy()
    temps = []
    
    for infant, group in df_sorted.groupby('infant_id'):
        # Dynamic seed for reproducibility per infant
        infant_num = int(''.join(filter(str.isdigit, infant))) if any(c.isdigit() for c in infant) else 0
        rng = np.random.RandomState(SEED + infant_num)
        
        baseline_temp = rng.uniform(36.5, 37.3)
        current_temp = baseline_temp
        state = 'Normal'  # States: 'Normal', 'Hypo', 'Fever'
        state_duration = 0
        
        for idx, row in group.iterrows():
            # Check signs of physiology instability from other features
            has_brady = row.get('has_bradycardia', 0) == 1
            is_pre = row.get('apnea_label', 'inter_apnea') == 'pre_apnea'
            low_spo2 = row.get('min_spo2', 100) < 90 or row.get('mean_spo2', 100) < 92
            high_hr = row.get('mean_hr', 150) > 170
            high_rr = row.get('mean_rr', 50) > 65
            
            instability = has_brady or is_pre or low_spo2
            hyper_instability = high_hr or high_rr or low_spo2 or is_pre
            
            # State transitions
            if state == 'Normal':
                p_hypo = 0.08 if instability else 0.01
                p_fever = 0.08 if hyper_instability else 0.01
                
                roll = rng.uniform()
                if roll < p_hypo:
                    state = 'Hypo'
                    state_duration = 0
                elif roll < p_hypo + p_fever:
                    state = 'Fever'
                    state_duration = 0
            
            state_duration += 1
            
            # Temperature evolution based on current state
            if state == 'Normal':
                # Small fluctuations around baseline
                drift = (baseline_temp - current_temp) * 0.1
                noise = rng.normal(0, 0.06)
                current_temp += drift + noise
                current_temp = np.clip(current_temp, 36.2, 37.6)
            elif state == 'Hypo':
                # Gradual decrease
                drift = -rng.uniform(0.1, 0.25)
                noise = rng.normal(0, 0.04)
                current_temp += drift + noise
                # Recovery condition
                if current_temp < 35.4 or state_duration > rng.randint(4, 9):
                    state = 'Normal'
            elif state == 'Fever':
                # Gradual increase
                drift = rng.uniform(0.1, 0.25)
                noise = rng.normal(0, 0.04)
                current_temp += drift + noise
                # Recovery condition
                if current_temp > 38.8 or state_duration > rng.randint(4, 9):
                    state = 'Normal'
            
            # Absolute physical safety bounds clipping
            current_temp = np.clip(current_temp, 34.5, 39.5)
            temps.append((idx, current_temp))
            
    # Map back to matching indices
    temp_dict = dict(temps)
    df_sorted['temperature_c'] = df_sorted.index.map(temp_dict)
    return df_sorted


def add_sepsis_flags(df):
    """Compute binary threshold flags based on neonatal pediatric criteria."""
    df = df.copy()
    
    # 1. Temperature flags
    df['temp_low_flag'] = (df['temperature_c'] < 36.0).astype(float)
    df['temp_high_flag'] = (df['temperature_c'] > 38.5).astype(float)
    
    # 2. Heart rate flags (tachycardia & bradycardia)
    # Handle possible NaNs by creating conditions and mapping
    hr_nan = df['mean_hr'].isna() | df['max_hr'].isna() | df['min_hr'].isna()
    tachy_cond = (df['mean_hr'] > 180) | (df['max_hr'] > 180)
    brady_cond = (df['min_hr'] < 100) | (df['has_bradycardia'] == 1)
    
    df['tachycardia_flag'] = tachy_cond.astype(float)
    df.loc[hr_nan, 'tachycardia_flag'] = np.nan
    
    df['bradycardia_flag'] = brady_cond.astype(float)
    df.loc[hr_nan, 'bradycardia_flag'] = np.nan
    
    # 3. Respiratory rate flags (tachypnea)
    rr_nan = df['mean_rr'].isna() | df['max_rr'].isna()
    df['tachypnea_flag'] = ((df['mean_rr'] > 60) | (df['max_rr'] > 60)).astype(float)
    df.loc[rr_nan, 'tachypnea_flag'] = np.nan
    
    # 4. SpO2 flags (instability)
    spo2_nan = df['min_spo2'].isna() | df['mean_spo2'].isna()
    df['spo2_moderate_instability_flag'] = ((df['min_spo2'] < 90) | (df['mean_spo2'] < 90)).astype(float)
    df.loc[spo2_nan, 'spo2_moderate_instability_flag'] = np.nan
    
    df['spo2_severe_instability_flag'] = (df['min_spo2'] < 80).astype(float)
    df.loc[spo2_nan, 'spo2_severe_instability_flag'] = np.nan
    
    return df


def compute_hrv_baseline_and_drop(df):
    """
    Compute HRV baseline (median RMSSD during stable inter-apnea periods) per infant,
    and measure HRV percentage drop for each window.
    """
    df = df.copy()
    baselines = {}
    
    for infant, group in df.groupby('infant_id'):
        stable_windows = group[(group['apnea_label'] == 'inter_apnea') & (group['rmssd'].notna())]
        if len(stable_windows) > 0:
            baselines[infant] = stable_windows['rmssd'].median()
        else:
            baselines[infant] = group['rmssd'].dropna().median()
            
    df['hrv_baseline'] = df['infant_id'].map(baselines)
    
    # Percentage drop = ((baseline - current) / baseline) * 100
    df['hrv_drop_percent'] = ((df['hrv_baseline'] - df['rmssd']) / df['hrv_baseline']) * 100
    
    rmssd_nan = df['rmssd'].isna()
    
    # HRV drop >= 30% or >= 40% (severe)
    df['hrv_deterioration_flag'] = (df['hrv_drop_percent'] >= 30.0).astype(float)
    df.loc[rmssd_nan, 'hrv_deterioration_flag'] = np.nan
    
    df['hrv_severe_deterioration_flag'] = (df['hrv_drop_percent'] >= 40.0).astype(float)
    df.loc[rmssd_nan, 'hrv_severe_deterioration_flag'] = np.nan
    
    return df


def compute_rolling_burden_features(df):
    """
    Compute time-based 6-hour rolling burden features using window_start_sec/window_end_sec.
    Handles gaps using exact pd.merge_asof logic.
    """
    df = df.copy()
    
    # Sort to ensure monotonic index per group
    df = df.sort_values(by=['infant_id', 'window_start_sec'])
    
    # Prep features
    df['tmp_apnea'] = (df['apnea_label'] == 'pre_apnea').astype(float)
    df['tmp_brady'] = df['brady_count_100'].fillna(0.0)
    df['tmp_pause'] = df['total_pause_duration_sec'].fillna(0.0)
    df['tmp_desat'] = df['desaturation_flag'].fillna(0.0)
    df['tmp_spo2_inst'] = df['spo2_moderate_instability_flag'].fillna(0.0)
    
    # Convert window_end_sec to datetime for time-based rolling
    df['time_dt'] = pd.to_datetime(df['window_end_sec'], unit='s')
    
    rolling_results = []
    
    for infant, group in df.groupby('infant_id'):
        group_dt = group.set_index('time_dt').sort_index()
        
        # 6h rolling lookback (21600 seconds)
        roll_6h = group_dt[['tmp_apnea', 'tmp_brady', 'tmp_pause', 'tmp_desat', 'tmp_spo2_inst']].rolling('6h', closed='right')
        
        group_dt['apnea_event_count_6h'] = roll_6h['tmp_apnea'].sum()
        group_dt['brady_burden_6h'] = roll_6h['tmp_brady'].sum()
        group_dt['pause_burden_6h'] = roll_6h['tmp_pause'].sum()
        group_dt['desat_burden_6h'] = roll_6h['tmp_desat'].sum()
        group_dt['spo2_instability_count_6h'] = roll_6h['tmp_spo2_inst'].sum()
        
        # Determine rising apnea burden flag (current vs previous 6h)
        group_reset = group_dt.reset_index()
        group_reset['prev_time_dt'] = group_reset['time_dt'] - pd.Timedelta(hours=6)
        
        left_df = group_reset.sort_values('prev_time_dt')
        right_df = group_reset[['time_dt', 'apnea_event_count_6h']].rename(
            columns={'apnea_event_count_6h': 'prev_apnea_event_count_6h'}
        ).sort_values('time_dt')
        
        # Exact merge_asof lookup in past
        merged = pd.merge_asof(
            left_df, right_df,
            left_on='prev_time_dt', right_on='time_dt',
            direction='backward'
        )
        
        merged = merged.drop(columns=['time_dt_y']).rename(columns={'time_dt_x': 'time_dt'})
        merged['prev_apnea_event_count_6h'] = merged['prev_apnea_event_count_6h'].fillna(0.0)
        
        # Rising apnea burden flag condition
        merged['apnea_burden_rising_flag'] = (
            (merged['apnea_event_count_6h'] > merged['prev_apnea_event_count_6h'] * 1.25) &
            (merged['apnea_event_count_6h'] >= 2)
        ).astype(float)
        
        rolling_results.append(merged)
        
    df_out = pd.concat(rolling_results).sort_index()
    
    # Drop intermediate columns
    df_out = df_out.drop(columns=[
        'tmp_apnea', 'tmp_brady', 'tmp_pause', 'tmp_desat', 'tmp_spo2_inst', 
        'time_dt', 'prev_time_dt', 'prev_apnea_event_count_6h'
    ])
    
    return df_out


def assign_raw_deterioration_score(df):
    """Calculate raw rule-based physiological deterioration score (0-11 scale)."""
    df = df.copy()
    
    # Define points
    temp_score = 2 * ((df['temp_low_flag'] == 1.0) | (df['temp_high_flag'] == 1.0)).astype(float)
    hr_score   = 1 * ((df['tachycardia_flag'] == 1.0) | (df['bradycardia_flag'] == 1.0)).astype(float)
    rr_score   = 1 * (df['tachypnea_flag'] == 1.0).astype(float)
    spo2_mod   = 1 * (df['spo2_moderate_instability_flag'] == 1.0).astype(float)
    spo2_sev   = 2 * (df['spo2_severe_instability_flag'] == 1.0).astype(float)
    hrv_score  = 2 * (df['hrv_deterioration_flag'] == 1.0).astype(float)
    burden_score = 2 * (df['apnea_burden_rising_flag'] == 1.0).astype(float)
    
    # Total raw score
    df['raw_deterioration_score'] = temp_score + hr_score + rr_score + spo2_mod + spo2_sev + hrv_score + burden_score
    
    # If any flag is NaN (which can happen before imputation), raw_score becomes NaN to be imputed
    flag_cols = [
        'temp_low_flag', 'temp_high_flag', 'tachycardia_flag', 'bradycardia_flag',
        'tachypnea_flag', 'spo2_moderate_instability_flag', 'spo2_severe_instability_flag',
        'hrv_deterioration_flag', 'apnea_burden_rising_flag'
    ]
    any_nan = df[flag_cols].isna().any(axis=1)
    df.loc[any_nan, 'raw_deterioration_score'] = np.nan
    
    return df


def normalize_deterioration_score(df):
    """Normalize score between 0.0 and 1.0."""
    df = df.copy()
    df['normalized_deterioration_score'] = df['raw_deterioration_score'] / 11.0
    # Keep NaNs as NaNs, else clip
    not_nan = df['normalized_deterioration_score'].notna()
    df.loc[not_nan, 'normalized_deterioration_score'] = np.clip(df.loc[not_nan, 'normalized_deterioration_score'], 0.0, 1.0)
    return df


def assign_dashboard_risk_level(df):
    """Assign clinical risk level categories (Low / Moderate / High / Critical)."""
    df = df.copy()
    
    def to_level(score):
        if pd.isna(score):
            return np.nan
        pct = score * 100.0
        if pct <= 30.0:
            return 'Low'
        elif pct <= 60.0:
            return 'Moderate'
        elif pct <= 80.0:
            return 'High'
        else:
            return 'Critical'
            
    df['risk_level'] = df['normalized_deterioration_score'].apply(to_level)
    return df


def engineer_features_pipeline(df):
    """Run full feature engineering calculations sequentially."""
    df = add_sepsis_flags(df)
    df = compute_hrv_baseline_and_drop(df)
    df = compute_rolling_burden_features(df)
    df = assign_raw_deterioration_score(df)
    df = normalize_deterioration_score(df)
    df = assign_dashboard_risk_level(df)
    return df


def train_sepsis_regression_models(df_train, df_test, feature_cols):
    """Train Ridge, RF, and XGBoost/GBDT regressors using StratifiedGroupKFold on binned scores."""
    X_train_raw = df_train[feature_cols].values
    y_train = df_train['normalized_deterioration_score'].values
    groups_train = df_train['infant_id'].values
    
    X_test = df_test[feature_cols].values
    y_test = df_test['normalized_deterioration_score'].values
    
    # Ridge model requires scaling
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train_raw)
    X_test_scaled = scaler.transform(X_test)
    
    # Models initialization
    models = {
        'Ridge': Ridge(alpha=1.0, random_state=SEED),
        'RandomForest': RandomForestRegressor(n_estimators=200, max_depth=8, random_state=SEED, n_jobs=-1)
    }
    
    if HAS_XGB:
        models['XGBoost'] = XGBRegressor(n_estimators=200, max_depth=5, learning_rate=0.1, random_state=SEED, n_jobs=-1)
    else:
        models['HistGradientBoosting'] = HistGradientBoostingRegressor(max_iter=200, random_state=SEED)
        print("  Note: XGBoost not available, using HistGradientBoostingRegressor fallback.")
        
    # Set up StratifiedGroupKFold on binned continuous targets for fold stratification
    binned_y = pd.cut(y_train, bins=[-0.01, 0.3, 0.6, 0.8, 1.01], labels=[0, 1, 2, 3]).astype(int)
    cv = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED)
    
    results = []
    trained_models = {}
    
    for name, model in models.items():
        print(f"\n  Training {name} Regressor...")
        X_tr = X_train_scaled if name == 'Ridge' else X_train_raw
        X_te = X_test_scaled if name == 'Ridge' else X_test
        
        cv_mae = []
        cv_rmse = []
        cv_r2 = []
        
        for fold, (tr_idx, val_idx) in enumerate(cv.split(X_tr, binned_y, groups_train)):
            X_fold_tr, X_fold_val = X_tr[tr_idx], X_tr[val_idx]
            y_fold_tr, y_fold_val = y_train[tr_idx], y_train[val_idx]
            
            m_clone = clone(model)
            m_clone.fit(X_fold_tr, y_fold_tr)
            
            preds_val = m_clone.predict(X_fold_val)
            cv_mae.append(mean_absolute_error(y_fold_val, preds_val))
            cv_rmse.append(np.sqrt(mean_squared_error(y_fold_val, preds_val)))
            cv_r2.append(r2_score(y_fold_val, preds_val))
            
        print(f"    CV Mean: MAE={np.mean(cv_mae):.3f}, RMSE={np.mean(cv_rmse):.3f}, R2={np.mean(cv_r2):.3f}")
        
        # Fit on whole train set
        model.fit(X_tr, y_train)
        preds_test = model.predict(X_te)
        
        mae = mean_absolute_error(y_test, preds_test)
        rmse = np.sqrt(mean_squared_error(y_test, preds_test))
        r2 = r2_score(y_test, preds_test)
        
        print(f"    Test Set: MAE={mae:.3f}, RMSE={rmse:.3f}, R2={r2:.3f}")
        
        results.append({
            'algorithm': name,
            'test_mae': mae,
            'test_rmse': rmse,
            'test_r2': r2,
            'cv_mae_mean': np.mean(cv_mae),
            'cv_rmse_mean': np.mean(cv_rmse),
            'cv_r2_mean': np.mean(cv_r2)
        })
        trained_models[name] = (model, preds_test)
        
    return pd.DataFrame(results), trained_models, y_test, scaler


def evaluate_dashboard_levels(y_actual, y_predicted):
    """Convert scores to risk levels and evaluate classification metrics."""
    def to_level_cat(score):
        pct = score * 100.0
        if pct <= 30.0:
            return 0  # Low
        elif pct <= 60.0:
            return 1  # Moderate
        elif pct <= 80.0:
            return 2  # High
        else:
            return 3  # Critical

    act_levels = np.array([to_level_cat(y) for y in y_actual])
    pred_levels = np.array([to_level_cat(y) for y in y_predicted])
    
    acc = accuracy_score(act_levels, pred_levels)
    cm = confusion_matrix(act_levels, pred_levels, labels=[0, 1, 2, 3])
    
    target_names = ['Low', 'Moderate', 'High', 'Critical']
    # Filter targets actually present in actual levels
    present_classes = np.unique(act_levels)
    report = classification_report(
        act_levels, pred_levels,
        labels=present_classes,
        target_names=[target_names[c] for c in present_classes],
        zero_division=0
    )
    
    return acc, cm, report


def save_visualization_plots(y_test, best_preds, best_model, feature_cols, df_all, best_name):
    """Generate and save six premium research plots for model performance, distributions, and confusion matrices."""
    # 1. Feature Importance
    importances = None
    if hasattr(best_model, 'feature_importances_'):
        importances = best_model.feature_importances_
    elif hasattr(best_model, 'coef_'):
        importances = np.abs(best_model.coef_)
        
    if importances is not None:
        fi_df = pd.DataFrame({'feature': feature_cols, 'importance': importances}).sort_values('importance', ascending=False)
        fig, ax = plt.subplots(figsize=(10, 6))
        top = fi_df.head(15)
        ax.barh(range(len(top)), top['importance'].values, color='#8b5cf6')  # premium violet theme
        ax.set_yticks(range(len(top)))
        ax.set_yticklabels(top['feature'].values)
        ax.invert_yaxis()
        ax.set_title(f'Top 15 Features for Sepsis Risk Regressor ({best_name})', fontweight='bold', fontsize=12)
        ax.set_xlabel('Importance Value')
        plt.tight_layout()
        plt.savefig(BASE_DIR / 'sepsis_risk_feature_importance.png', dpi=150)
        plt.close()
        
    # 2. Actual vs Predicted Scores
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.scatter(y_test, best_preds, alpha=0.5, color='#3b82f6', edgecolors='k', linewidth=0.5)
    ax.plot([0, 1], [0, 1], 'r--', linewidth=2, label='Perfect Agreement')
    ax.set_xlabel('Actual Sepsis Risk Score')
    ax.set_ylabel('Predicted Sepsis Risk Score')
    ax.set_title('Sepsis Score Actual vs Predicted', fontweight='bold')
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    ax.legend()
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'sepsis_risk_regression_actual_vs_predicted.png', dpi=150)
    plt.close()
    
    # 3. Residual Plot
    residuals = y_test - best_preds
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.scatter(best_preds, residuals, alpha=0.5, color='#10b981', edgecolors='k', linewidth=0.5)
    ax.axhline(0, color='r', linestyle='--', linewidth=1.5)
    ax.set_xlabel('Predicted Sepsis Risk Score')
    ax.set_ylabel('Residual Error (Actual - Predicted)')
    ax.set_title('Residual Analysis of Best Regressor', fontweight='bold')
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'sepsis_risk_residuals.png', dpi=150)
    plt.close()
    
    # 4. Confusion Matrix of Dashboard Levels
    def to_level_cat(score):
        pct = score * 100.0
        if pct <= 30.0:
            return 0
        elif pct <= 60.0:
            return 1
        elif pct <= 80.0:
            return 2
        else:
            return 3
    act_lvls = [to_level_cat(y) for y in y_test]
    pred_lvls = [to_level_cat(y) for y in best_preds]
    cm = confusion_matrix(act_lvls, pred_lvls, labels=[0, 1, 2, 3])
    
    labels = ['Low', 'Moderate', 'High', 'Critical']
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(cm, cmap='Purples')
    ax.set_xticks([0, 1, 2, 3]); ax.set_yticks([0, 1, 2, 3])
    ax.set_xticklabels(labels); ax.set_yticklabels(labels)
    ax.set_xlabel('Predicted Risk Level'); ax.set_ylabel('Actual Risk Level')
    ax.set_title('Dashboard Risk Level Confusion Matrix', fontweight='bold')
    
    for i in range(4):
        for j in range(4):
            ax.text(j, i, str(cm[i, j]), ha='center', va='center',
                    color='white' if cm[i, j] > cm.max()/2 else 'black', fontsize=12)
    plt.colorbar(im)
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'sepsis_risk_level_confusion_matrix.png', dpi=150)
    plt.close()
    
    # 5. Continuous Deterioration Score Distribution
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.hist(df_all['normalized_deterioration_score'].dropna(), bins=12, color='#f59e0b', edgecolor='black', alpha=0.8)
    ax.set_xlabel('Normalized Deterioration Score')
    ax.set_ylabel('Count of Windows')
    ax.set_title('Distribution of Continuous Sepsis-Risk Scores', fontweight='bold')
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'sepsis_risk_score_distribution.png', dpi=150)
    plt.close()
    
    # 6. Bar Chart of Categorical Risk Levels
    fig, ax = plt.subplots(figsize=(7, 5))
    counts = df_all['risk_level'].value_counts()
    # Order nicely
    order = ['Low', 'Moderate', 'High', 'Critical']
    counts = counts.reindex(order).fillna(0)
    ax.bar(counts.index, counts.values, color=['#3b82f6', '#10b981', '#f59e0b', '#ef4444'], edgecolor='black', alpha=0.85)
    ax.set_ylabel('Count of Windows')
    ax.set_title('Distribution of Categorical Dashboard Risk Levels', fontweight='bold')
    for i, v in enumerate(counts.values):
        ax.text(i, v + 15, f"{int(v)}", ha='center', fontweight='bold')
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'sepsis_risk_label_distribution.png', dpi=150)
    plt.close()


def run_pipeline():
    """Main pipeline execution coordinating feature engineering and regressor training."""
    print("=" * 60)
    print("  Sepsis-Risk & Physiological Deterioration Pipeline")
    print("=" * 60)
    
    # Load dataset
    df_raw = load_dataset()
    
    # Step 1: Add synthetic temperature (continuous, infant-wise) on the raw dataset
    df_with_temp = add_synthetic_temperature(df_raw)
    
    # We will build and train two variants of the pipeline
    # Variant 1: Complete-Case (Primary MVP)
    # Variant 2: Imputed (Secondary)
    
    variants_outputs = {}
    
    for variant in ['complete_case', 'imputed']:
        print(f"\n{'='*50}")
        print(f"  RUNNING VARIANT: {variant.upper()}")
        print(f"{'='*50}")
        
        # Raw features before new custom engineering
        base_features = [
            c for c in df_raw.columns if c not in ['infant_id', 'window_idx', 'window_start_sec', 'window_end_sec', 'apnea_label']
        ]
        
        # Missing values filtering
        if variant == 'complete_case':
            # Drop rows containing NaNs in any base feature
            mask = ~df_with_temp[base_features].isnull().any(axis=1)
            df_prep = df_with_temp[mask].copy()
            print(f"  Complete-Case: Kept {len(df_prep)} / {len(df_with_temp)} rows (dropped {len(df_with_temp) - len(df_prep)} rows)")
            
            # Compute custom features on clean rows
            df_engineered = engineer_features_pipeline(df_prep)
            imputer = None
            
        else:  # imputed
            # Drop rows with >=10 NaN base features
            nan_counts = df_with_temp[base_features].isnull().sum(axis=1)
            mask = nan_counts < 10
            df_prep = df_with_temp[mask].copy()
            print(f"  Imputation: Kept {len(df_prep)} / {len(df_with_temp)} rows (dropped {len(df_with_temp) - len(df_prep)} rows with >= 10 NaNs)")
            
            # Split train and test before fitting imputer to prevent leakage
            df_tr_raw = df_prep[~df_prep['infant_id'].isin(TEST_INFANTS)].copy()
            df_te_raw = df_prep[df_prep['infant_id'].isin(TEST_INFANTS)].copy()
            
            imputer = SimpleImputer(strategy='median')
            
            # Fit/transform on train, transform on test
            df_tr_raw[base_features] = imputer.fit_transform(df_tr_raw[base_features])
            df_te_raw[base_features] = imputer.transform(df_te_raw[base_features])
            
            df_imputed = pd.concat([df_tr_raw, df_te_raw]).sort_index()
            
            # Compute custom features on imputed rows
            df_engineered = engineer_features_pipeline(df_imputed)
            
        # Perform splits for modeling
        test_mask = df_engineered['infant_id'].isin(TEST_INFANTS)
        df_test = df_engineered[test_mask].copy()
        df_train = df_engineered[~test_mask].copy()
        
        # Get active regressor features
        feature_cols = [c for c in df_engineered.columns if c not in EXCLUDE_COLS]
        print(f"  Feature count for training: {len(feature_cols)}")
        
        # Train and evaluate models
        comp_df, models_dict, y_test, scaler = train_sepsis_regression_models(df_train, df_test, feature_cols)
        
        # Select best model based on RMSE on Test Set
        best_row = comp_df.loc[comp_df['test_rmse'].idxmin()]
        best_name = best_row['algorithm']
        best_model, best_preds = models_dict[best_name]
        
        print(f"\n  --> BEST REGRESSOR FOR {variant.upper()}: {best_name} (RMSE = {best_row['test_rmse']:.4f}, R2 = {best_row['test_r2']:.4f})")
        
        # Evaluate categorical levels
        acc, cm, report = evaluate_dashboard_levels(y_test, best_preds)
        print(f"  Dashboard Classification Metrics ({best_name}):")
        print(f"    Categorical Accuracy: {acc:.3f}")
        print(report)
        
        # Store for serialization and final comparison
        variants_outputs[variant] = {
            'engineered_df': df_engineered,
            'model': best_model,
            'algorithm': best_name,
            'feature_cols': feature_cols,
            'imputer': imputer,
            'scaler': scaler,
            'comparison': comp_df,
            'best_row': best_row,
            'best_preds': best_preds,
            'y_test': y_test,
            'confusion_matrix': cm,
            'accuracy': acc,
            'report': report
        }
        
    # ==========================================
    # SAVE PIPELINE OUTPUT FILES
    # ==========================================
    
    # 1. Primary dataset saved to sepsis_risk_dataset.csv
    # We will output the complete case dataset with score as the main medical output
    primary_cc_df = variants_outputs['complete_case']['engineered_df']
    primary_cc_df.to_csv(BASE_DIR / 'sepsis_risk_dataset.csv', index=False)
    
    # 2. Save complete-case training dataset separately
    primary_cc_df.to_csv(BASE_DIR / 'sepsis_risk_training_dataset.csv', index=False)
    
    # 3. Model comparison table (combining complete case and imputed variants)
    comp_cc = variants_outputs['complete_case']['comparison'].copy()
    comp_cc['missing_data_strategy'] = 'complete_case'
    comp_imp = variants_outputs['imputed']['comparison'].copy()
    comp_imp['missing_data_strategy'] = 'imputed'
    
    final_comparison = pd.concat([comp_cc, comp_imp])
    final_comparison.to_csv(BASE_DIR / 'sepsis_regression_model_comparison.csv', index=False)
    
    # 4. Save the best primary regressor (Complete-Case)
    best_bundle = variants_outputs['complete_case']
    model_path = BASE_DIR / 'best_sepsis_risk_regressor.pkl'
    joblib.dump({
        'model': best_bundle['model'],
        'algorithm': best_bundle['algorithm'],
        'feature_cols': best_bundle['feature_cols'],
        'imputer': best_bundle['imputer'],
        'scaler': best_bundle['scaler'],
        'variant': 'complete_case'
    }, model_path)
    
    print(f"\nPrimary Sepsis Risk Regressor saved to {model_path}")
    
    # 5. Generate and Save Visualizations using the primary Complete-Case results
    save_visualization_plots(
        y_test=best_bundle['y_test'],
        best_preds=best_bundle['best_preds'],
        best_model=best_bundle['model'],
        feature_cols=best_bundle['feature_cols'],
        df_all=primary_cc_df,
        best_name=best_bundle['algorithm']
    )
    
    print("\nVisualizations successfully generated and saved.")
    print("=" * 60)
    print("Pipeline script completed successfully.")
    print("=" * 60)


if __name__ == '__main__':
    run_pipeline()
