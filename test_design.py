from pathlib import Path
import sys
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_analysis

DATA = ROOT.parent

def test_feature_allowlist_excludes_outcomes():
    assert run_analysis.APPROVED_FEATURES == [
        "Fault_Category", "Severity", "Vendor_MTTR_Profile"
    ]
    assert not (set(run_analysis.APPROVED_FEATURES) &
                set(run_analysis.FORBIDDEN_OUTCOME_FIELDS))

def test_site_negative_control_not_candidate_features():
    assert not (set(run_analysis.SITE_NEGATIVE_CONTROL_FEATURES) &
                set(run_analysis.APPROVED_FEATURES))

def test_source_dimensions_and_joins_validate():
    fact, site, fault, vendor = run_analysis.load_data(DATA)
    joined = run_analysis.validate_inputs(fact, site, fault, vendor)
    assert len(joined) == 25_000
    assert site.Site_ID.nunique() == 650

def test_chronological_years_and_target_prevalence():
    fact, site, fault, vendor = run_analysis.load_data(DATA)
    assert fact.Date_ID.astype(str).str[:4].astype(int).value_counts().to_dict() == {
        2025: 10850, 2024: 7900, 2023: 6250
    }
    assert fact.SLA_Breach.isin(["Yes", "No"]).all()
