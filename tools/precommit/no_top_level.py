#!/usr/bin/env python3
from __future__ import annotations

import ast
import os
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    col: int
    statement: str


def _is_test_file(path: str) -> bool:
    return os.path.basename(path).startswith("test_")


def _matches_module(imported: str, forbidden_module: str) -> bool:
    return imported == forbidden_module or imported.startswith(f"{forbidden_module}.")


def _is_forbidden_import(node: ast.AST, forbidden_module: str) -> bool:
    if isinstance(node, ast.Import):
        return any(_matches_module(alias.name, forbidden_module) for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        if node.module is None:
            return False
        return _matches_module(node.module, forbidden_module)
    return False


def _is_type_checking_test(expr: ast.AST) -> bool:
    # Common patterns:
    # - from typing import TYPE_CHECKING; if TYPE_CHECKING: ...
    # - import typing; if typing.TYPE_CHECKING: ...
    if isinstance(expr, ast.Name):
        return expr.id == "TYPE_CHECKING"
    if isinstance(expr, ast.Attribute) and expr.attr == "TYPE_CHECKING":
        # Be permissive about the base name to also cover `import typing as t`.
        return isinstance(expr.value, ast.Name)
    return False


class _Checker(ast.NodeVisitor):
    def __init__(self, path: str, forbidden_module: str) -> None:
        self._path = path
        self._forbidden_module = forbidden_module
        self._in_function = 0
        self._in_type_checking = 0
        self.violations: list[Violation] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
        self._in_function += 1
        self.generic_visit(node)
        self._in_function -= 1

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
        self._in_function += 1
        self.generic_visit(node)
        self._in_function -= 1

    def visit_Lambda(self, node: ast.Lambda) -> None:  # noqa: N802
        self._in_function += 1
        self.generic_visit(node)
        self._in_function -= 1

    def visit_If(self, node: ast.If) -> None:  # noqa: N802
        # Ignore imports guarded by TYPE_CHECKING at module scope.
        if self._in_function == 0 and _is_type_checking_test(node.test):
            self._in_type_checking += 1
            for child in node.body:
                self.visit(child)
            self._in_type_checking -= 1
            for child in node.orelse:
                self.visit(child)
            return

        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:  # noqa: N802
        if (
            self._in_function == 0
            and self._in_type_checking == 0
            and _is_forbidden_import(node, self._forbidden_module)
        ):
            stmt = (
                ast.get_source_segment(self._source, node)
                if hasattr(self, "_source")
                else f"import {self._forbidden_module}"
            )
            self.violations.append(
                Violation(
                    self._path,
                    getattr(node, "lineno", 1),
                    getattr(node, "col_offset", 0),
                    stmt or f"import {self._forbidden_module}",
                )
            )
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:  # noqa: N802
        if (
            self._in_function == 0
            and self._in_type_checking == 0
            and _is_forbidden_import(node, self._forbidden_module)
        ):
            stmt = (
                ast.get_source_segment(self._source, node)
                if hasattr(self, "_source")
                else f"from {self._forbidden_module} import ..."
            )
            self.violations.append(
                Violation(
                    self._path, getattr(node, "lineno", 1), getattr(node, "col_offset", 0), stmt
                )
            )
        self.generic_visit(node)

    def check_source(self, source: str) -> None:
        # Keep a reference for source_segment extraction.
        self._source = source  # type: ignore[attr-defined]
        tree = ast.parse(source, filename=self._path)
        self.visit(tree)


def check_file(path: str, forbidden_module: str) -> list[Violation]:
    if not path.endswith(".py") or _is_test_file(path):
        return []

    try:
        with open(path, encoding="utf-8") as f:
            source = f.read()
    except OSError:
        return []

    checker = _Checker(path, forbidden_module)
    try:
        checker.check_source(source)
    except SyntaxError:
        # Let other hooks/tools deal with syntax errors.
        return []
    return checker.violations


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: no_top_level.py <module> [files...]", file=sys.stderr)
        return 2

    forbidden_module = argv[1]
    paths = [p for p in argv[2:] if p.endswith(".py")]

    violations: list[Violation] = []
    for path in paths:
        violations.extend(check_file(path, forbidden_module))

    if not violations:
        return 0

    print(f"Top-level imports of `{forbidden_module}` are not allowed (except in test_*.py).")
    for v in violations:
        print(f"{v.path}:{v.line}:{v.col}: {v.statement.strip()}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
