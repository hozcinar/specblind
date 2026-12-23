"""Stage-1 leakage stripper: removes docstrings, comments, and wishful local variable names."""
from __future__ import annotations

import ast
import builtins
import hashlib
import io
import tokenize
from dataclasses import dataclass
from typing import Set


@dataclass(frozen=True)
class StrippedArtifact:
    language: str
    raw_sha256: str
    stripped_sha256: str
    stripped_source: str
    removed_docstrings: int
    removed_comments: int
    anonymized_locals: int


class _PythonSpecStripper(ast.NodeTransformer):
    """Removes module/class/function docstrings and optionally alpha-renames local variables."""

    def __init__(self, anonymize_locals: bool = False, keep_names: Set[str] | None = None) -> None:
        self.anonymize_locals = anonymize_locals
        self.removed_docstrings = 0
        self.anonymized_count = 0
        self._builtin_names = set(dir(builtins)) | (keep_names or set())
        self._name_map: dict[str, str] = {}

    def _strip_doc(self, body: list[ast.stmt]) -> list[ast.stmt]:
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            self.removed_docstrings += 1
            rest = body[1:]
            return rest if rest else [ast.Pass()]
        return body

    def visit_Module(self, node: ast.Module) -> ast.AST:
        node.body = self._strip_doc(node.body)
        self.generic_visit(node)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.body = self._strip_doc(node.body)
        saved_map = dict(self._name_map)
        if self.anonymize_locals:
            arg_names = {a.arg for a in node.args.args + node.args.kwonlyargs}
            if node.args.vararg:
                arg_names.add(node.args.vararg.arg)
            if node.args.kwarg:
                arg_names.add(node.args.kwarg.arg)
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                    nm = sub.id
                    if nm not in arg_names and nm not in self._builtin_names and nm not in self._name_map:
                        self.anonymized_count += 1
                        self._name_map[nm] = f"_v{self.anonymized_count}"
        self.generic_visit(node)
        self._name_map = saved_map
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        node.body = self._strip_doc(node.body)
        self.generic_visit(node)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        node.body = self._strip_doc(node.body)
        self.generic_visit(node)
        return node

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if self.anonymize_locals and node.id in self._name_map:
            node.id = self._name_map[node.id]
        return node


def _count_python_comments(source: str) -> int:
    count = 0
    reader = io.StringIO(source).readline
    for tok_type, _, _, _, _ in tokenize.generate_tokens(reader):
        if tok_type == tokenize.COMMENT:
            count += 1
    return count


def strip_spec_leakage(
    source: str,
    language: str = "python",
    anonymize_locals: bool = False,
) -> StrippedArtifact:
    """Strips comments, prompt headers, and docstrings before Stage-1 behavioral observation."""
    lang = language.lower().strip()
    raw_sha = hashlib.sha256(source.encode("utf-8")).hexdigest()

    if lang == "python":
        comment_count = _count_python_comments(source)
        tree = ast.parse(source)
        imported_names: Set[str] = set()
        defined_funcs: Set[str] = set()
        for nd in ast.walk(tree):
            if isinstance(nd, ast.Import):
                for alias in nd.names:
                    imported_names.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(nd, ast.ImportFrom):
                for alias in nd.names:
                    imported_names.add(alias.asname or alias.name)
            elif isinstance(nd, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defined_funcs.add(nd.name)

        xform = _PythonSpecStripper(
            anonymize_locals=anonymize_locals,
            keep_names=imported_names | defined_funcs,
        )
        cleaned_tree = xform.visit(tree)
        ast.fix_missing_locations(cleaned_tree)
        cleaned_src = ast.unparse(cleaned_tree) + "\n"
        stripped_sha = hashlib.sha256(cleaned_src.encode("utf-8")).hexdigest()
        return StrippedArtifact(
            language="python",
            raw_sha256=raw_sha,
            stripped_sha256=stripped_sha,
            stripped_source=cleaned_src,
            removed_docstrings=xform.removed_docstrings,
            removed_comments=comment_count,
            anonymized_locals=xform.anonymized_count,
        )

    if lang in ("r", "sql"):
        prefix = "#" if lang == "r" else "--"
        kept: list[str] = []
        removed = 0
        for line in source.splitlines():
            stripped = line.lstrip()
            if stripped.startswith(prefix):
                removed += 1
                continue
            kept.append(line)
        cleaned_src = "\n".join(kept).strip() + "\n"
        stripped_sha = hashlib.sha256(cleaned_src.encode("utf-8")).hexdigest()
        return StrippedArtifact(
            language=lang,
            raw_sha256=raw_sha,
            stripped_sha256=stripped_sha,
            stripped_source=cleaned_src,
            removed_docstrings=0,
            removed_comments=removed,
            anonymized_locals=0,
        )

    raise ValueError(f"Unsupported language for Stage-1 stripping: {language}")
