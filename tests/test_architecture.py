"""The dependency rules in docs/HLD.md, checked: imports point inwards only."""

import ast
from pathlib import Path

import pytest

import ideation_agent

ROOT = Path(ideation_agent.__file__).parent

# Module prefix -> package modules it must never import, at the top level or inside a function.
FORBIDDEN = {
    "core": ("artifacts", "tools", "pipeline", "background", "status", "ui", "__main__"),
    "artifacts": ("pipeline", "background", "status", "ui", "__main__", "core.agent", "core.workflow", "core.nodes"),
    "tools": ("core", "artifacts", "pipeline", "ui"),
    "pipeline": ("ui", "__main__", "core.agent", "core.providers"),
    "core.spec": ("core",),
    "core.providers": ("core.agent", "core.workflow", "core.nodes"),
    "core.nodes": ("core.agent", "core.providers", "core.workflow"),
    "core.workflow": ("core.agent", "core.providers"),
}


def _name(path):
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _imports(path):
    """Package modules this file imports, as dotted names relative to ideation_agent."""
    package = path.relative_to(ROOT).parent.parts
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = [*package[: len(package) - node.level + 1], *(node.module or "").split(".")]
            elif (node.module or "").split(".")[0] == "ideation_agent":
                base = node.module.split(".")[1:]
            else:
                continue
            prefix = ".".join(p for p in base if p)
            yield prefix
            yield from (f"{prefix}.{a.name}".strip(".") for a in node.names)
        elif isinstance(node, ast.Import):
            yield from (a.name.removeprefix("ideation_agent.") for a in node.names if "ideation_agent." in a.name)


def _within(name, prefix):
    return name == prefix or name.startswith(prefix + ".")


@pytest.mark.parametrize("path", sorted(ROOT.rglob("*.py")), ids=_name)
def test_module_respects_the_dependency_rules(path):
    module = _name(path)
    banned = [b for prefix, names in FORBIDDEN.items() if _within(module, prefix) for b in names]
    broken = sorted({i for i in _imports(path) for b in banned if i and _within(i, b)})
    assert not broken, f"{module} must not import {broken}"
