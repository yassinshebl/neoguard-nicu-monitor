"""
ML Pipeline for Neonatal Apnea Prediction (Parts A, C, D)
==========================================================
Trains 4 model variants and compares them.

Run spo2_generator.py FIRST to create the SpO2 dataset.
Then run: python ml_pipeline.py
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import joblib
from pathlib import Path
from ml_pipeline_helpers import (
    BASE_DIR, SEED, TEST_INFANTS, META_COLS,
    get_feature_cols, prepare_variant, split_test_train,
    train_and_evaluate, threshold_tuning, save_plots
)

np.random.seed(SEED)


def run_variant(df_full, variant_name, use_imputation):
    """Run a complete model variant pipeline."""
    print(f'\n{"="*60}')
    print(f'  {variant_name.upper()}')
    print(f'{"="*60}')

    feature_cols = get_feature_cols(df_full)
    df_prep = prepare_variant(df_full, variant_name, feature_cols)
    df_train, df_test = split_test_train(df_prep, feature_cols)

    print(f'\n  Train set: {len(df_train)} rows ({df_train["apnea_label"].value_counts().to_dict()})')
    print(f'  Test set:  {len(df_test)} rows ({df_test["apnea_label"].value_counts().to_dict()})')

    # Train and evaluate
    (results, cv_results, best_model, best_name,
     best_prob, best_pred, y_test, imputer, scaler) = train_and_evaluate(
        df_train, df_test, feature_cols, variant_name, use_imputation)

    # Save results
    pd.DataFrame(results).to_csv(BASE_DIR / f'{variant_name}_results.csv', index=False)
    pd.DataFrame(cv_results).to_csv(BASE_DIR / f'{variant_name}_cv_results.csv', index=False)

    # Threshold tuning
    thresh_df, best_thresh = threshold_tuning(y_test, best_prob, variant_name)
    thresh_df.to_csv(BASE_DIR / f'{variant_name}_threshold_tuning.csv', index=False)

    # Save best model
    model_path = BASE_DIR / f'best_{variant_name}.pkl'
    joblib.dump({
        'model': best_model, 'algorithm': best_name,
        'feature_cols': feature_cols, 'imputer': imputer, 'scaler': scaler,
        'variant': variant_name, 'threshold': best_thresh,
    }, model_path)
    print(f'\n  Best model ({best_name}) saved: {model_path}')

    # Save plots
    fi_df = save_plots(y_test, best_pred, best_prob, feature_cols, best_model, variant_name)

    return {
        'results': results, 'cv_results': cv_results,
        'best_name': best_name, 'best_prob': best_prob,
        'y_test': y_test, 'threshold': best_thresh,
        'rows_before': len(df_full), 'rows_used': len(df_prep),
        'fi_df': fi_df, 'feature_cols': feature_cols,
    }


def create_comparison(all_outputs):
    """Part D: Create comparison tables and plots."""
    print(f'\n{"="*60}')
    print('  PART D: MODEL COMPARISON')
    print(f'{"="*60}')

    # Final comparison CSV containing all trained algorithms
    comparison_rows = []
    for vname, out in all_outputs.items():
        for r in out['results']:
            model_ver = 'Model1' if 'model1' in vname else 'Model2'
            feat_set = 'HR+HRV+RR+Brady+Pause' if 'model1' in vname else 'HR+HRV+RR+Brady+Pause+SpO2'
            strategy = 'imputed' if 'imputed' in vname else 'complete_case'
            comparison_rows.append({
                'pipeline_name': vname,
                'model_version': model_ver,
                'feature_set': feat_set,
                'missing_data_strategy': strategy,
                'algorithm': r['algorithm'],
                'is_best_of_variant': r['algorithm'] == out['best_name'],
                'rows_before_filtering': out['rows_before'],
                'rows_used': out['rows_used'],
                'rows_dropped': out['rows_before'] - out['rows_used'],
                'accuracy': r['accuracy'],
                'precision_pre_apnea': r['precision_pre_apnea'],
                'recall_pre_apnea': r['recall_pre_apnea'],
                'f1_pre_apnea': r['f1_pre_apnea'],
                'roc_auc': r['roc_auc'],
                'cv_f1_mean': r['cv_f1_mean'],
                'cv_recall_mean': r['cv_recall_mean'],
                'selected_threshold': out['threshold'] if r['algorithm'] == out['best_name'] else np.nan,
                'test_infants': ','.join(TEST_INFANTS),
            })

    comp_df = pd.DataFrame(comparison_rows)
    comp_df.to_csv(BASE_DIR / 'final_all_model_comparison.csv', index=False)
    print('\nFinal Model Comparison (All Algorithms):')
    print(comp_df[['pipeline_name', 'algorithm', 'recall_pre_apnea',
                    'f1_pre_apnea', 'roc_auc', 'cv_f1_mean', 'is_best_of_variant']].to_string(index=False))

    # Missing data strategy comparison (all algorithms)
    comp_df.to_csv(BASE_DIR / 'missing_data_strategy_comparison.csv', index=False)

    # Filter for the best algorithm in each variant for variant-level summary plots
    best_comp_df = comp_df[comp_df['is_best_of_variant']].copy()
    names = best_comp_df['pipeline_name'].values

    # Grouped comparison bar chart (LR vs RF vs XGB side-by-side)
    fig, axes = plt.subplots(1, 3, figsize=(20, 6))
    variants = ['model1_imputed', 'model1_complete_case', 'model2_imputed', 'model2_complete_case']
    algorithms = ['LogisticRegression', 'RandomForest', 'XGBoost']
    colors_dict = {'LogisticRegression': '#3b82f6', 'RandomForest': '#22c55e', 'XGBoost': '#f59e0b'}
    
    x = np.arange(len(variants))
    width = 0.25
    
    for ax, metric, title in zip(axes,
        ['recall_pre_apnea', 'f1_pre_apnea', 'roc_auc'],
        ['Pre-Apnea Recall', 'Pre-Apnea F1', 'ROC-AUC']):
        
        for i, algo in enumerate(algorithms):
            subset = comp_df[comp_df['algorithm'] == algo]
            vals = []
            for var in variants:
                val_row = subset[subset['pipeline_name'] == var]
                if len(val_row) > 0:
                    vals.append(val_row[metric].values[0])
                else:
                    vals.append(0.0)
            rects = ax.bar(x + (i - 1) * width, vals, width, label=algo, color=colors_dict[algo], alpha=0.85)
            # Add labels on top of bars
            for rect in rects:
                h = rect.get_height()
                ax.text(rect.get_x() + rect.get_width()/2., h + 0.01,
                        f'{h:.3f}', ha='center', va='bottom', fontsize=8)
                
        ax.set_xticks(x)
        ax.set_xticklabels(variants, rotation=15, ha='right', fontsize=9)
        ax.set_title(title, fontweight='bold')
        ax.set_ylim(0, 1.1)
        ax.legend(fontsize=8)
        
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'final_all_model_metric_comparison.png', dpi=150, bbox_inches='tight')
    plt.close()

    # Model1 vs Model2 metrics (using best model of each variant)
    fig, ax = plt.subplots(figsize=(10, 6))
    metrics = ['recall_pre_apnea', 'f1_pre_apnea', 'roc_auc']
    x_metrics = np.arange(len(metrics))
    w = 0.18
    for i, (_, row) in enumerate(best_comp_df.iterrows()):
        vals = [row[m] for m in metrics]
        ax.bar(x_metrics + i*w, vals, w, label=f"{row['pipeline_name']} ({row['algorithm']})", alpha=0.85)
    ax.set_xticks(x_metrics + w*1.5)
    ax.set_xticklabels(['Recall', 'F1', 'ROC-AUC'])
    ax.set_title('Model 1 vs Model 2 Comparison (Best Algorithms)', fontweight='bold')
    ax.legend(fontsize=8)
    ax.set_ylim(0, 1)
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'model1_vs_model2_metrics.png', dpi=150)
    plt.close()

    # Missing strategy comparison (using best model of each variant)
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    for i, model_ver in enumerate(['Model1', 'Model2']):
        sub = best_comp_df[best_comp_df['model_version'] == model_ver]
        if len(sub) == 0:
            continue
        x_pos = np.arange(len(sub))
        axes[i].bar(x_pos - 0.15, sub['recall_pre_apnea'], 0.3, label='Recall', color='#ef4444')
        axes[i].bar(x_pos + 0.15, sub['f1_pre_apnea'], 0.3, label='F1', color='#3b82f6')
        axes[i].set_xticks(x_pos)
        axes[i].set_xticklabels(sub['missing_data_strategy'])
        axes[i].set_title(f'{model_ver}: Imputed vs Complete-Case (Best)', fontweight='bold')
        axes[i].legend()
        axes[i].set_ylim(0, 1)
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'missing_strategy_metric_comparison.png', dpi=150)
    plt.close()

    # Sample count comparison (using best_comp_df)
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.bar(names, best_comp_df['rows_used'], color=['#22c55e' if 'model1' in n else '#3b82f6' for n in names])
    ax.set_title('Sample Count by Pipeline', fontweight='bold')
    ax.set_ylabel('Rows Used')
    for i, v in enumerate(best_comp_df['rows_used']):
        ax.text(i, v + 10, str(v), ha='center')
    plt.xticks(rotation=15, ha='right')
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'missing_strategy_sample_count_comparison.png', dpi=150)
    plt.close()

    # Pre-apnea recall comparison (using best_comp_df)
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.bar(names, best_comp_df['recall_pre_apnea'],
           color=['#22c55e' if 'model1' in n else '#3b82f6' for n in names])
    ax.set_title('Pre-Apnea Recall by Pipeline', fontweight='bold')
    ax.set_ylabel('Recall')
    ax.set_ylim(0, 1)
    for i, v in enumerate(best_comp_df['recall_pre_apnea']):
        ax.text(i, v + 0.02, f'{v:.3f}', ha='center')
    plt.xticks(rotation=15, ha='right')
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'missing_strategy_pre_apnea_recall_comparison.png', dpi=150)
    plt.close()

    # Combined ROC curves (best algorithm of each variant)
    fig, ax = plt.subplots(figsize=(8, 7))
    from sklearn.metrics import roc_curve as rc
    from sklearn.metrics import roc_auc_score
    colors_roc = ['#22c55e', '#16a34a', '#3b82f6', '#2563eb']
    for i, (vname, out) in enumerate(all_outputs.items()):
        try:
            fpr, tpr, _ = rc(out['y_test'], out['best_prob'])
            auc_val = roc_auc_score(out['y_test'], out['best_prob'])
            ax.plot(fpr, tpr, color=colors_roc[i % len(colors_roc)],
                    linewidth=2, label=f'{vname} ({out["best_name"]}, AUC={auc_val:.3f})')
        except Exception:
            pass
    ax.plot([0, 1], [0, 1], 'k--', alpha=0.5)
    ax.set_xlabel('FPR'); ax.set_ylabel('TPR')
    ax.set_title('ROC Curves - Best Pipeline Models', fontweight='bold')
    ax.legend(fontsize=8)
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'model1_vs_model2_roc_curves.png', dpi=150)
    plt.close()

    # Combined confusion matrices (best algorithm of each variant)
    fig, axes = plt.subplots(1, len(all_outputs), figsize=(5*len(all_outputs), 5))
    if len(all_outputs) == 1:
        axes = [axes]
    from sklearn.metrics import confusion_matrix as cm_func
    for i, (vname, out) in enumerate(all_outputs.items()):
        y_pred_t = (out['best_prob'] >= out['threshold']).astype(int)
        cm = cm_func(out['y_test'], y_pred_t)
        im = axes[i].imshow(cm, cmap='Blues')
        axes[i].set_title(f"{vname}\n({out['best_name']})", fontsize=9, fontweight='bold')
        axes[i].set_xticks([0,1]); axes[i].set_yticks([0,1])
        axes[i].set_xticklabels(['inter', 'pre'], fontsize=8)
        axes[i].set_yticklabels(['inter', 'pre'], fontsize=8)
        for r in range(2):
            for c in range(2):
                axes[i].text(c, r, str(cm[r,c]), ha='center', va='center',
                           color='white' if cm[r,c] > cm.max()/2 else 'black')
    plt.suptitle('Confusion Matrices - Best Pipeline Models', fontweight='bold')
    plt.tight_layout()
    plt.savefig(BASE_DIR / 'model1_vs_model2_confusion_matrices.png', dpi=150)
    plt.close()

    print('\n  All comparison plots saved.')
    return comp_df


def print_interpretation(comp_df, all_outputs):
    """Print final student-friendly interpretation."""
    print(f'\n{"="*60}')
    print('  FINAL INTERPRETATION')
    print(f'{"="*60}')

    # Let's find the absolute best row in terms of recall on test set
    best_row = comp_df.loc[comp_df['recall_pre_apnea'].idxmax()]
    print(f'\n  RECOMMENDED MODEL: {best_row["pipeline_name"]}')
    print(f'    Algorithm: {best_row["algorithm"]}')
    print(f'    Pre-apnea Recall: {best_row["recall_pre_apnea"]:.3f}')
    print(f'    Pre-apnea F1: {best_row["f1_pre_apnea"]:.3f}')
    print(f'    ROC-AUC: {best_row["roc_auc"]:.3f}')
    
    # Note that only the variant's best overall algorithm had threshold tuning stored in the output dict
    variant_best = all_outputs[best_row['pipeline_name']]
    print(f'    Variant Best Algorithm: {variant_best["best_name"]}')
    print(f'    Selected Threshold: {variant_best["threshold"]}')

    # Model 1 vs Model 2 comparison using best algorithm of each version
    best_comp_df = comp_df[comp_df['is_best_of_variant']].copy()
    m1 = best_comp_df[best_comp_df['model_version'] == 'Model1']
    m2 = best_comp_df[best_comp_df['model_version'] == 'Model2']
    if len(m1) > 0 and len(m2) > 0:
        m1_best = m1.loc[m1['recall_pre_apnea'].idxmax()]
        m2_best = m2.loc[m2['recall_pre_apnea'].idxmax()]
        if m2_best['recall_pre_apnea'] > m1_best['recall_pre_apnea']:
            print(f'\n  Model 2 (with SpO2) IMPROVED recall vs Model 1:')
            print(f'    Model 1 best recall: {m1_best["recall_pre_apnea"]:.3f} ({m1_best["algorithm"]})')
            print(f'    Model 2 best recall: {m2_best["recall_pre_apnea"]:.3f} ({m2_best["algorithm"]})')
        else:
            print(f'\n  Model 1 (without SpO2) had equal or better recall:')
            print(f'    Model 1 best recall: {m1_best["recall_pre_apnea"]:.3f} ({m1_best["algorithm"]})')
            print(f'    Model 2 best recall: {m2_best["recall_pre_apnea"]:.3f} ({m2_best["algorithm"]})')

    # Imputed vs complete-case using best_comp_df
    for mv in ['Model1', 'Model2']:
        sub = best_comp_df[best_comp_df['model_version'] == mv]
        if len(sub) < 2:
            continue
        imp = sub[sub['missing_data_strategy'] == 'imputed'].iloc[0] if len(sub[sub['missing_data_strategy']=='imputed']) > 0 else None
        cc = sub[sub['missing_data_strategy'] == 'complete_case'].iloc[0] if len(sub[sub['missing_data_strategy']=='complete_case']) > 0 else None
        if imp is not None and cc is not None:
            print(f'\n  {mv} missing-data comparison:')
            print(f'    Imputed:       {imp["rows_used"]} rows, recall={imp["recall_pre_apnea"]:.3f} ({imp["algorithm"]})')
            print(f'    Complete-case: {cc["rows_used"]} rows, recall={cc["recall_pre_apnea"]:.3f} ({cc["algorithm"]})')
            dropped_pct = (imp['rows_before_filtering'] - cc['rows_used']) / imp['rows_before_filtering'] * 100
            print(f'    Complete-case dropped {dropped_pct:.1f}% of original rows')

    # Specifically print XGBoost results for Model 2 comparison
    xgb_m2 = comp_df[(comp_df['algorithm'] == 'XGBoost') & (comp_df['model_version'] == 'Model2')]
    if len(xgb_m2) > 0:
        print(f'\n  XGBoost performance on Model 2 (with SpO2):')
        for _, row in xgb_m2.iterrows():
            print(f'    Strategy: {row["missing_data_strategy"]:<13} | Recall: {row["recall_pre_apnea"]:.3f} | F1: {row["f1_pre_apnea"]:.3f} | AUC: {row["roc_auc"]:.3f} | CV F1: {row["cv_f1_mean"]:.3f}')

    # Feature importance
    for vname, out in all_outputs.items():
        if out['fi_df'] is not None:
            top5 = out['fi_df'].head(5)['feature'].tolist()
            print(f'\n  {vname} top 5 features: {top5}')


def main():
    print('='*60)
    print('Neonatal Apnea Prediction ML Pipeline')
    print('='*60)

    # ── Print test infant info ──
    df_m1 = pd.read_csv(BASE_DIR / 'apnea_training_dataset_real_grounded.csv')
    print(f'\nFixed test infants: {TEST_INFANTS}')
    for inf in TEST_INFANTS:
        counts = df_m1[df_m1['infant_id']==inf]['apnea_label'].value_counts().to_dict()
        print(f'  {inf}: {counts}')
    test_mask = df_m1['infant_id'].isin(TEST_INFANTS)
    print(f'  Combined test: {df_m1[test_mask]["apnea_label"].value_counts().to_dict()}')
    print(f'  Train/CV: {df_m1[~test_mask]["apnea_label"].value_counts().to_dict()}')

    all_outputs = {}

    # ── PART A: Model 1 ──
    print(f'\n\n{"#"*60}')
    print('  PART A: MODEL 1 - REAL-GROUNDED FEATURES')
    print(f'{"#"*60}')

    # Step 1: Inspect
    print(f'\nDataset shape: {df_m1.shape}')
    print(f'Columns: {list(df_m1.columns)}')
    print(f'Labels: {df_m1["apnea_label"].value_counts().to_dict()}')
    print(f'Missing values:\n{df_m1.isnull().sum()[df_m1.isnull().sum()>0]}')
    print(f'Samples per infant:\n{df_m1.groupby("infant_id").size()}')

    # Variant A: Imputed
    all_outputs['model1_imputed'] = run_variant(df_m1.copy(), 'model1_imputed', use_imputation=True)

    # Variant B: Complete-case
    all_outputs['model1_complete_case'] = run_variant(df_m1.copy(), 'model1_complete_case', use_imputation=False)

    # ── PART C: Model 2 ──
    print(f'\n\n{"#"*60}')
    print('  PART C: MODEL 2 - SPO2-ENHANCED FEATURES')
    print(f'{"#"*60}')

    df_m2 = pd.read_csv(BASE_DIR / 'apnea_training_dataset_with_spo2.csv')
    print(f'\nDataset shape: {df_m2.shape}')
    print(f'Labels: {df_m2["apnea_label"].value_counts().to_dict()}')
    print(f'SpO2 columns present: {[c for c in df_m2.columns if "spo2" in c.lower() or "desat" in c.lower()]}')

    # Variant A: Imputed
    all_outputs['model2_imputed'] = run_variant(df_m2.copy(), 'model2_imputed', use_imputation=True)

    # Variant B: Complete-case
    all_outputs['model2_complete_case'] = run_variant(df_m2.copy(), 'model2_complete_case', use_imputation=False)

    # ── PART D: Comparison ──
    comp_df = create_comparison(all_outputs)
    print_interpretation(comp_df, all_outputs)

    # Print all output files
    print(f'\n{"="*60}')
    print('  ALL GENERATED FILES')
    print(f'{"="*60}')
    import os
    for f in sorted(os.listdir(BASE_DIR)):
        if f.endswith(('.csv', '.pkl', '.png')) and ('model' in f or 'missing' in f or 'final_all_model' in f or 'feature_importance' in f):
            size = os.path.getsize(BASE_DIR / f)
            print(f'  {f} ({size:,} bytes)')

    print(f'\n{"="*60}')
    print('Pipeline complete!')
    print(f'{"="*60}')


if __name__ == '__main__':
    main()
