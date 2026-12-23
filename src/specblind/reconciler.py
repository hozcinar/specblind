"""Stage-2 Differential Reconciler, Circular-Test Detector, and Pytest Falsification Generator."""
from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any, Dict, List

from .observer import verify_stage1_seal


def _match_when_clause(inputs: Dict[str, Any], when: Dict[str, Any]) -> bool:
    """Evaluates a declarative Condition Card `when` filter against a Stage-1 probe row."""
    for field, rule in when.items():
        val = inputs.get(field)
        if isinstance(rule, dict):
            if "eq" in rule and val != rule["eq"]:
                return False
            if "ne" in rule and val == rule["ne"]:
                return False
            if "in" in rule and val not in rule["in"]:
                return False
            if "gte" in rule and (val is None or val < rule["gte"]):
                return False
            if "gt" in rule and (val is None or val <= rule["gt"]):
                return False
            if "lte" in rule and (val is None or val > rule["lte"]):
                return False
            if "lt" in rule and (val is None or val >= rule["lt"]):
                return False
            if "is_null" in rule:
                if bool(rule["is_null"]) != (val is None):
                    return False
        else:
            if val != rule:
                return False
    return True


def _check_expected(obs: Dict[str, Any], expected: Dict[str, Any]) -> bool:
    if "verdict" in expected and obs["observed_verdict"] != expected["verdict"]:
        return False
    if "detail_field_eq" in expected:
        detail = obs.get("observed_detail")
        if not isinstance(detail, dict):
            return False
        for k, v in expected["detail_field_eq"].items():
            if detail.get(k) != v:
                return False
    if "detail_eq" in expected and obs.get("observed_detail") != expected["detail_eq"]:
        return False
    return True


