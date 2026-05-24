"""
ML Pipeline Helper Functions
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
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import (accuracy_score, precision_score, recall_score,
                             f1_score, roc_auc_score, confusion_matrix,
                             classification_report, roc_curve)
try:
    from xgboost import XGBClassifier
    HAS_XGB = True
except ImportError:
    from sklearn.ensemble import HistGradientBoostingClassifier
    HAS_XGB = False

BASE_DIR = Path(__file__).parent
SEED = 42
TEST_INFANTS = ['infant3', 'infant7']
META_COLS = ['infant_id', 'window_idx', 'window_start_sec', 'window_end_sec', 'apnea_label']


def get_feature_cols(df):
    return [c for c in df.columns if c not in META_COLS]


def prepare_variant(df, variant_name, feature_cols):
    """Prepare imputed or complete-case variant."""
    print(f'\n--- Preparing {variant_name} ---')
    print(f'  Rows before filtering: {len(df)}')
    print(f'  Label dist before: {df["apnea_label"].value_counts().to_dict()}')

    if 'imputed' in variant_name:
        nan_counts = df[feature_cols].isnull().sum(axis=1)
        mask = nan_counts < 10
        df_out = df[mask].copy()
        dropped = len(df) - len(df_out)
        print(f'  Dropped {dropped} rows with >=10 NaN features')
    else:
        mask = ~df[feature_cols].isnull().any(axis=1)
        df_out = df[mask].copy()
        dropped = len(df) - len(df_out)
        print(f'  Dropped {dropped} rows with any NaN')

    print(f'  Rows after filtering: {len(df_out)}')
    print(f'  Label dist after: {df_out["apnea_label"].value_counts().to_dict()}')
    print(f'  Per infant:')
    for inf in sorted(df_out['infant_id'].unique()):
        counts = df_out[df_out['infant_id']==inf]['apnea_label'].value_counts().to_dict()
        print(f'    {inf}: {counts}')

    pre_after = df_out['apnea_label'].value_counts().get('pre_apnea', 0)
    pre_before = df['apnea_label'].value_counts().get('pre_apnea', 0)
    if pre_before > 0 and (pre_before - pre_after) / pre_before > 0.1:
        pct = (pre_before - pre_after) / pre_before * 100
        print(f'  WARNING: {pct:.1f}% of pre_apnea samples removed!')

    return df_out


def split_test_train(df, feature_cols):
    """Split into held-out test and train/CV sets."""
    test_mask = df['infant_id'].isin(TEST_INFANTS)
    df_test = df[test_mask].copy()
    df_train = df[~test_mask].copy()
    return df_train, df_test


def train_and_evaluate(df_train, df_test, feature_cols, variant_name, use_imputation):
    """Train LR, RF, XGB and return results."""
    X_train_raw = df_train[feature_cols].values
    y_train = (df_train['apnea_label'] == 'pre_apnea').astype(int).values
    groups_train = df_train['infant_id'].values

    X_test_raw = df_test[feature_cols].values
    y_test = (df_test['apnea_label'] == 'pre_apnea').astype(int).values

    # Imputation if needed
    imputer = None
    if use_imputation:
        imputer = SimpleImputer(strategy='median')
        X_train_imp = imputer.fit_transform(X_train_raw)
        X_test_imp = imputer.transform(X_test_raw)
    else:
        X_train_imp = X_train_raw.copy()
        X_test_imp = X_test_raw.copy()

    # Scaler for LR
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train_imp)
    X_test_scaled = scaler.transform(X_test_imp)

    # Scale pos weight
    n_neg = np.sum(y_train == 0)
    n_pos = max(np.sum(y_train == 1), 1)
    spw = n_neg / n_pos

    # Define models
    models = {
        'LogisticRegression': LogisticRegression(
            class_weight='balanced', max_iter=2000, random_state=SEED),
        'RandomForest': RandomForestClassifier(
            n_estimators=200, class_weight='balanced', random_state=SEED, n_jobs=-1),
    }
    if HAS_XGB:
        models['XGBoost'] = XGBClassifier(
            scale_pos_weight=spw, eval_metric='logloss',
            n_estimators=200, max_depth=5, learning_rate=0.1,
            random_state=SEED, use_label_encoder=False, verbosity=0)
    else:
        from sklearn.ensemble import HistGradientBoostingClassifier
        models['HistGradientBoosting'] = HistGradientBoostingClassifier(
            max_iter=200, random_state=SEED)
        print('  Note: Using HistGradientBoosting (XGBoost not available)')

    # CV setup
    cv = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED)

    results = []
    cv_results_all = []
    best_model = None
    best_model_name = ''
    best_f1 = -1

    for name, model in models.items():
        print(f'\n  Training {name}...')
        use_scaled = (name == 'LogisticRegression')
        X_tr = X_train_scaled if use_scaled else X_train_imp
        X_te = X_test_scaled if use_scaled else X_test_imp

        # Cross-validation
        cv_scores = {'accuracy': [], 'precision': [], 'recall': [], 'f1': [], 'roc_auc': []}
        for fold, (train_idx, val_idx) in enumerate(cv.split(X_tr, y_train, groups_train)):
            X_fold_tr, X_fold_val = X_tr[train_idx], X_tr[val_idx]
            y_fold_tr, y_fold_val = y_train[train_idx], y_train[val_idx]

            # For imputed variant, refit imputer per fold
            if use_imputation and not use_scaled:
                fold_imp = SimpleImputer(strategy='median')
                X_fold_tr = fold_imp.fit_transform(X_train_raw[train_idx])
                X_fold_val = fold_imp.transform(X_train_raw[val_idx])

            model_clone = _clone_model(name, spw)
            model_clone.fit(X_fold_tr, y_fold_tr)

            y_pred_val = model_clone.predict(X_fold_val)
            y_prob_val = model_clone.predict_proba(X_fold_val)[:, 1] if hasattr(model_clone, 'predict_proba') else y_pred_val.astype(float)

            cv_scores['accuracy'].append(accuracy_score(y_fold_val, y_pred_val))
            cv_scores['precision'].append(precision_score(y_fold_val, y_pred_val, zero_division=0))
            cv_scores['recall'].append(recall_score(y_fold_val, y_pred_val, zero_division=0))
            cv_scores['f1'].append(f1_score(y_fold_val, y_pred_val, zero_division=0))
            try:
                cv_scores['roc_auc'].append(roc_auc_score(y_fold_val, y_prob_val))
            except ValueError:
                cv_scores['roc_auc'].append(0.5)

            cv_results_all.append({
                'variant': variant_name, 'algorithm': name, 'fold': fold,
                **{k: cv_scores[k][-1] for k in cv_scores}
            })

        cv_means = {k: np.mean(v) for k, v in cv_scores.items()}
        print(f'    CV F1={cv_means["f1"]:.3f}, Recall={cv_means["recall"]:.3f}, AUC={cv_means["roc_auc"]:.3f}')

        # Final train on all train data
        model.fit(X_tr, y_train)
        y_pred = model.predict(X_te)
        y_prob = model.predict_proba(X_te)[:, 1] if hasattr(model, 'predict_proba') else y_pred.astype(float)

        acc = accuracy_score(y_test, y_pred)
        prec = precision_score(y_test, y_pred, zero_division=0)
        rec = recall_score(y_test, y_pred, zero_division=0)
        f1 = f1_score(y_test, y_pred, zero_division=0)
        try:
            auc = roc_auc_score(y_test, y_prob)
        except ValueError:
            auc = 0.5

        print(f'    Test: Acc={acc:.3f}, Prec={prec:.3f}, Rec={rec:.3f}, F1={f1:.3f}, AUC={auc:.3f}')
        print(f'    {classification_report(y_test, y_pred, target_names=["inter_apnea","pre_apnea"], zero_division=0)}')

        results.append({
            'variant': variant_name, 'algorithm': name,
            'accuracy': acc, 'precision_pre_apnea': prec,
            'recall_pre_apnea': rec, 'f1_pre_apnea': f1, 'roc_auc': auc,
            'cv_f1_mean': cv_means['f1'], 'cv_recall_mean': cv_means['recall'],
        })

        # Track best by F1
        if f1 > best_f1:
            best_f1 = f1
            best_model = model
            best_model_name = name
            best_y_prob = y_prob
            best_y_pred = y_pred

    return results, cv_results_all, best_model, best_model_name, best_y_prob, best_y_pred, y_test, imputer, scaler


def _clone_model(name, spw):
    if name == 'LogisticRegression':
        return LogisticRegression(class_weight='balanced', max_iter=2000, random_state=SEED)
    elif name == 'RandomForest':
        return RandomForestClassifier(n_estimators=200, class_weight='balanced', random_state=SEED, n_jobs=-1)
    elif name == 'XGBoost' and HAS_XGB:
        return XGBClassifier(scale_pos_weight=spw, eval_metric='logloss', n_estimators=200,
                             max_depth=5, learning_rate=0.1, random_state=SEED, use_label_encoder=False, verbosity=0)
    else:
        from sklearn.ensemble import HistGradientBoostingClassifier
        return HistGradientBoostingClassifier(max_iter=200, random_state=SEED)


def threshold_tuning(y_test, y_prob, variant_name):
    """Test multiple thresholds and return results."""
    rows = []
    for t in [0.3, 0.4, 0.5, 0.6, 0.7]:
        y_pred_t = (y_prob >= t).astype(int)
        rows.append({
            'variant': variant_name, 'threshold': t,
            'accuracy': accuracy_score(y_test, y_pred_t),
            'precision': precision_score(y_test, y_pred_t, zero_division=0),
            'recall': recall_score(y_test, y_pred_t, zero_division=0),
            'f1': f1_score(y_test, y_pred_t, zero_division=0),
        })
    df = pd.DataFrame(rows)
    best = df.loc[df['recall'].idxmax()]
    print(f'\n  Threshold tuning for {variant_name}:')
    print(df.to_string(index=False))
    print(f'  Best threshold (max recall): {best["threshold"]} -> recall={best["recall"]:.3f}, F1={best["f1"]:.3f}')
    return df, best['threshold']


def save_plots(y_test, y_pred, y_prob, feature_cols, model, variant_name):
    """Save confusion matrix, ROC curve, and feature importance."""
    # Confusion matrix
    cm = confusion_matrix(y_test, y_pred)
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(cm, cmap='Blues')
    ax.set_xticks([0, 1]); ax.set_yticks([0, 1])
    ax.set_xticklabels(['inter_apnea', 'pre_apnea'])
    ax.set_yticklabels(['inter_apnea', 'pre_apnea'])
    ax.set_xlabel('Predicted'); ax.set_ylabel('Actual')
    ax.set_title(f'Confusion Matrix - {variant_name}', fontweight='bold')
    for i in range(2):
        for j in range(2):
            ax.text(j, i, str(cm[i, j]), ha='center', va='center',
                    color='white' if cm[i, j] > cm.max()/2 else 'black', fontsize=16)
    plt.colorbar(im)
    plt.tight_layout()
    plt.savefig(BASE_DIR / f'{variant_name}_confusion_matrix.png', dpi=150)
    plt.close()

    # ROC curve
    try:
        fpr, tpr, _ = roc_curve(y_test, y_prob)
        auc_val = roc_auc_score(y_test, y_prob)
        fig, ax = plt.subplots(figsize=(7, 6))
        ax.plot(fpr, tpr, 'b-', linewidth=2, label=f'AUC = {auc_val:.3f}')
        ax.plot([0, 1], [0, 1], 'k--', alpha=0.5)
        ax.set_xlabel('False Positive Rate'); ax.set_ylabel('True Positive Rate')
        ax.set_title(f'ROC Curve - {variant_name}', fontweight='bold')
        ax.legend()
        plt.tight_layout()
        plt.savefig(BASE_DIR / f'{variant_name}_roc_curve.png', dpi=150)
        plt.close()
    except Exception:
        pass

    # Feature importance
    importances = None
    if hasattr(model, 'feature_importances_'):
        importances = model.feature_importances_
    elif hasattr(model, 'coef_'):
        importances = np.abs(model.coef_[0])

    if importances is not None:
        fi_df = pd.DataFrame({'feature': feature_cols, 'importance': importances})
        fi_df = fi_df.sort_values('importance', ascending=False)
        fi_df.to_csv(BASE_DIR / f'feature_importance_{variant_name}.csv', index=False)

        fig, ax = plt.subplots(figsize=(10, 8))
        top = fi_df.head(15)
        ax.barh(range(len(top)), top['importance'].values, color='#3b82f6')
        ax.set_yticks(range(len(top)))
        ax.set_yticklabels(top['feature'].values)
        ax.invert_yaxis()
        ax.set_title(f'Top 15 Features - {variant_name}', fontweight='bold')
        ax.set_xlabel('Importance')
        plt.tight_layout()
        plt.savefig(BASE_DIR / f'{variant_name}_feature_importance.png', dpi=150)
        plt.close()
        return fi_df
    return None
