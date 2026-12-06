"""Structural guardrails: dependency direction and forbidden APIs."""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "dotagents"

ALLOWED_DEPENDENCIES: dict[str, set[str]] = {
    "cli": {"config", "harness", "build", "export", "completion", "errors"},
    "build": {"config", "harness", "content", "render", "sync", "model", "errors"},
    "export": {"config", "harness", "content", "render", "model", "errors"},
    "content": {"config", "frontmatter", "model", "errors"},
    "frontmatter": {"harness", "errors"},
    "render": {"model"},
    "sync": {"config", "model", "errors"},
    "model": {"harness", "errors"},
    "harness": {"config", "errors"},
    "config": {"errors"},
    "completion": {"errors"},
    "errors": set(),
}

MODULES = set(ALLOWED_DEPENDENCIES)


def _module_sources() -> dict[str, Path]:
    return {path.stem: path for path in sorted(SRC.glob("*.py"))}


def _import_targets(tree: ast.AST) -> set[str]:
    targets: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == "dotagents" and len(parts) > 1:
                    targets.add(parts[1])
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            if node.module == "dotagents":
                for alias in node.names:
                    if alias.name in MODULES:
                        targets.add(alias.name)
            elif node.module.startswith("dotagents."):
                targets.add(node.module.split(".")[1])
    return targets


def test_imports_follow_dependency_direction() -> None:
    violations: list[str] = []
    for module, path in _module_sources().items():
        allowed = ALLOWED_DEPENDENCIES.get(module)
        if allowed is None:
            violations.append(f"{path.name}: module is missing from the dependency table")
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for target in sorted(_import_targets(tree)):
            if target != module and target not in allowed:
                violations.append(f"{path.name}: imports {target}")
    assert not violations, "\n".join(violations)


def test_no_cross_module_private_imports() -> None:
    violations: list[str] = []
    for path in _module_sources().values():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                if not node.module.startswith("dotagents"):
                    continue
                for alias in node.names:
                    if alias.name.startswith("_"):
                        violations.append(f"{path.name}: imports {alias.name} from {node.module}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if any(part.startswith("_") for part in alias.name.split(".")):
                        violations.append(f"{path.name}: imports {alias.name}")
    assert not violations, "\n".join(violations)


def test_compile_facade_is_only_imports_and_reexports() -> None:
    facade = SRC / "compile.py"
    if not facade.exists():
        return
    tree = ast.parse(facade.read_text(encoding="utf-8"))
    allowed_nodes = (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign, ast.Expr)
    unexpected = [type(node).__name__ for node in tree.body if not isinstance(node, allowed_nodes)]
    assert not unexpected, f"compile.py contains non-re-export statements: {unexpected}"


def _forbidden_apis() -> dict[str, set[str]]:
    return {
        "tomllib.load": {"config"},
        "yaml.safe_load": {"frontmatter"},
        "symlink_to": {"sync"},
        "absolute": {"config"},
    }


def _dotted(node: ast.AST) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def test_forbidden_apis_stay_in_one_module() -> None:
    violations: list[str] = []
    forbidden = _forbidden_apis()
    for module, path in _module_sources().items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _dotted(node.func)
            for api, allowed in forbidden.items():
                if (name == api or name.endswith(f".{api}")) and module not in allowed:
                    violations.append(f"{path.name}: calls {api}")
            if name in {"re.compile", "compile"} and node.args:
                pattern = node.args[0]
                if (
                    isinstance(pattern, ast.Constant)
                    and isinstance(pattern.value, str)
                    and "---" in pattern.value
                    and module != "frontmatter"
                ):
                    violations.append(f"{path.name}: compiles the frontmatter regex")
    assert not violations, "\n".join(violations)


def test_tag_selection_is_centralized() -> None:
    violations: list[str] = []
    for module, path in _module_sources().items():
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        if module != "content" and "tag selection excluded" in text:
            violations.append(f"{path.name}: logs tag-selection warnings")
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "select"
                and module != "content"
            ):
                violations.append(f"{path.name}: calls a tag selector")
    assert not violations, "\n".join(violations)


MAX_MODULE_LINES = 500
SIZE_ALLOWLIST = {"cli.py", "export.py"}


def test_source_modules_stay_under_size_budget() -> None:
    oversized = [
        f"{path.name}: {len(path.read_text(encoding='utf-8').splitlines())} lines"
        for path in _module_sources().values()
        if path.name not in SIZE_ALLOWLIST
        and len(path.read_text(encoding="utf-8").splitlines()) > MAX_MODULE_LINES
    ]
    assert not oversized, "modules over the line budget:\n" + "\n".join(oversized)
