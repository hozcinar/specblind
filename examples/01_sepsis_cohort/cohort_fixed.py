"""Corrected ICU sepsis cohort script enforcing Sensitivity Footnote 4."""


def select_sepsis_cohort(admissions: list[dict]) -> list[dict]:
    return [
        row
        for row in admissions
        if row["age"] >= 18
        and row["sepsis"]
        and (not row["baseline_esrd"] or row["acute_dialysis_readmission"])
    ]
