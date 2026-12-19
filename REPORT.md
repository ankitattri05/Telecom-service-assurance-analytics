# Statistical Modelling Demonstration — Telecom Service Assurance

## Executive summary

A leakage-conscious modelling experiment was completed using the existing synthetic incident data. The experiment uses only incident-registration assumptions (`Fault_Category`, `Severity`, and `Vendor_MTTR_Profile`) and excludes resolution, SLA target, cost, dispatch, repeat-fault and escalation outcomes.

On the 2025 chronological holdout, logistic regression achieved ROC-AUC **0.815**, PR-AUC **0.280**, and Brier score **0.079**. A random forest achieved ROC-AUC **0.813**, PR-AUC **0.269**, and Brier score **0.079**. The simple category × severity empirical lookup baseline achieved ROC-AUC **0.787** and PR-AUC **0.234**. The logistic model has the strongest ranking metrics among the tested approaches, but the advantage is modest and does not establish operational usefulness.

The 2025 breach prevalence was **9.97%**. The original annual-2024 threshold comparison and its binary metrics are superseded by the more conservative, pre-specified expanding-window validation described later in this report. The final reported threshold is selected only on the 2024 H2 expanding fold; no threshold is selected using 2025 outcomes.

## Dataset and integrity checks

- 25,000 incident records: 6,250 in 2023, 7,900 in 2024, 10,850 in 2025.
- 650 site records; every incident joined to exactly one site.
- No duplicate `Incident_ID` values or duplicate site keys.
- All `Fault_ID`, `VendorTech_ID`, and `Site_ID` references matched their dimensions.
- `Fault_Category` agreed between fact and fault dimension for all rows.
- `Vendor_MTTR_Profile` agreed with the vendor/technology dimension for all rows.
- Site dimension contained 18 distinct `State_UT` values in the uploaded data. This should be reconciled with any project documentation that states a different geography count.

## Experimental design

### Target

`SLA_Breach` was encoded as 1 for `Yes`, 0 for `No`.

### Feature availability assumptions

The candidate features were:
1. `Fault_Category`
2. `Severity`
3. `Vendor_MTTR_Profile`

The first two are assumed to be available when the incident is registered. Vendor MTTR profile is assumed to be available from the assigned vendor/technology. These are modelling assumptions, not verified operational timestamps.

### Excluded variables

The following were excluded because they are used in, derived from, or occur downstream of the target-generation process: `Resolution_Type`, `Resolution_Minutes`, `SLA_Target_Minutes`, `SLA_Breach`, `Escalation`, `Dispatch_Required`, `Dispatch_Cost`, cost fields, `Repeat_Fault`, and `Customers_Impacted`.

### Time split

- Use two expanding validation folds: 2023 → 2024 H1, then 2023 through 2024 H1 → 2024 H2.
- Exclude the two calendar days immediately before each validation window from its training set.
- Select the final F1 threshold on the 2024 H2 fold only.
- Refit on data through 2024-12-29, excluding the two days immediately before 2025.
- Score the 2025 holdout.

The 2025 period is held out for this extension. It is not claimed to be untouched by all prior portfolio exploration.

### Models and baselines

- Prevalence baseline.
- Severity-only empirical lookup.
- Fault-category-only empirical lookup.
- Fault-category × severity empirical lookup.
- Logistic regression.
- Random forest.

## Results

### 2025 holdout ranking and calibration

| Approach | ROC-AUC | PR-AUC | Brier |
|---|---:|---:|---:|
| Prevalence baseline | 0.500 | 0.100 | 0.090 |
| Severity lookup | 0.592 | 0.127 | 0.089 |
| Category lookup | 0.757 | 0.189 | 0.082 |
| Category × severity lookup | 0.787 | 0.234 | 0.081 |
| Logistic regression | **0.815** | **0.280** | **0.079** |
| Random forest | 0.813 | 0.269 | 0.079 |

PR-AUC should be interpreted against the 2025 positive-class prevalence of 9.97%. Both trained models outperform the simple lookup baseline, but their performance is close.

### Thresholded results (superseded)

The initial annual-2024 threshold results were replaced by the expanding-window design below. Use only the final threshold metrics in the extended validation section for current reporting.

### Site-clustered uncertainty

A 500-replicate site-cluster bootstrap was used to estimate 95% intervals. The original standalone model intervals are retained in the legacy output files for reproducibility, but the paired site-cluster intervals reported in the extended validation section below are the authoritative uncertainty comparison for the final logistic model and its baselines.

## Negative-control analysis

The site dimension includes sampling and scale-related variables. `Sampling_Probability` and `Sampling_Weight` correlate **0.989** with site incident count; `Customer_Base` correlates **0.971** with incident count. These fields reflect the synthetic site allocation process and are not approved incident-level predictors.

A separate logistic model using site context/generation variables only (sampling probability, sampling weight, customer base, site criticality/type, power backup and zone) achieved ROC-AUC **0.505**, PR-AUC **0.101**, and Brier **0.090** on 2025. This is approximately prevalence-level for SLA breach classification. The negative control therefore shows that the sampling variables strongly explain *how many incidents are assigned to a site*, but do not materially predict the breach label in this holdout. They remain excluded from the candidate model.

## Critical data-generation limitation

The project notebook shows the following synthetic construction:
1. `Severity` is sampled from a probability distribution determined by `Fault_Category`.
2. `Resolution_Type` is sampled from a probability distribution determined by `Fault_Category`.
3. `Resolution_Minutes` is drawn from a range determined by `Resolution_Type`, then adjusted by `Severity` and `Vendor_MTTR_Profile`.
4. `SLA_Target_Minutes` is looked up from `Resolution_Type × Severity`.
5. `SLA_Breach` is then defined as `Resolution_Minutes > SLA_Target_Minutes`.

