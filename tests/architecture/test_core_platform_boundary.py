"""The core neither imports platform adapters nor supplies them through a lazy export."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from collections import Counter
from importlib.util import resolve_name
from pathlib import Path

import pytest
from tests.architecture.test_core_file_io import _imported_names, _resolve

SOURCE = Path(__file__).resolve().parents[2] / "src"
# Include the domain package (or module) whenever it is introduced.
CORE = (
    "contracts",
    "evaluation",
    "domain",
    "planning",
    "prediction",
    "features",
    "optimization",
    "scenarios",
)
MOVED = {
    "squadopt.contracts.league_list": ["read_league_list"],
    "squadopt.contracts.league_tree": [
        "device_plan_sha256",
        "find_league_tree",
        "legacy_tree_league_id",
        "published_league_trees",
        "read_league_directory",
        "single_league_tree",
        "write_league_directory",
    ],
    "squadopt.evaluation": ["read_phase_c_component_handoff"],
    "squadopt.evaluation.component_handoff": [
        "read_phase_c_component_handoff",
        "_manifest",
        "_file_sha256",
        "_read_csv",
        "_sha256",
    ],
}


def _string(node: ast.expr | None, constants: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return constants.get(node.id) if isinstance(node, ast.Name) else None


def _dynamic_targets(
    call: ast.Call, loader: str, package: str, constants: dict[str, str]
) -> list[str] | None:
    """Resolve both import APIs. An unproven target inside a function must also fail the scan."""
    kwargs = {arg.arg: arg.value for arg in call.keywords}
    if None in kwargs:
        return None

    def argument(index: int, key: str) -> ast.expr | None:
        return call.args[index] if len(call.args) > index else kwargs.get(key)

    name = _string(argument(0, "name"), constants)
    if name is None:
        return None
    if loader == "importlib.import_module":
        anchor = argument(1, "package")
        if name.startswith(".") and not (
            isinstance(anchor, ast.Name) and anchor.id == "__package__"
        ):
            parent = _string(anchor, constants)
            return [resolve_name(name, parent)] if parent else None
        return [resolve_name(name, package)]

    level = argument(4, "level")
    if level is not None:
        if not (isinstance(level, ast.Constant) and isinstance(level.value, int)):
            return None
        name = "." * level.value + name
    base = resolve_name(name, package)
    fromlist = argument(3, "fromlist")
    if (
        base != "squadopt"
        or fromlist is None
        or (isinstance(fromlist, ast.Constant) and fromlist.value is None)
    ):
        return [base]
    if not isinstance(fromlist, (ast.List, ast.Tuple)):
        return None
    targets = [base]
    for item in fromlist.elts:
        child = _string(item, constants)
        if child is None or child == "*":
            return None
        targets.append(f"{base}.{child}")
    return targets


def _scan(source: str, package: str) -> set[str]:
    tree = ast.parse(source)
    names = _imported_names(tree)
    nodes = list(ast.walk(tree))
    bindings = Counter(
        n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    )
    bindings.update(n.arg for n in nodes if isinstance(n, ast.arg))
    constants = {}
    loaders = {"__import__", "builtins.__import__", "importlib.import_module"}
    for statement in nodes:
        if isinstance(statement, (ast.Assign, ast.AnnAssign)):
            left = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            value = _string(statement.value, {})
            for target in left:
                if isinstance(target, ast.Name) and bindings[target.id] == 1 and value is not None:
                    constants[target.id] = value
                if isinstance(target, ast.Name) and isinstance(
                    statement.value, (ast.Name, ast.Attribute)
                ):
                    loader = _resolve(ast.unparse(statement.value), names)
                    if loader in loaders:
                        names[target.id] = loader

    violations = set()
    for node in nodes:
        targets: list[str] = []
        if isinstance(node, ast.Import):
            targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            targets = [f"{base}.{alias.name}" for alias in node.names]
        elif (
            isinstance(node, ast.Call)
            and (loader := _resolve(ast.unparse(node.func), names)) in loaders
        ):
            resolved = _dynamic_targets(node, loader, package, constants)
            if resolved is None:
                violations.add(
                    f"unresolved dynamic import at line {node.lineno}: {ast.unparse(node)}"
                )
            else:
                targets = resolved
        violations.update(
            t for t in targets if t == "squadopt.platform" or t.startswith("squadopt.platform.")
        )
    return violations


def _check_sources(src: Path) -> tuple[dict[str, list[str]], set[str]]:
    imports = {}
    modules = set()
    for name in CORE:
        path = src / "squadopt" / name
        files = [path.with_suffix(".py")] if path.with_suffix(".py").is_file() else []
        for file in [*files, *sorted(path.rglob("*.py"))]:
            parts = file.relative_to(src).with_suffix("").parts
            package = ".".join(parts[:-1])
            module = package if file.stem == "__init__" else ".".join(parts)
            modules.add(module)
            targets = _scan(file.read_text(encoding="utf-8"), package)
            if targets:
                imports[module] = sorted(targets)
    return imports, modules


# Start cold so caches and the order of the wider test suite cannot hide an import. Touch
# actual exports because the old delegated hook loaded its adapter only on attribute access.
PROBE = """
import importlib, json, sys
class Boundary:
    attempted = []
    def find_spec(self, fullname, path, target=None):
        if fullname == 'squadopt.platform' or fullname.startswith('squadopt.platform.'):
            self.attempted.append((source, fullname))
            raise AssertionError(self.attempted)
