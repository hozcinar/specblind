"""End-to-end verification tests for SpecBlind v0.1.0."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from specblind.browser import render_behavior_first_html
from specblind.cli import main as cli_main
from specblind.observer import observe_python_callable, verify_stage1_seal
from specblind.reconciler import (
    audit_test_suite_circularity,
    generate_pytest_falsification,
    reconcile_against_card,
)
from specblind.stripper import strip_spec_leakage

ROOT = Path(__file__).resolve().parent.parent
SEPSIS_DIR = ROOT / "examples" / "01_sepsis_cohort"
OPENALEX_DIR = ROOT / "examples" / "02_openalex_provenance"


def test_stripper_removes_docstrings_comments_and_wishful_variable_names():
    raw = (SEPSIS_DIR / "cohort_buggy.py").read_text(encoding="utf-8")
    res = strip_spec_leakage(raw, language="python", anonymize_locals=True)
    assert res.removed_docstrings == 2
    assert res.removed_comments >= 1
    assert "Footnote 4" not in res.stripped_source
    assert "eligible_with_dialysis_carveout" not in res.stripped_source
    # Column keys in dict lookups MUST remain intact
    assert "'baseline_esrd'" in res.stripped_source or '"baseline_esrd"' in res.stripped_source


def test_stage2_rejects_unsealed_or_tampered_stage1_ledger():
    schema = json.loads((SEPSIS_DIR / "schema.json").read_text(encoding="utf-8"))
    card = json.loads((SEPSIS_DIR / "condition_card.json").read_text(encoding="utf-8"))
    ledger = observe_python_callable(SEPSIS_DIR / "cohort_buggy.py", "select_sepsis_cohort", schema)
    assert verify_stage1_seal(ledger) is True

    tampered = dict(ledger)
    tampered["entrypoint"] = "forged_entrypoint"
    assert verify_stage1_seal(tampered) is False
    with pytest.raises(PermissionError):
        reconcile_against_card(tampered, card)


def test_sepsis_buggy_catches_dropped_footnote_and_circular_tests():
    schema = json.loads((SEPSIS_DIR / "schema.json").read_text(encoding="utf-8"))
    card = json.loads((SEPSIS_DIR / "condition_card.json").read_text(encoding="utf-8"))

    ledger = observe_python_callable(SEPSIS_DIR / "cohort_buggy.py", "select_sepsis_cohort", schema)
    report = reconcile_against_card(ledger, card)
    assert report["overall_status"] == "FAIL_CONDITION_DROP"
    assert report["violated_count"] == 1

    viol = [f for f in report["findings"] if f["status"] == "VIOLATED"][0]
    assert viol["condition_id"] == "C4-ACUTE-DIALYSIS-CARVEOUT"
    assert viol["failure_class"] == "DROPPED_CARVE_OUT"
    assert viol["structural_distance"] == "footnote"
    assert "acute_dialysis_readmission" in viol["unreferenced_fields"]

    circ = audit_test_suite_circularity(SEPSIS_DIR / "test_circular_agent.py", report, card)
    assert circ["has_uncovered_protocol_conditions"] is True
    assert circ["blindspots"][0]["oracle_risk_code"] == "UNCOVERED_PROTOCOL_CONDITION"
    assert circ["blindspots"][0]["boundary_case_exercised_in_tests"] is False


def test_sepsis_fixed_passes_all_conditions_and_falsification_test():
    schema = json.loads((SEPSIS_DIR / "schema.json").read_text(encoding="utf-8"))
    card = json.loads((SEPSIS_DIR / "condition_card.json").read_text(encoding="utf-8"))

    buggy_ledger = observe_python_callable(SEPSIS_DIR / "cohort_buggy.py", "select_sepsis_cohort", schema)
    buggy_report = reconcile_against_card(buggy_ledger, card)
    pytest_src = generate_pytest_falsification(
        "cohort_target", "select_sepsis_cohort", "row_filter", buggy_report
    )

    # Execute generated falsification test against buggy implementation -> must FAIL
    ns_buggy: dict = {}
    exec((SEPSIS_DIR / "cohort_buggy.py").read_text(encoding="utf-8"), ns_buggy)
    ns_test_buggy = {"select_sepsis_cohort": ns_buggy["select_sepsis_cohort"]}
    exec(pytest_src.replace("from cohort_target import select_sepsis_cohort", ""), ns_test_buggy)
    with pytest.raises(AssertionError):
        ns_test_buggy["test_specblind_01_c4_acute_dialysis_carveout"]()

    # Execute same generated falsification test against fixed implementation -> must PASS
    ns_fixed: dict = {}
    exec((SEPSIS_DIR / "cohort_fixed.py").read_text(encoding="utf-8"), ns_fixed)
    ns_test_fixed = {"select_sepsis_cohort": ns_fixed["select_sepsis_cohort"]}
    exec(pytest_src.replace("from cohort_target import select_sepsis_cohort", ""), ns_test_fixed)
    ns_test_fixed["test_specblind_01_c4_acute_dialysis_carveout"]()

    fixed_ledger = observe_python_callable(SEPSIS_DIR / "cohort_fixed.py", "select_sepsis_cohort", schema)
    fixed_report = reconcile_against_card(fixed_ledger, card)
    assert fixed_report["overall_status"] == "PASS_ALL_CONDITIONS"
    assert fixed_report["violated_count"] == 0


def test_openalex_missing_abstract_provenance_coercion_detected():
    schema = json.loads((OPENALEX_DIR / "schema.json").read_text(encoding="utf-8"))
    card = json.loads((OPENALEX_DIR / "condition_card.json").read_text(encoding="utf-8"))

    ledger = observe_python_callable(
        OPENALEX_DIR / "pipeline_buggy.py",
        "score_method_mentions",
        schema,
        mode="row_transform",
    )
    report = reconcile_against_card(ledger, card)
    assert report["overall_status"] == "FAIL_CONDITION_DROP"
    viol = [f for f in report["findings"] if f["status"] == "VIOLATED"][0]
    assert viol["condition_id"] == "P2-MISSING-ABSTRACT-PROVENANCE-GATE"
    assert viol["failure_class"] == "SILENT_MISSING_DATA_COERCION"


def test_cli_and_browser_html_output(tmp_path: Path):
    obs_out = tmp_path / "obs.json"
    rec_out = tmp_path / "rec.json"
    py_out = tmp_path / "test_gen.py"
    html_out = tmp_path / "review.html"

    rc1 = cli_main(
        [
            "observe",
            str(SEPSIS_DIR / "cohort_buggy.py"),
            "--entrypoint",
            "select_sepsis_cohort",
            "--schema",
            str(SEPSIS_DIR / "schema.json"),
            "--out",
            str(obs_out),
        ]
    )
    assert rc1 == 0 and obs_out.exists()

    rc2 = cli_main(
        [
            "reconcile",
            "--observed",
            str(obs_out),
            "--card",
            str(SEPSIS_DIR / "condition_card.json"),
            "--audit-tests",
            str(SEPSIS_DIR / "test_circular_agent.py"),
            "--emit-pytest",
            str(py_out),
            "--emit-html",
            str(html_out),
            "--out",
            str(rec_out),
        ]
    )
    assert rc2 == 1  # Non-zero exit code for CI gate when condition drops are detected!
    assert py_out.exists() and html_out.exists()
    html_txt = html_out.read_text(encoding="utf-8")
    assert "Lock Step-1 Predictions" in html_txt
    assert "C4-ACUTE-DIALYSIS-CARVEOUT" in html_txt
