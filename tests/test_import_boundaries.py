import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src"


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


@pytest.mark.parametrize("package", ["backtest", "utils"])
def test_a_package_imports_nothing_from_src_but_itself(package):
    own = f"src.{package}"
    for path in (SRC / package).rglob("*.py"):
        outside = {
            module for module in imported_modules(path) if module.startswith("src") and not module.startswith(own)
        }
        assert not outside, f"{path.relative_to(SRC.parent)} imports {sorted(outside)}"