sys.meta_path.insert(0, Boundary())
for source, moved in json.loads(sys.argv[1]).items():
    module = importlib.import_module(source)
    if not (moved or {'__getattr__', '__dir__'} & vars(module).keys()):
        continue
    advertised = set(dir(module)) | set(getattr(module, '__all__', ()))
    for name in sorted(advertised | set(moved) | {'__boundary_missing_attribute__'}):
        value = getattr(module, name, None)
        if name in moved:
            assert value is None and name not in advertised, (source, name)
assert not Boundary.attempted, Boundary.attempted
"""


def _probe(src: Path, modules: set[str]) -> None:
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            PROBE,
            json.dumps({m: MOVED.get(m, []) for m in sorted(modules)}),
        ],
        env={**os.environ, "PYTHONPATH": str(src)},
        cwd=src,
        check=True,
    )


def test_core_modules_do_not_import_or_lazily_reexport_platform() -> None:
    imports, modules = _check_sources(SOURCE)
    assert MOVED.keys() <= modules
    assert not imports, imports
    _probe(SOURCE, modules)


@pytest.mark.parametrize(
    "statement",
    [
        "import squadopt.platform.storage as documents",
        "from .. import platform",
        "def reader():\n    from squadopt.platform import runs",
        "def __getattr__(name):\n    if name == 'reader':\n        from ..platform import runs",
        "from importlib import import_module as load\n"
        "def reader():\n    load('..platform', __package__)",
        "import importlib as lib\ndef reader():\n    lib.import_module(name='squadopt.platform')",
        "def reader():\n    __import__('squadopt.platform.storage')",
        "from importlib import import_module as load\n"
        "def reader():\n    target = 'squadopt.platform'\n    load(target)",
        "def reader(unknown):\n    __import__(unknown)",
        "def reader():\n    __import__('platform', globals(), level=2)",
        "def reader():\n    __import__('squadopt', fromlist=('platform',))",
        "def reader(names):\n    __import__('squadopt', fromlist=names)",
        "import importlib\nloader = importlib.import_module\ndef reader(path):\n    loader(path)",
    ],
)
def test_scan_catches_platform_routes_inside_functions(statement: str) -> None:
    assert _scan(statement, "squadopt.domain")


def test_an_internal_lazy_export_is_allowed() -> None:
    source = (
        "from importlib import import_module as load\n"
        "def __getattr__(name):\n"
        "    target = '.records'\n"
        "    return getattr(load(target, __package__), name)\n"
    )
    assert not _scan(source, "squadopt.domain")
