"""Generate a structural inventory for the configurability audit, not a PASS report."""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
SURFACES = ("src/", "adapters/", "scripts/", "ops/", "labs/", "config/")
ROOT_FILES = {"Dockerfile", "pyproject.toml"}
FIELDS = ("path", "surface", "kind", "blob_sha256", "named_entrypoints",
          "configuration_candidates", "numeric_constant_candidates",
          "semantic_review")
PACKAGE_PREFIX = "src/simmer_master/"


def tracked_inputs():
    raw = subprocess.check_output(
        ["git", "-C", str(ROOT), "ls-files", "-z", "--",
         *SURFACES, *sorted(ROOT_FILES)])
    return sorted(part.decode("utf-8") for part in raw.split(b"\0") if part)


def is_numeric(node):
    if isinstance(node, ast.UnaryOp):
        return isinstance(node.op, (ast.UAdd, ast.USub)) and is_numeric(node.operand)
    return isinstance(node, ast.Constant) and type(node.value) in (int, float)


def python_candidates(data):
    tree = ast.parse(data)
    callables, params, named_literals = set(), set(), set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and is_numeric(node.value):
            named_literals.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and is_numeric(node.value) and isinstance(node.target, ast.Name):
            named_literals.add(node.target.id)
        candidates = [(node, "")] if not isinstance(node, ast.ClassDef) else [
            (method, node.name + ".") for method in node.body
            if not node.name.startswith("_") and isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        for item, prefix in candidates:
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if item.name.startswith("_") and item.name != "__init__":
                continue
            full_name = prefix + item.name
            callables.add(full_name)
            args = item.args
            positional = args.posonlyargs + args.args
            optional = positional[len(positional) - len(args.defaults):] + [
                arg for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True)
                if default is not None
            ]
            params.update(full_name + "." + arg.arg for arg in optional)
    fmt = lambda values: ";".join(sorted(values))
    return fmt(callables), fmt(params), fmt(named_literals)


def row(path):
    data = (ROOT / path).read_bytes()
    name = Path(path)
    suffix = name.suffix
    entries = config = constants = ""
    if suffix == ".py":
        entries, config, constants = python_candidates(data)
    elif path == "pyproject.toml":
        entries = ";".join(sorted(tomllib.loads(data.decode())["project"].get("scripts", {})))
    kind = {
        ".py": "python", ".json": "contract_or_config", ".mjs": "javascript",
        ".ipynb": "notebook", ".md": "documentation", ".sql": "migration"
    }.get(suffix, "deployment_or_script")
    if path == "pyproject.toml":
        kind = "package_entrypoint_manifest"
    elif name.name in ("Dockerfile", "compose.yml"):
        kind = "deployment_manifest"
    surface = path.split("/", 1)[0] if "/" in path else "packaging"
    if path.startswith(PACKAGE_PREFIX):
        tail = path.removeprefix(PACKAGE_PREFIX)
        surface = "python/" + (tail.split("/", 1)[0] if "/" in tail else "core")
    return (path, surface, kind, hashlib.sha256(data).hexdigest(),
            entries, config, constants, "PENDING_SEMANTIC_REVIEW")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = [row(path) for path in tracked_inputs()]
    if args.output is None:
        csv.writer(sys.stdout, lineterminator="\n").writerows([FIELDS, *rows])
    else:
        with args.output.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows([FIELDS, *rows])


if __name__ == "__main__":
    main()