Consequently:
- the label is generated by a known synthetic mechanism;
- `Fault_Category` and `Severity` are direct ingredients in the generator;
- the candidate model omits `Resolution_Type`, which is an important intermediate generator variable;
- the experiment is a controlled demonstration of leakage-aware modelling and evaluation, not a validated early-warning model for a live network;
- no causal claims are supported.

## Recommended interview framing

“I built a separate statistical modelling extension on a synthetic telecom incident dataset. I treated the task as a chronological classification experiment, kept resolution and SLA outcome fields out of the predictors, selected thresholds on a validation year, and evaluated on a later holdout year. Logistic regression reached 0.815 ROC-AUC and 0.280 PR-AUC, with site-clustered confidence intervals. I also audited the generator and ran a site-variable negative control. The key limitation is that the SLA label is generated from known synthetic rules, so I present this as a modelling and validation demonstration—not a production prediction claim.”

## Conclusion

The extension demonstrates sound workflow elements: time-aware validation, feature restrictions, baselines, model comparison, threshold selection, calibration, uncertainty estimation and a negative control. The measured uplift is modest, and the known synthetic target-generation process sharply limits external validity. The next meaningful step for a real predictive use case would be to obtain timestamped operational fields and define a target that is genuinely observable after the prediction point, then validate prospectively.

## Extended technical validation (two expanding folds)

The original annual 2024 validation split was supplemented with the pre-specified expanding-window checks. Training excludes the two calendar days immediately before each validation window:

| Fold | Training window end | Train rows | Validation window | Validation rows | Validation breaches |
|---|---|---:|---|---:|---:|
| 1 | 2023-12-29 | 6,221 | 2024 H1 | 3,925 | 400 |
| 2 | 2024-06-28 | 10,138 | 2024 H2 | 3,975 | 404 |

The 2025 final model was trained through 2024-12-29, excluding 2024-12-30 and 2024-12-31. The final holdout remains 10,850 rows and 1,082 breaches.

### Expanding-window comparison

| Fold | Approach | ROC-AUC | PR-AUC | Brier | Brier skill vs prevalence |
|---|---|---:|---:|---:|---:|
| 2023 → 2024 H1 | Logistic, vendor profile | 0.816 | 0.274 | 0.081 | 0.119 |
| 2023 → 2024 H1 | Category × severity lookup | 0.786 | 0.231 | 0.082 | 0.100 |
| Expanding → 2024 H2 | Logistic, vendor profile | 0.837 | 0.338 | 0.077 | 0.152 |
| Expanding → 2024 H2 | Category × severity lookup | 0.802 | 0.278 | 0.080 | 0.123 |

The fold results support consistent ranking improvement over the simple category × severity lookup. H2 PR-AUC is higher than the previously calculated full-period theoretical reference; this is a fold-level sample result and should not be interpreted as a revised analytic ceiling. The 2025 holdout is the primary final comparison.

### 2025 final holdout: added metrics

The extended scorecard adds log-loss, Brier skill, top-decile/top-quintile review capture, and the requested vendor-ID sensitivity. Logistic regression with `Vendor_MTTR_Profile` achieved ROC-AUC **0.8154**, PR-AUC **0.2799**, Brier **0.0790**, log-loss **0.2602**, and Brier skill **0.1205** versus a constant-prevalence forecast. Reviewing the top 10% by score captured **31.5%** of breaches; the top 20% captured **53.0%**.

The sensitivity variant using `VendorTech_ID` instead achieved ROC-AUC **0.8148** and PR-AUC **0.2778**. In this dataset the profile is constant within each vendor ID and agrees with the dimension table, so the two encodings are effectively equivalent; this is a robustness check, not independent evidence.

### Paired site-cluster bootstrap

A paired 500-replicate bootstrap resampled whole sites (seed 42) and calculated PR-AUC differences on the same resamples:

| Paired difference | Median ΔPR-AUC | 95% interval |
|---|---:|---:|
| Vendor profile model − category × severity lookup | +0.0454 | [+0.0337, +0.0561] |
| Vendor profile model − vendor ID model | +0.0020 | [−0.0008, +0.0052] |

The first comparison supports an improvement over the empirical lookup on this holdout. The second shows no meaningful difference between the two vendor representations. Individual PR-AUC bootstrap intervals: profile model **[0.2592, 0.3026]**, vendor-ID model **[0.2575, 0.3024]**, category × severity lookup **[0.2159, 0.2569]**.

### Threshold and interpretation note

The extended 2025 scorecard selects the logistic threshold using only the 2024 H2 expanding validation fold (maximizing F1). At that threshold, 2025 precision is **30.1%**, recall **37.2%**, and F1 **0.332**. This differs from the earlier annual-2024 threshold result because the validation window changed. The top-10% and top-20% metrics are ranking/capacity summaries and do not depend on a binary threshold.

### Reproducibility artifacts

`results/expanding_window_validation.csv`, `results/holdout_metrics_2025_extended.csv`, `results/negative_control_extended.csv`, `results/calibration_extended.csv`, `results/paired_site_cluster_bootstrap.csv`, and `results/extended_validation_summary.json` contain the detailed outputs. Run `python DataScience/scripts/extended_validation.py` from the repository root after ensuring the four source dimension/fact CSVs are available at the paths configured in the script. The original `run_analysis.py` remains available to reproduce the original model comparison.
