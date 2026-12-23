"""SpecBlind: Non-circular specification checks for AI-generated research software."""

__version__ = "0.1.0"

from .stripper import strip_spec_leakage
from .observer import observe_python_callable, verify_stage1_seal
from .reconciler import reconcile_against_card, audit_test_suite_circularity, generate_pytest_falsification
from .browser import render_behavior_first_html

__all__ = [
    "__version__",
    "strip_spec_leakage",
    "observe_python_callable",
    "verify_stage1_seal",
    "reconcile_against_card",
    "audit_test_suite_circularity",
    "generate_pytest_falsification",
    "render_behavior_first_html",
]
