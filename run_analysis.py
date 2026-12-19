"""
Reproducible, leakage-conscious SLA breach modelling demonstration.
Run from project root:
python DataScience/scripts/run_analysis.py --data-dir .
Inputs are the existing project CSVs; no source data is modified.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (roc_auc_score, average_precision_score,
    brier_score_loss, precision_recall_curve, precision_score, recall_score, f1_score)
from sklearn.calibration import calibration_curve

APPROVED_FEATURES = ["Fault_Category", "Severity", "Vendor_MTTR_Profile"]
FORBIDDEN_OUTCOME_FIELDS = [
    "Resolution_Type", "Resolution_Minutes", "SLA_Target_Minutes", "SLA_Breach",
    "Escalation", "Dispatch_Required", "Dispatch_Cost", "Estimated_Operational_Cost",
    "Estimated_Service_Impact_Cost", "Estimated_Total_Incident_Cost", "Repeat_Fault",
    "Customers_Impacted"
]
SITE_NEGATIVE_CONTROL_FEATURES = [
    "Sampling_Probability", "Sampling_Weight", "Customer_Base",
    "Site_Criticality", "Site_Type", "Power_Backup", "Zone"
]

def load_data(data_dir: Path):
    fact = pd.read_csv(data_dir / "Fact_Incident.csv")
    site = pd.read_csv(data_dir / "Dim_Site.csv")
    fault = pd.read_csv(data_dir / "Dim_Fault.csv")
    vendor = pd.read_csv(data_dir / "Dim_VendorTechnology.csv")
    return fact, site, fault, vendor

def validate_inputs(fact, site, fault, vendor):
    assert len(fact) == 25_000, f"Expected 25,000 incidents, got {len(fact)}"
    assert fact["Incident_ID"].is_unique
    assert site["Site_ID"].is_unique and len(site) == 650
    assert fault["Fault_ID"].is_unique
    assert vendor["VendorTech_ID"].is_unique
    assert fact["Site_ID"].isin(site["Site_ID"]).all()
    assert fact["Fault_ID"].isin(fault["Fault_ID"]).all()
    assert fact["VendorTech_ID"].isin(vendor["VendorTech_ID"]).all()
    fault_check = fact[["Fault_ID", "Fault_Category"]].merge(
        fault[["Fault_ID", "Fault_Category"]], on="Fault_ID",
        suffixes=("_fact", "_dimension"), validate="many_to_one")
    assert (fault_check.Fault_Category_fact == fault_check.Fault_Category_dimension).all()
    vendor_check = fact[["VendorTech_ID", "Vendor_MTTR_Profile"]].merge(
        vendor[["VendorTech_ID", "Vendor_MTTR_Profile"]], on="VendorTech_ID",
        suffixes=("_fact", "_dimension"), validate="many_to_one")
    assert np.allclose(vendor_check.Vendor_MTTR_Profile_fact,
                       vendor_check.Vendor_MTTR_Profile_dimension)
    merged = fact.merge(site[["Site_ID"] + SITE_NEGATIVE_CONTROL_FEATURES],
                        on="Site_ID", validate="many_to_one")
    assert len(merged) == len(fact)
    assert fact["SLA_Breach"].isin(["Yes", "No"]).all()
    return merged

def make_model(kind="logistic"):
    cats = ["Fault_Category", "Severity"]
    nums = ["Vendor_MTTR_Profile"]
    prep = ColumnTransformer([
        ("categorical", OneHotEncoder(handle_unknown="ignore"), cats),
        ("numeric", StandardScaler(), nums)
    ])
    if kind == "logistic":
        estimator = LogisticRegression(max_iter=2000, random_state=42)
    elif kind == "random_forest":
        estimator = RandomForestClassifier(
            n_estimators=500, min_samples_leaf=20, max_features="sqrt",
            random_state=42, n_jobs=-1
        )
    else:
        raise ValueError(kind)
    return Pipeline([("preprocess", prep), ("model", estimator)])

def best_f1_threshold(y, p):
    precision, recall, thresholds = precision_recall_curve(y, p)
    f1 = 2 * precision[:-1] * recall[:-1] / (precision[:-1] + recall[:-1] + 1e-12)
    idx = int(np.nanargmax(f1))
    return float(thresholds[idx])

def lookup_scores(train, evaluation, columns):
    rates = train.groupby(columns).SLA_Breach_Flag.mean()
    fallback = train.SLA_Breach_Flag.mean()
    if len(columns) == 1:
        return evaluation[columns[0]].map(rates.to_dict()).fillna(fallback).to_numpy()
    mapping = rates.to_dict()
    keys = map(tuple, evaluation[columns].itertuples(index=False, name=None))
    return np.array([mapping.get(key, fallback) for key in keys], dtype=float)

def score_metrics(y, p, threshold=None):
    out = {
        "ROC_AUC": roc_auc_score(y, p),
        "PR_AUC": average_precision_score(y, p),
        "Brier": brier_score_loss(y, p)
    }
    if threshold is not None:
        pred = p >= threshold
        out.update({
            "Threshold_selected_on_2024": threshold,
            "Precision": precision_score(y, pred, zero_division=0),
            "Recall": recall_score(y, pred, zero_division=0),
            "F1": f1_score(y, pred, zero_division=0)
        })
    return out

def cluster_bootstrap(test, predictions, n_boot=500, seed=42):
    rng = np.random.default_rng(seed)
    groups = {site_id: group.index.to_numpy() for site_id, group in test.groupby("Site_ID")}
    site_ids = np.array(list(groups))
    position = {idx: pos for pos, idx in enumerate(test.index)}
    output = []
    for name, p in predictions.items():
        samples = []
        for _ in range(n_boot):
            sampled_sites = rng.choice(site_ids, size=len(site_ids), replace=True)
            idx = np.concatenate([groups[s] for s in sampled_sites])
            pos = np.array([position[i] for i in idx])
            yb, pb = test.loc[idx, "SLA_Breach_Flag"].to_numpy(), p[pos]
            samples.append([
                roc_auc_score(yb, pb), average_precision_score(yb, pb),
                brier_score_loss(yb, pb)
            ])
        arr = np.asarray(samples)
        for j, metric in enumerate(["ROC_AUC", "PR_AUC", "Brier"]):
            output.append({"Model": name, "Metric": metric,
                "CI_2.5": np.quantile(arr[:, j], .025),
                "CI_97.5": np.quantile(arr[:, j], .975)})
    return pd.DataFrame(output)

def run(data_dir: Path, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "figures").mkdir(exist_ok=True)
    fact, site, fault, vendor = load_data(data_dir)
    joined = validate_inputs(fact, site, fault, vendor)
    d = joined.copy()
    d["Date"] = pd.to_datetime(d["Date_ID"].astype(str), format="%Y%m%d")
    d["Year"] = d.Date.dt.year
    d["SLA_Breach_Flag"] = (d.SLA_Breach == "Yes").astype(int)
    assert set(d.Year.unique()) == {2023, 2024, 2025}

    # Chronological development and validation; 2025 remains untouched until final scoring.
    train23 = d[d.Year == 2023].copy()
    valid24 = d[d.Year == 2024].copy()
    train24 = d[d.Year <= 2024].copy()
    test25 = d[d.Year == 2025].copy()

    val_predictions, test_predictions, thresholds = {}, {}, {}
    for kind in ["logistic", "random_forest"]:
        model = make_model(kind).fit(train23[APPROVED_FEATURES], train23.SLA_Breach_Flag)
        p_val = model.predict_proba(valid24[APPROVED_FEATURES])[:, 1]
        thresholds[kind] = best_f1_threshold(valid24.SLA_Breach_Flag, p_val)
        final_model = make_model(kind).fit(train24[APPROVED_FEATURES], train24.SLA_Breach_Flag)
        test_predictions[kind] = final_model.predict_proba(test25[APPROVED_FEATURES])[:, 1]
        val_predictions[kind] = p_val

    test_predictions["category_severity_lookup"] = lookup_scores(
        train24, test25, ["Fault_Category", "Severity"])
    test_predictions["category_lookup"] = lookup_scores(train24, test25, ["Fault_Category"])
    test_predictions["severity_lookup"] = lookup_scores(train24, test25, ["Severity"])
    test_predictions["prevalence_baseline"] = np.repeat(train24.SLA_Breach_Flag.mean(), len(test25))

    rows = []
    for name, p in test_predictions.items():
        threshold = thresholds.get(name)
        rows.append({"Model": name, **score_metrics(test25.SLA_Breach_Flag, p, threshold)})
    metrics = pd.DataFrame(rows)
    metrics.to_csv(out_dir / "holdout_metrics_2025.csv", index=False)

    # Negative control: site-generation/context fields only. Not a candidate production model.
    cats = [c for c in SITE_NEGATIVE_CONTROL_FEATURES if d[c].dtype == "object"]
    nums = [c for c in SITE_NEGATIVE_CONTROL_FEATURES if c not in cats]
    site_prep = ColumnTransformer([
        ("categorical", OneHotEncoder(handle_unknown="ignore"), cats),
        ("numeric", StandardScaler(), nums)
    ])
    negative_control = Pipeline([
        ("preprocess", site_prep),
        ("model", LogisticRegression(max_iter=2000, random_state=42))
    ]).fit(train24[SITE_NEGATIVE_CONTROL_FEATURES], train24.SLA_Breach_Flag)
    p_negative = negative_control.predict_proba(test25[SITE_NEGATIVE_CONTROL_FEATURES])[:, 1]
    neg_metrics = pd.DataFrame([{
        "Model": "site_negative_control_only",
        **score_metrics(test25.SLA_Breach_Flag, p_negative)
    }])
    neg_metrics.to_csv(out_dir / "negative_control_metrics_2025.csv", index=False)

    # Site-level sampling mechanism audit.
    incident_counts = fact.groupby("Site_ID").size().rename("Incident_Count")
    site_audit = site.set_index("Site_ID").join(incident_counts)
    corr = site_audit[["Incident_Count", "Sampling_Probability",
                       "Sampling_Weight", "Customer_Base"]].corr()
    corr.to_csv(out_dir / "site_sampling_correlations.csv")

    # Site-cluster bootstrap confidence intervals for holdout ranking/calibration metrics.
    boot = cluster_bootstrap(test25, {
        "logistic": test_predictions["logistic"],
        "random_forest": test_predictions["random_forest"],
        "category_severity_lookup": test_predictions["category_severity_lookup"]
    })
    boot.to_csv(out_dir / "site_cluster_bootstrap_ci.csv", index=False)

    # Calibration table for logistic regression (fixed bins).
    frac, mean_pred = calibration_curve(
        test25.SLA_Breach_Flag, test_predictions["logistic"],
        n_bins=10, strategy="quantile"
    )
    pd.DataFrame({"Mean_Predicted_Risk": mean_pred, "Observed_Breach_Rate": frac
    }).to_csv(out_dir / "logistic_calibration_2025.csv", index=False)

    # Plots
    fig, ax = plt.subplots(figsize=(8, 5))
    order = ["prevalence_baseline", "severity_lookup", "category_lookup",
             "category_severity_lookup", "logistic", "random_forest"]
    m = metrics.set_index("Model").reindex(order)
    ax.bar(m.index, m["PR_AUC"])
    ax.axhline(test25.SLA_Breach_Flag.mean(), linestyle="--", label="2025 prevalence")
    ax.set_ylabel("Average precision (PR-AUC)")
    ax.set_title("2025 chronological holdout: model comparison")
    ax.tick_params(axis="x", rotation=25)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "figures" / "holdout_pr_auc.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 6))
    ax.plot([0, 1], [0, 1], linestyle="--", label="Ideal calibration")
    ax.plot(mean_pred, frac, marker="o", label="Logistic regression")
    ax.set_xlabel("Mean predicted probability")
    ax.set_ylabel("Observed breach rate")
    ax.set_title("Logistic regression calibration (2025)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "figures" / "logistic_calibration.png", dpi=180)
    plt.close(fig)

    # Full model scorecard includes the validation-selected threshold only for fitted models.
    scorecard = {
        "row_counts": {"2023": len(train23), "2024_validation": len(valid24),
                       "2023_2024_development": len(train24), "2025_holdout": len(test25),
                       "sites": int(site.Site_ID.nunique())},
        "breach_prevalence": {str(y): float(d.loc[d.Year == y, "SLA_Breach_Flag"].mean())
                              for y in [2023, 2024, 2025]},
        "thresholds_selected_on_2024": thresholds,
        "approved_features": APPROVED_FEATURES,
        "excluded_outcome_fields": FORBIDDEN_OUTCOME_FIELDS,
        "negative_control_features": SITE_NEGATIVE_CONTROL_FEATURES,
        "site_sampling_correlations": corr.round(4).to_dict(),
        "negative_control_holdout_metrics": neg_metrics.to_dict(orient="records"),
        "limitations": [
            "Synthetic dataset; results do not establish real-world Airtel SLA prediction.",
            "SLA_Breach is deterministically derived from Resolution_Minutes > SLA_Target_Minutes.",
            "Resolution_Type and Severity participate in the generation of resolution time and SLA target.",
            "Fault_Category and Severity are assumed to be available at incident registration; confirm this assumption for any real operational use.",
            "Vendor_MTTR_Profile is treated as registration-time context; this availability assumption must be validated.",
            "2025 is a holdout for this modelling extension only, not an untouched holdout for the entire portfolio history."
        ]
    }
    (out_dir / "experiment_summary.json").write_text(json.dumps(scorecard, indent=2), encoding="utf-8")
    return metrics, neg_metrics, boot, corr, scorecard

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=Path("."))
    parser.add_argument("--out-dir", type=Path, default=Path("DataScience/results"))
    args = parser.parse_args()
    metrics, neg, boot, corr, summary = run(args.data_dir, args.out_dir)
    print(metrics.to_string(index=False))
    print("\nNegative control:\n", neg.to_string(index=False))
    print("\nSite correlations:\n", corr.round(4))
