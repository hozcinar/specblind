"""Command-line interface for SpecBlind v0.1.0."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .browser import render_behavior_first_html
from .observer import observe_python_callable
from .reconciler import (
    audit_test_suite_circularity,
    generate_pytest_falsification,
    reconcile_against_card,
)
from .stripper import strip_spec_leakage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="specblind",
        description="Two-stage non-circular specification verification for AI-generated research software.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_strip = sub.add_parser("strip", help="Strip docstrings, comments, and local variable leakage (Stage 1 prep).")
    p_strip.add_argument("script", type=Path)
    p_strip.add_argument("--lang", default="python", choices=["python", "r", "sql"])
    p_strip.add_argument("--anonymize-locals", action="store_true")

    p_obs = sub.add_parser("observe", help="Run Stage-1 spec-withheld behavioral observation and seal ledger.")
    p_obs.add_argument("script", type=Path)
    p_obs.add_argument("--entrypoint", required=True)
    p_obs.add_argument("--schema", type=Path, required=True, help="JSON file of neutral column types.")
    p_obs.add_argument("--mode", default="row_filter", choices=["row_filter", "row_transform"])
    p_obs.add_argument("--out", type=Path, required=True)

    p_rec = sub.add_parser("reconcile", help="Run Stage-2 Condition Card reconciliation and emit falsification tests.")
    p_rec.add_argument("--observed", type=Path, required=True)
    p_rec.add_argument("--card", type=Path, required=True)
    p_rec.add_argument("--out", type=Path, required=True)
    p_rec.add_argument("--audit-tests", type=Path, default=None)
    p_rec.add_argument("--emit-pytest", type=Path, default=None)
    p_rec.add_argument("--module-name", default="target_script")
    p_rec.add_argument("--emit-html", type=Path, default=None)

    args = parser.parse_args(argv)

    if args.cmd == "strip":
        res = strip_spec_leakage(
            args.script.read_text(encoding="utf-8"),
            language=args.lang,
            anonymize_locals=args.anonymize_locals,
        )
        sys.stdout.write(res.stripped_source)
        return 0

    if args.cmd == "observe":
        schema = json.loads(args.schema.read_text(encoding="utf-8"))
        ledger = observe_python_callable(
            args.script,
            entrypoint=args.entrypoint,
            input_schema=schema,
            mode=args.mode,
        )
        args.out.write_text(json.dumps(ledger, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[Stage 1 Sealed] {args.out} (seal={ledger['stage1_seal_sha256'][:16]}...)")
        return 0

    if args.cmd == "reconcile":
        ledger = json.loads(args.observed.read_text(encoding="utf-8"))
        card = json.loads(args.card.read_text(encoding="utf-8"))
        report = reconcile_against_card(ledger, card)
        if args.audit_tests:
            report["circular_test_audit"] = audit_test_suite_circularity(args.audit_tests, report, card)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"[Stage 2 Reconciled] status={report['overall_status']} "
            f"(enforced={report['enforced_count']}/{report['total_conditions']}, "
            f"violated={report['violated_count']})"
        )
        if args.emit_pytest:
            code = generate_pytest_falsification(
                script_import_module=args.module_name,
                entrypoint=ledger["entrypoint"],
                mode=ledger["mode"],
                reconciliation_report=report,
            )
            args.emit_pytest.write_text(code, encoding="utf-8")
            print(f"[Falsification Pytest Emitted] {args.emit_pytest}")
        if args.emit_html:
            html = render_behavior_first_html(ledger, report)
            args.emit_html.write_text(html, encoding="utf-8")
            print(f"[Behavior-First Browser Review Emitted] {args.emit_html}")
        return 1 if report["violated_count"] > 0 else 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
