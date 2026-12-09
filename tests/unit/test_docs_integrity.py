"""Documentation integrity tests for design, optimization, HLD, LLD, and testing docs."""

import ast
import re
from pathlib import Path
from typing import Final

import pytest

from src.constants import CSV_ENCODING, DOCS_DIR, PROJECT_ROOT

REQUIRED_DESIGN_DOCS: Final[tuple[str, ...]] = (
    "SRS.md",
    "OPTIMIZATION_PROBLEM.md",
    "HLD.md",
    "LLD.md",
    "TESTING.md",
    "RESULTS.md",
)

SRS_REQUIRED_TOKENS: Final[tuple[str, ...]] = (
    "```mermaid",
    "flowchart",
    "FR-1",
    "NFR-1",
    "UC-1",
    "ESP32-S3",
    "WebSocket",
    "Use-Case",
)

OPTIMIZATION_REQUIRED_TOKENS: Final[tuple[str, ...]] = (
    "DROPOFF",
    "ASSIGN",
    "PICKUP",
    "ElevatorState",
    "Destination Dispatch",
    "Marginal Cost",
    "Trapezoidal",
    "Triangular",
)

HLD_REQUIRED_TOKENS: Final[tuple[str, ...]] = (
    "```mermaid",
    "flowchart",
    "sequenceDiagram",
    "ESP32-S3",
    "/ws/simulate",
    "SimulationEngine",
    "AllocationAlgorithm",
)

LLD_REQUIRED_TOKENS: Final[tuple[str, ...]] = (
    "```mermaid",
    "classDiagram",
    "stateDiagram-v2",
    "ContractValidator",
    "KinematicsEngine",
    "SmartDestinationDispatchAlgorithm",
    "ESP32RemoteAlgorithm",
    "step_until",
    "inject_request",
)

TESTING_REQUIRED_TOKENS: Final[tuple[str, ...]] = (
    "```mermaid",
    "pytest -v",
    "Section-13",
    "additionalProperties: false",
)

RESULTS_REQUIRED_TOKENS: Final[tuple[str, ...]] = (
    "```mermaid",
    "xychart-beta",
    "DROPOFF - ASSIGN",
    "Destination Dispatch Tower",
    "Ariel Tower",
    "python main.py benchmark",
)

MARKDOWN_LINK_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)"
)
MERMAID_BLOCK_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"```mermaid\s*\n(.*?)\n```",
    re.DOTALL,
)
SUPPORTED_MERMAID_PREFIXES: Final[tuple[str, ...]] = (
    "flowchart",
    "graph",
    "sequenceDiagram",
    "classDiagram",
    "stateDiagram-v2",
    "stateDiagram",
    "erDiagram",
    "xychart-beta",
)
EXTERNAL_LINK_PREFIXES: Final[tuple[str, ...]] = (
    "http://",
    "https://",
    "mailto:",
)
MIN_MERMAID_BLOCKS_PER_DIAGRAM_DOC: Final[int] = 1
MIN_DOC_CHAR_COUNT: Final[int] = 1
FIRST_LINE_INDEX: Final[int] = 0


def _read_doc(filename: str) -> str:
    """
    Read a Markdown documentation file from the docs directory as UTF-8 text.

    Input:
        filename (str): Basename of the Markdown file inside docs/.
    Output:
        str: Full UTF-8 text content of the file.
    """
    return (DOCS_DIR / filename).read_text(encoding=CSV_ENCODING)


@pytest.mark.unit
def test_required_design_docs_exist_and_are_non_empty() -> None:
    """
    Verify all Issue #2 documentation files exist and contain substantive content.

    Input:
        None.
    Output:
        None: Raises AssertionError if any required document is missing or empty.
    """
    for filename in REQUIRED_DESIGN_DOCS:
        doc_path: Path = DOCS_DIR / filename
        assert doc_path.is_file(), f"Missing documentation file: {doc_path}"
        content: str = doc_path.read_text(encoding=CSV_ENCODING).strip()
        assert len(content) >= MIN_DOC_CHAR_COUNT, (
            f"Documentation file is empty: {doc_path}"
        )


@pytest.mark.unit
def test_design_docs_contain_required_sections_and_concepts() -> None:
    """
    Verify OPTIMIZATION_PROBLEM.md, HLD.md, LLD.md, TESTING.md, and RESULTS.md
    include all required formal concepts, contract alignment, and architecture diagrams.

    Input:
        None.
    Output:
        None: Raises AssertionError if any expected concept token is missing.
    """
    doc_expectations: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("SRS.md", SRS_REQUIRED_TOKENS),
        ("OPTIMIZATION_PROBLEM.md", OPTIMIZATION_REQUIRED_TOKENS),
        ("HLD.md", HLD_REQUIRED_TOKENS),
        ("LLD.md", LLD_REQUIRED_TOKENS),
        ("TESTING.md", TESTING_REQUIRED_TOKENS),
        ("RESULTS.md", RESULTS_REQUIRED_TOKENS),
    )

    for filename, tokens in doc_expectations:
        content: str = _read_doc(filename)
        for token in tokens:
            assert token in content, (
                f"Expected token '{token}' missing from docs/{filename}"
            )


