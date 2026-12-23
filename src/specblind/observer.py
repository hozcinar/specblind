"""Stage-1 Spec-Withheld Behavioral Observer: extracts AST predicates and probes boundary micro-tables."""
from __future__ import annotations

import ast
import hashlib
import itertools
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from .stripper import strip_spec_leakage


def _extract_ast_signals(stripped_source: str) -> Dict[str, Any]:
    """Extracts referenced dictionary/column keys, comparisons, and boolean structure without any spec."""
    tree = ast.parse(stripped_source)
    accessed_fields: set[str] = set()
    comparisons: list[str] = []
    numeric_literals: set[float | int] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            sl = node.slice
            if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
                accessed_fields.add(sl.value)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "get" and node.args and isinstance(node.args[0], ast.Constant):
                if isinstance(node.args[0].value, str):
                    accessed_fields.add(node.args[0].value)
        elif isinstance(node, ast.Compare):
            comparisons.append(ast.unparse(node))
            for comp in [node.left, *node.comparators]:
                if isinstance(comp, ast.Constant) and isinstance(comp.value, (int, float)) and not isinstance(comp.value, bool):
                    numeric_literals.add(comp.value)

    return {
        "accessed_fields": sorted(accessed_fields),
        "comparisons": comparisons,
        "numeric_thresholds": sorted(numeric_literals),
    }


def _compute_seal(payload_without_seal: Dict[str, Any]) -> str:
    canonical = json.dumps(payload_without_seal, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(("SPECBLIND_STAGE1::" + canonical).encode("utf-8")).hexdigest()


def verify_stage1_seal(observed_ledger: Dict[str, Any]) -> bool:
    """Cryptographically verifies that Stage-1 behavioral extraction was sealed prior to Stage-2."""
    expected = observed_ledger.get("stage1_seal_sha256", "")
    if not expected:
        return False
    copy_obj = {k: v for k, v in observed_ledger.items() if k != "stage1_seal_sha256"}
    return _compute_seal(copy_obj) == expected


def _build_probe_grid(schema: Dict[str, Dict[str, Any]], max_rows: int = 256) -> List[Dict[str, Any]]:
    """Builds a neutral Cartesian boundary grid purely from column data types (no protocol rules)."""
    keys = sorted(schema.keys())
    domains: list[list[Any]] = []
    for k in keys:
        spec = schema[k]
        kind = spec.get("type", "bool")
        include_null = bool(spec.get("nullable", False))
        if kind == "bool":
            vals: list[Any] = [False, True]
        elif kind in ("int", "float", "number"):
            vals = list(spec.get("probe_values", [0, 1]))
        elif kind == "str":
            vals = list(spec.get("probe_values", ["", "sample text"]))
        else:
            vals = list(spec.get("probe_values", [None]))
        if include_null and None not in vals:
            vals.append(None)
        domains.append(vals)

    grid: List[Dict[str, Any]] = []
    for idx, combo in enumerate(itertools.product(*domains)):
        if idx >= max_rows:
            break
        row = {k: v for k, v in zip(keys, combo)}
        row["_probe_id"] = f"P{idx + 1:03d}"
        grid.append(row)
    return grid


def observe_python_callable(
    script_path: str | Path,
    entrypoint: str,
    input_schema: Dict[str, Dict[str, Any]],
    mode: str = "row_filter",
    anonymize_locals: bool = True,
) -> Dict[str, Any]:
    """
    Executes Stage-1 blind behavioral observation on a Python research script.

    `input_schema` defines ONLY data column names and neutral primitive types (never protocol rules).
    `mode`:
      - 'row_filter': `entrypoint(rows: list[dict]) -> list[dict]` (records INCLUDED vs EXCLUDED per probe row)
      - 'row_transform': `entrypoint(row: dict) -> dict | Any` (records exact transformed value / error)
    """
    path = Path(script_path)
    raw_source = path.read_text(encoding="utf-8")
    stripped = strip_spec_leakage(raw_source, language="python", anonymize_locals=anonymize_locals)
    ast_signals = _extract_ast_signals(stripped.stripped_source)

    namespace: Dict[str, Any] = {}
    # Execute ORIGINAL untouched code for runtime probing (never execute stripped AST),
    # while using stripped.stripped_source strictly for spec-withheld static signal extraction.
    exec(compile(raw_source, str(path), "exec"), namespace)
    if entrypoint not in namespace or not callable(namespace[entrypoint]):
        raise ValueError(f"Callable entrypoint '{entrypoint}' not found in {path}")
    fn = namespace[entrypoint]

    grid = _build_probe_grid(input_schema)
    observations: List[Dict[str, Any]] = []

    if mode == "row_filter":
        for row in grid:
            clean_in = {k: v for k, v in row.items() if k != "_probe_id"}
            try:
                res = fn([dict(clean_in)])
                verdict = "INCLUDED" if (isinstance(res, list) and len(res) > 0) else "EXCLUDED"
                detail: Any = None
            except Exception as exc:
                verdict = "RAISED_ERROR"
                detail = f"{type(exc).__name__}: {exc}"
            observations.append(
                {
                    "probe_id": row["_probe_id"],
                    "inputs": clean_in,
                    "observed_verdict": verdict,
                    "observed_detail": detail,
                }
            )
    elif mode == "row_transform":
        for row in grid:
            clean_in = {k: v for k, v in row.items() if k != "_probe_id"}
            try:
                out_val = fn(dict(clean_in))
                verdict = "RETURNED_VALUE"
                detail = out_val
            except Exception as exc:
                verdict = "RAISED_ERROR"
                detail = f"{type(exc).__name__}: {exc}"
            observations.append(
                {
                    "probe_id": row["_probe_id"],
                    "inputs": clean_in,
                    "observed_verdict": verdict,
                    "observed_detail": detail,
                }
            )
    else:
        raise ValueError(f"Unsupported observation mode: {mode}")

    unsealed = {
        "specblind_version": "0.1.0",
        "stage": "STAGE1_SPEC_WITHHELD",
        "observed_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "script_path": str(path.resolve()),
        "script_name": path.name,
        "entrypoint": entrypoint,
        "mode": mode,
        "raw_code_sha256": stripped.raw_sha256,
        "stripped_code_sha256": stripped.stripped_sha256,
        "stripper_stats": {
            "removed_docstrings": stripped.removed_docstrings,
            "removed_comments": stripped.removed_comments,
            "anonymized_locals": stripped.anonymized_locals,
        },
        "ast_signals": ast_signals,
        "input_schema": input_schema,
        "probe_observations": observations,
    }
    seal = _compute_seal(unsealed)
    return {**unsealed, "stage1_seal_sha256": seal}
