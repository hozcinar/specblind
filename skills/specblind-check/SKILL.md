---
name: specblind-check
description: Enforces a two-stage non-circular information boundary when verifying AI-generated research software and unit tests against a scientific Methods section or study protocol.
---

# SpecBlind Non-Circular Verification Skill (`SKILL.md` / `AGENTS.md`)

Never generate or review scientific verification tests in the same context window that wrote the code or read the study prompt.

## Mandatory Two-Stage Protocol

1. **Stage 1 — Spec-Withheld Behavioral Observation (No Protocol Access):**
   - Strip all docstrings, comments, and local variable names from the target script:
     ```bash
     specblind observe <script.py> --entrypoint <fn_name> --schema <schema.json> --out observed_behavior.json
     ```
   - Do **not** read the Methods document, PR description, or user prompt during Stage 1.
   - Verify that `observed_behavior.json` contains a locked `stage1_seal_sha256`.

2. **Stage 2 — Condition Card Reconciliation & Falsification Test Synthesis:**
   - Only after `observed_behavior.json` is sealed, parse the study protocol's headline rules, distant exclusions, missing-data gates, and footnote carve-outs into `condition_card.json`.
   - Run differential reconciliation, existing-test circularity auditing, and boundary falsification test generation:
     ```bash
     specblind reconcile \
       --observed observed_behavior.json \
       --card condition_card.json \
       --audit-tests test_existing.py \
       --emit-pytest test_specblind_falsification.py \
       --emit-html review_report.html \
       --out reconciliation_report.json
     ```
   - Hand `review_report.html` to the domain researcher so they judge the 5–8 concrete edge rows *before* inspecting the Condition Card diff.