def reconcile_against_card(
    observed_ledger: Dict[str, Any],
    condition_card: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Stage-2 reconciliation: unlocks the Condition Card ONLY after verifying the Stage-1 SHA-256 seal.
    """
    if not verify_stage1_seal(observed_ledger):
        raise PermissionError(
            "Information-boundary violation: Stage-1 seal is missing or invalid. "
            "Run Stage-1 blind behavioral observation before unlocking the Condition Card."
        )

    accessed = set(observed_ledger.get("ast_signals", {}).get("accessed_fields", []))
    probes = observed_ledger.get("probe_observations", [])
    findings: List[Dict[str, Any]] = []

    for cond in condition_card.get("conditions", []):
        cid = cond["id"]
        kind = cond.get("kind", "condition")
        dist = cond.get("structural_distance", "unknown")
        when = cond["when"]
        expected = cond["expected"]
        required_fields = set(cond.get("required_fields", when.keys()))
        unreferenced_fields = sorted(required_fields - accessed)

        matching_probes = [p for p in probes if _match_when_clause(p["inputs"], when)]
        violating_probes = [p for p in matching_probes if not _check_expected(p, expected)]

        if violating_probes:
            failure_class = {
                "carve_out": "DROPPED_CARVE_OUT",
                "exclusion": "DROPPED_EXCLUSION",
                "inclusion": "DROPPED_INCLUSION",
                "missing_data_gate": "SILENT_MISSING_DATA_COERCION",
            }.get(kind, "CONDITION_MISMATCH")
            findings.append(
                {
                    "condition_id": cid,
                    "status": "VIOLATED",
                    "failure_class": failure_class,
                    "structural_distance": dist,
                    "locator": cond.get("locator", ""),
                    "description": cond.get("description", ""),
                    "unreferenced_fields": unreferenced_fields,
                    "tested_probe_count": len(matching_probes),
                    "violating_probe_count": len(violating_probes),
                    "counterexamples": violating_probes[:3],
                    "expected": expected,
                }
            )
        else:
            findings.append(
                {
                    "condition_id": cid,
                    "status": "ENFORCED" if matching_probes else "UNTESTED_IN_GRID",
                    "failure_class": None,
                    "structural_distance": dist,
                    "locator": cond.get("locator", ""),
                    "description": cond.get("description", ""),
                    "unreferenced_fields": unreferenced_fields,
                    "tested_probe_count": len(matching_probes),
                    "violating_probe_count": 0,
                    "counterexamples": [],
                    "expected": expected,
                }
            )

    violated = [f for f in findings if f["status"] == "VIOLATED"]
    return {
        "protocol_title": condition_card.get("title", "Untitled Protocol"),
        "stage1_seal_verified": True,
        "stage1_seal_sha256": observed_ledger["stage1_seal_sha256"],
        "total_conditions": len(findings),
        "enforced_count": sum(1 for f in findings if f["status"] == "ENFORCED"),
        "violated_count": len(violated),
        "overall_status": "FAIL_CONDITION_DROP" if violated else "PASS_ALL_CONDITIONS",
        "findings": findings,
    }


def _extract_literal_dicts(tree: ast.AST) -> List[Dict[str, Any]]:
    dicts: List[Dict[str, Any]] = []
    for nd in ast.walk(tree):
        if isinstance(nd, ast.Dict):
            try:
                val = ast.literal_eval(nd)
                if isinstance(val, dict):
                    dicts.append(val)
            except Exception:
                continue
    return dicts


def audit_test_suite_circularity(
    test_file_path: str | Path,
    reconciliation_report: Dict[str, Any],
    condition_card: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """
    Checks whether an existing AI-generated unit-test file exercises the boundary conditions
    that Stage 2 found violated (detecting circular 'green CI' test suites even when columns
    appear with default False/null values in fixtures).
    """
    path = Path(test_file_path)
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)

    string_constants: set[str] = set()
    test_functions: list[str] = []
    for nd in ast.walk(tree):
        if isinstance(nd, ast.FunctionDef) and nd.name.startswith("test_"):
            test_functions.append(nd.name)
        elif isinstance(nd, ast.Constant) and isinstance(nd.value, str):
            string_constants.add(nd.value)

    literal_rows = _extract_literal_dicts(tree)
    when_by_id = {
        c["id"]: c["when"] for c in (condition_card or {}).get("conditions", []) if "id" in c and "when" in c
    }

    blindspots: List[Dict[str, Any]] = []
    for finding in reconciliation_report.get("findings", []):
        if finding["status"] != "VIOLATED":
            continue
        cid = finding["condition_id"]
        missing_in_tests = [f for f in finding["unreferenced_fields"] if f not in string_constants]
        when_clause = when_by_id.get(cid)
        if when_clause is not None:
            exercised = any(_match_when_clause(d, when_clause) for d in literal_rows)
        else:
            ce_inputs = [ce["inputs"] for ce in finding.get("counterexamples", [])]
            exercised = any(d in ce_inputs for d in literal_rows)

        if missing_in_tests or not exercised:
            blindspots.append(
                {
                    "condition_id": cid,
                    "oracle_risk_code": "UNCOVERED_PROTOCOL_CONDITION",
                    "failure_class": finding["failure_class"],
                    "structural_distance": finding["structural_distance"],
                    "fields_never_mentioned_in_tests": missing_in_tests,
                    "boundary_case_exercised_in_tests": exercised,
                }
            )

    return {
        "test_file": path.name,
        "test_function_count": len(test_functions),
        "literal_fixture_rows_inspected": len(literal_rows),
        "uncovered_violated_conditions": len(blindspots),
        "has_uncovered_protocol_conditions": len(blindspots) > 0,
        "blindspots": blindspots,
    }


def generate_pytest_falsification(
    script_import_module: str,
    entrypoint: str,
    mode: str,
    reconciliation_report: Dict[str, Any],
) -> str:
    """Synthesizes a deterministic pytest suite specifically targeting violated & boundary conditions."""
    lines = [
        '"""Auto-generated non-circular boundary falsification tests by SpecBlind v0.1.0."""',
        f"from {script_import_module} import {entrypoint}",
        "",
    ]

    test_idx = 0
    for finding in reconciliation_report.get("findings", []):
        cid = finding["condition_id"].lower().replace("-", "_")
        desc = finding.get("description", "").replace('"', "'")
        expected = finding["expected"]
        samples = finding["counterexamples"]
        if not samples:
            continue
        sample = samples[0]
        inp_repr = repr(sample["inputs"])
        test_idx += 1
        lines.append(f"def test_specblind_{test_idx:02d}_{cid}():")
        lines.append(f'    """[{finding["structural_distance"]}] {desc}"""')
        lines.append(f"    edge_row = {inp_repr}")
        if mode == "row_filter":
            lines.append(f"    result = {entrypoint}([dict(edge_row)])")
            if expected.get("verdict") == "INCLUDED":
                lines.append("    assert len(result) == 1, 'Expected boundary case to be INCLUDED per protocol'")
            else:
                lines.append("    assert len(result) == 0, 'Expected boundary case to be EXCLUDED per protocol'")
        elif mode == "row_transform":
            lines.append(f"    result = {entrypoint}(dict(edge_row))")
            if "detail_field_eq" in expected:
                for k, v in expected["detail_field_eq"].items():
                    lines.append(f"    assert result[{k!r}] == {v!r}")
            elif "detail_eq" in expected:
                lines.append(f"    assert result == {expected['detail_eq']!r}")
        lines.append("")

    if test_idx == 0:
        lines.append("def test_specblind_all_conditions_enforced():")
        lines.append("    assert True")
        lines.append("")

    return "\n".join(lines)
