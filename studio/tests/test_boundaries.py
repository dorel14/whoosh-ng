"""Core/Studio boundary: the engine never imports Studio, Studio uses only public modules."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1] / "whoosh_ng_studio"
CORE = Path(__file__).resolve().parents[2] / "src"


def _imports(root: Path) -> Iterator[tuple[Path, str]]:
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                yield from ((path, alias.name) for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                yield path, node.module


def test_core_never_imports_studio_or_nicegui() -> None:
    bad = [
        (str(path), module)
        for path, module in _imports(CORE)
        if module.split(".")[0] in {"nicegui", "whoosh_ng_studio"}
    ]
    assert bad == []


def test_studio_imports_only_public_engine_modules() -> None:
    bad = [
        (path.name, module)
        for path, module in _imports(STUDIO)
        if module.split(".")[0] in {"whoosh", "whoosh_modern", "whoosh_fastapi"}
        and any(part.startswith("_") for part in module.split("."))
    ]
    assert bad == []
