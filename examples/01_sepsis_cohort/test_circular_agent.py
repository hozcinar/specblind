"""Typical circular unit tests generated in the same LLM context that wrote cohort_buggy.py."""
from cohort_buggy import select_sepsis_cohort


def test_includes_adult_sepsis():
    rows = [{"age": 64, "sepsis": True, "baseline_esrd": False, "acute_dialysis_readmission": False}]
    assert len(select_sepsis_cohort(rows)) == 1


def test_excludes_pediatric():
    rows = [{"age": 15, "sepsis": True, "baseline_esrd": False, "acute_dialysis_readmission": False}]
    assert len(select_sepsis_cohort(rows)) == 0


def test_excludes_baseline_esrd():
    rows = [{"age": 64, "sepsis": True, "baseline_esrd": True, "acute_dialysis_readmission": False}]
    assert len(select_sepsis_cohort(rows)) == 0
