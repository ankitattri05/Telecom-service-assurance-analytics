from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / 'results'

def test_expanding_folds_have_expected_windows_and_counts():
    d = pd.read_csv(RESULTS / 'expanding_window_validation.csv')
    assert set(d['Fold']) == {'2023_train_to_2024H1', 'expanding_to_2024H2'}
    for fold, n, breaches in [
        ('2023_train_to_2024H1', 3925, 400),
        ('expanding_to_2024H2', 3975, 404),
    ]:
        part = d[d.Fold == fold]
        assert (part.Validation_N == n).all()
        assert (part.Validation_Breaches == breaches).all()

def test_holdout_scorecard_contains_probability_and_capacity_metrics():
    d = pd.read_csv(RESULTS / 'holdout_metrics_2025_extended.csv')
    assert {'Vendor_MTTR_Profile', 'VendorTech_ID', 'category_x_severity', 'severity_only', 'category_only', 'prevalence'} <= set(d.Model)
    for col in ['Log_Loss', 'Brier_Skill_vs_prevalence', 'Top10_Recall', 'Top20_Recall']:
        assert col in d.columns
    row = d[d.Model == 'Vendor_MTTR_Profile'].iloc[0]
    assert 0.80 < row.ROC_AUC < 0.83
    assert 0.25 < row.PR_AUC < 0.31

def test_paired_bootstrap_delta_is_positive_vs_lookup_but_not_vendor_id():
    d = pd.read_csv(RESULTS / 'paired_site_cluster_bootstrap.csv', index_col=0)
    lookup = d.loc['delta_profile_minus_lookup']
    vendor = d.loc['delta_profile_minus_vendorID']
    assert lookup.CI_2_5 > 0
    assert vendor.CI_2_5 < 0 < vendor.CI_97_5