@pytest.mark.unit
def test_mermaid_blocks_use_supported_diagram_types() -> None:
    """
    Verify every Mermaid diagram block in docs/ starts with a supported Mermaid
    diagram keyword and contains no raw HTML tags.

    Input:
        None.
    Output:
        None: Raises AssertionError if any Mermaid block is malformed.
    """
    for filename in ("SRS.md", "HLD.md", "LLD.md", "TESTING.md", "RESULTS.md"):
        content: str = _read_doc(filename)
        blocks: list[str] = MERMAID_BLOCK_PATTERN.findall(content)
        assert len(blocks) >= MIN_MERMAID_BLOCKS_PER_DIAGRAM_DOC, (
            f"No Mermaid blocks found in docs/{filename}"
        )
        for block in blocks:
            first_line: str = block.strip().splitlines()[FIRST_LINE_INDEX].strip()
            assert first_line.startswith(SUPPORTED_MERMAID_PREFIXES), (
                f"Unsupported Mermaid diagram type '{first_line}' in docs/{filename}"
            )
            assert "<br" not in block.lower(), (
                f"Avoid HTML tags in Mermaid labels inside docs/{filename}"
            )


@pytest.mark.unit
def test_relative_markdown_links_resolve_to_existing_files() -> None:
    """
    Verify every relative file link inside README.md and docs/*.md resolves to
    an existing repository path.

    Input:
        None.
    Output:
        None: Raises AssertionError if any relative Markdown link is broken.
    """
    markdown_files: list[Path] = [
        PROJECT_ROOT / "README.md",
        PROJECT_ROOT / "firmware" / "README.md",
    ] + [
        DOCS_DIR / name for name in REQUIRED_DESIGN_DOCS
    ]
    for md_path in markdown_files:
        text: str = md_path.read_text(encoding=CSV_ENCODING)
        for target in MARKDOWN_LINK_PATTERN.findall(text):
            if target.startswith(EXTERNAL_LINK_PREFIXES):
                continue
            resolved: Path = (md_path.parent / target).resolve()
            assert resolved.exists(), (
                f"Broken relative link '{target}' in {md_path.relative_to(PROJECT_ROOT)}"
            )


@pytest.mark.unit
def test_docs_contain_no_stale_esp32_c6_references() -> None:
    """
    Verify README.md, firmware/README.md, and every file in docs/ have migrated
    cleanly to ESP32-S3 with zero stale ESP32-C6 references.

    Input:
        None.
    Output:
        None: Raises AssertionError if any stale ESP32-C6 token remains.
    """
    markdown_files: list[Path] = [
        PROJECT_ROOT / "README.md",
        PROJECT_ROOT / "firmware" / "README.md",
    ] + [DOCS_DIR / name for name in REQUIRED_DESIGN_DOCS]
    for md_path in markdown_files:
        lower = md_path.read_text(encoding=CSV_ENCODING).lower()
        assert "esp32-c6" not in lower and "esp32c6" not in lower, (
            f"Stale ESP32-C6 reference found in {md_path.relative_to(PROJECT_ROOT)}"
        )


@pytest.mark.unit
def test_lld_class_diagrams_match_real_python_classes_and_methods() -> None:
    """
    Cross-check every class and method declared inside docs/LLD.md Mermaid
    classDiagram blocks against the real AST of src/ (including inheritance).

    Input:
        None.
    Output:
        None: Raises AssertionError if any documented class or method drifts from code.
    """
    class_methods: dict[str, set[str]] = {}
    class_bases: dict[str, list[str]] = {}
    for py_path in (PROJECT_ROOT / "src").rglob("*.py"):
        tree = ast.parse(py_path.read_text(encoding=CSV_ENCODING), filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                class_methods[node.name] = {
                    item.name
                    for item in node.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                }
                class_bases[node.name] = [
                    base.id for base in node.bases if isinstance(base, ast.Name)
                ]

    def resolve_methods(cls_name: str) -> set[str]:
        """
        Collect methods declared on cls_name and its in-repo base classes.

        Input:
            cls_name (str): Class name to inspect.
        Output:
            set[str]: Complete set of declared and inherited method names.
        """
        resolved: set[str] = set(class_methods.get(cls_name, set()))
        for base_name in class_bases.get(cls_name, []):
            resolved |= resolve_methods(base_name)
        return resolved

    lld_text = _read_doc("LLD.md")
    for cls_name, body in re.findall(
        r"class\s+([A-Za-z0-9_]+)\s*\{(.*?)\}", lld_text, re.DOTALL
    ):
        assert cls_name in class_methods, (
            f"LLD.md documents missing class '{cls_name}'"
        )
        available = resolve_methods(cls_name)
        for line in body.splitlines():
            match = re.match(r"\s*[+\-#]([A-Za-z0-9_]+)\s*\(", line)
            if match:
                method_name = match.group(1)
                assert method_name in available, (
                    f"LLD.md documents missing method '{cls_name}.{method_name}'"
                )
