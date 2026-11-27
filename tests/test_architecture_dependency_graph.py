"""Guard the project-wide dependency direction between architectural layers."""

import ast
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# The app package is the composition root. GUI code may consume core/services,
# while managers and services stay independent from the GUI and each other.
ALLOWED_LAYER_DEPENDENCIES = {
    "app": {"app", "gui", "managers", "services", "utils"},
    "core": {"core", "services", "utils"},
    "gui": {"core", "gui", "services", "utils"},
    "managers": {"managers", "utils"},
    "services": {"services", "utils"},
    "utils": {"utils"},
}


def _module_name(path: Path) -> str:
    relative = path.relative_to(PROJECT_ROOT).with_suffix("")
    parts = list(relative.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _resolve_import_roots(path: Path, tree: ast.AST) -> set[str]:
    module_name = _module_name(path)
    package_parts = (
        module_name.split(".") if path.name == "__init__.py" else module_name.split(".")[:-1]
    )
    roots = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
            continue

        if not isinstance(node, ast.ImportFrom):
            continue

        if node.level == 0:
            if node.module:
                roots.add(node.module.split(".", 1)[0])
            continue

        # Resolve relative imports so an upward relative import cannot bypass
        # the same layer-boundary rules as an absolute import.
        keep = max(0, len(package_parts) - (node.level - 1))
        target_parts = package_parts[:keep]
        if node.module:
            target_parts.extend(node.module.split("."))
        if target_parts:
            roots.add(target_parts[0])

    return roots


class TestArchitectureDependencyGraph(unittest.TestCase):
    def test_internal_imports_follow_the_allowed_layer_direction(self):
        violations = []
        for layer, allowed in ALLOWED_LAYER_DEPENDENCIES.items():
            layer_dir = PROJECT_ROOT / layer
            for path in layer_dir.rglob("*.py"):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                imported_roots = _resolve_import_roots(path, tree)
                for imported_layer in sorted(imported_roots & ALLOWED_LAYER_DEPENDENCIES.keys()):
                    if imported_layer not in allowed:
                        violations.append(
                            f"{path.relative_to(PROJECT_ROOT)} imports {imported_layer}"
                        )

        self.assertEqual(
            violations,
            [],
            "Architectural dependency direction was violated:\n" + "\n".join(violations),
        )

    def test_gui_does_not_reach_into_application_composition_or_manager_implementations(self):
        violations = []
        for path in (PROJECT_ROOT / "gui").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            imported_roots = _resolve_import_roots(path, tree)
            forbidden = imported_roots & {"app", "managers"}
            if forbidden:
                violations.append(
                    f"{path.relative_to(PROJECT_ROOT)} imports {', '.join(sorted(forbidden))}"
                )

        self.assertEqual(
            violations,
            [],
            "GUI modules must receive application services through injection:\n"
            + "\n".join(violations),
        )


if __name__ == "__main__":
    unittest.main()
