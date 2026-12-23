# SpecBlind (`v0.1.0` Prototype)

**Non-circular, two-stage blind specification checks for AI-generated research software and tests.**

When an AI coding agent translates a scientific `Methods` section into code, it routinely implements the headline filter cleanly while dropping exclusions, missing-data provenance gates, or subgroup carve-outs placed several paragraphs down or in footnotes. Asking the same agent session to write unit tests makes validation **circular**: the generated `pytest` or `testthat` suite asserts that the code behaves the way it was just written, producing a 100% green test suite over the wrong scientific population. Meanwhile, domain researchers reviewing plausible code side by side with a protocol they already know by heart mentally fill in missing boundary conditions from memory.

`SpecBlind` breaks both failure modes by enforcing a strict **two-stage information boundary**:

1. **Stage 1 — Spec-Withheld Behavioral Observation (`specblind observe`):** Produces a stripped static view (removing docstrings, comments, and wishful local variable names like `eligible_with_carveout = ...`) while probing the **original untouched callable** across a neutral Cartesian boundary micro-table, sealing `observed_behavior.json` with a cryptographic `stage1_seal_sha256` *before* any study specification is loaded.
2. **Stage 2 — Differential Reconciliation & Falsification Synthesis (`specblind reconcile`):** Verifies the Stage-1 seal, reconciles observed behavior against a human-confirmed **Condition Card** (`headline`, `adjacent`, `distant_paragraph`, `footnote` clauses), runs existing-test gap analysis (`UNCOVERED_PROTOCOL_CONDITION`), emits runnable `pytest` falsification tests targeting dropped conditions, and renders a zero-server HTML/JS **Predict-First Script Reviewer** where domain scientists predict what their protocol *should* do on concrete edge rows *before* the script's actual output and Condition Card diff unlock (preventing output-anchoring bias).

---

## Quick Start (Zero External API Dependencies)

```bash
git clone https://github.com/hozcinar/specblind.git
cd specblind
pip install -e ".[dev]"
pytest -v
```

### Run the ICU Sepsis Footnote Carve-Out Example

In `examples/01_sepsis_cohort/cohort_buggy.py`, even though the docstring and local variable name claim to enforce *Sensitivity Footnote 4* (retaining acute-on-chronic dialysis readmissions among excluded baseline ESRD patients), the actual predicate omits the carve-out—and `test_circular_agent.py` passes `3/3` green tests:

```bash
# 1. Stage 1: Observe runtime & AST behavior WITHOUT seeing condition_card.json
specblind observe examples/01_sepsis_cohort/cohort_buggy.py \
  --entrypoint select_sepsis_cohort \
  --schema examples/01_sepsis_cohort/schema.json \
  --out /tmp/observed_sepsis.json

# 2. Stage 2: Unlock condition_card.json, audit existing circular tests, and emit falsification pytest + HTML review
specblind reconcile \
  --observed /tmp/observed_sepsis.json \
  --card examples/01_sepsis_cohort/condition_card.json \
  --audit-tests examples/01_sepsis_cohort/test_circular_agent.py \
  --emit-pytest /tmp/test_sepsis_falsification.py \
  --module-name cohort_buggy \
  --emit-html /tmp/sepsis_behavior_review.html \
  --out /tmp/reconciliation_sepsis.json
```

Stage 2 reports `FAIL_CONDITION_DROP` (`DROPPED_CARVE_OUT` on `C4-ACUTE-DIALYSIS-CARVEOUT [footnote]`), flags `test_circular_agent.py` as blind to `acute_dialysis_readmission`, and generates `/tmp/test_sepsis_falsification.py` (which fails on `cohort_buggy.py` and passes on `cohort_fixed.py`).

### Run the Bibliometric Missing-Abstract Provenance Example

`examples/02_openalex_provenance/` demonstrates `SILENT_MISSING_DATA_COERCION`: catching scripts that coerce missing paywalled publisher abstracts (`abstract_text = None`) into substantive zero counts (`method_present = 0, provenance_status = 'valid'`).

---

## Status & Roadmap (`v0.1.0` → `v1.0`)

* **Implemented in `v0.1.0` (Python Core Prototype):**
  * Python AST docstring/comment/local-variable leakage stripper (`specblind.stripper`), plus R/SQL comment stripping.
  * Cryptographically sealed Stage-1 micro-table behavioral observer (`row_filter` and `row_transform` modes).
  * Stage-2 Condition Card reconciler, circular unit-test detector, deterministic `pytest` falsification generator, single-file zero-server HTML/JS Behavior-First Reviewer, and drop-in `skills/specblind-check/SKILL.md`.
* **Planned for `v1.0` (Python-First Scope):**
  * `pandas` / `polars` DataFrame pipeline adapters and explicit `SUPPORTED` / `UNSUPPORTED` operation matrix (including implicit defaults such as `dropna`, `fillna(0)`, and `merge(how="inner")` key drops, plus a bounded `DuckDB` SQL query adapter).
  * Stage-2 specification-derived challenge probe runner (`challenge_cases.json`) and subprocess-enforced agent workflow (`SKILL.md` / `AGENTS.md`) for multi-function pipelines.
  * `SpecBlind-Bench-36`: 36 copyright-clean, double-annotated Python/DuckDB tasks (12 development + 24 held-out evaluation tasks across clinical cohort, bibliometric, and social-science replication scripts) evaluated under a 3-arm controlled ablation (Same-Session Tests vs. Spec-Visible Review vs. Spec-Withheld `SpecBlind`).

## License

Released under the [MIT License](LICENSE).
