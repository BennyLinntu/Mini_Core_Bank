"""Keeps the layers apart. The inner layers must not know about the outer ones."""

import ast
from pathlib import Path

import pytest

import bank

ROOT = Path(bank.__file__).parent

FORBIDDEN = {
    "domain": ("bank.products", "bank.services", "bank.storage", "bank.api", "fastapi", "psycopg"),
    "products": ("bank.services", "bank.storage", "bank.api", "fastapi", "psycopg"),
    "storage": ("bank.services", "bank.api", "fastapi"),
    "services": ("bank.api", "fastapi"),
}


def imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names |= {f"{node.module}.{alias.name}" for alias in node.names}
    return names


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_layer_does_not_import_outwards(layer):
    for path in (ROOT / layer).rglob("*.py"):
        for name in imports(path):
            assert not name.startswith(FORBIDDEN[layer]), f"{path.name} imports {name}"


def test_products_never_read_the_clock():
    """Products must give the same answer when a day is run again."""
    for path in (ROOT / "products").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert ".now(" not in text, path.name
        assert ".today(" not in text, path.name


def test_money_is_never_a_float():
    for folder in ("domain", "products", "services", "storage"):
        for path in (ROOT / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                is_float = isinstance(node, ast.Constant) and isinstance(node.value, float)
                assert not is_float, f"{path.name}:{node.lineno}"
                is_call = isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                assert not (is_call and node.func.id == "float"), f"{path.name}:{node.lineno}"
