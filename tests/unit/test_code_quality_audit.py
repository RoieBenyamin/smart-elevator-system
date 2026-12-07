"""Automated code-quality regression tests enforcing docstrings and typing hygiene."""

import ast
from pathlib import Path

import pytest

from src.constants import CSV_ENCODING, PROJECT_ROOT


@pytest.mark.unit
def test_all_python_modules_classes_and_functions_have_mandatory_docstrings() -> None:
    """
    Verify every Python module in main.py, src/, and tests/ has a module
    docstring and every class, method, and function includes Input:/Output:
    sections per project engineering standards.

    Input:
        None.
    Output:
        None: Raises AssertionError listing any missing docstrings.
    """
    py_files: list[Path] = (
        [PROJECT_ROOT / "main.py"]
        + sorted((PROJECT_ROOT / "src").rglob("*.py"))
        + sorted((PROJECT_ROOT / "tests").rglob("*.py"))
    )
    violations: list[str] = []

    for py_path in py_files:
        tree = ast.parse(py_path.read_text(encoding=CSV_ENCODING))
        rel = py_path.relative_to(PROJECT_ROOT)
        if not ast.get_docstring(tree):
            violations.append(f"{rel}: missing module docstring")
        for node in ast.walk(tree):
            if isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                doc = ast.get_docstring(node) or ""
                if "Input:" not in doc or "Output:" not in doc:
                    violations.append(
                        f"{rel}:{node.lineno} '{node.name}' missing Input/Output docstring"
                    )

    assert not violations, "Docstring audit violations:\n" + "\n".join(violations)
