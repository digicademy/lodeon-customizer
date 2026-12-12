"""Measure the Customizer's authored sources before adopting quality thresholds."""

import argparse
import ast
import json
import os
import platform
import shutil
import subprocess
import sys
from collections import Counter
from graphlib import CycleError, TopologicalSorter
from importlib.metadata import version
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src"


def python_source_metrics() -> dict[str, object]:
    """Measure dependencies between source modules, including imports inside functions."""
    modules = {}
    for path in sorted(SOURCE.rglob("*.py")):
        parts = path.relative_to(SOURCE).with_suffix("").parts
        is_package = parts[-1] == "__init__"
        name = ".".join(("lodeon_customizer", *(parts[:-1] if is_package else parts)))
        modules[name] = (path, name if is_package else name.rpartition(".")[0])

    dependencies = {}
    definitions = fully_annotated = 0
    for name, (path, package) in modules.items():
        imported: set[str] = set()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = resolve_name("." * node.level + (node.module or ""), package)
                for alias in node.names:
                    child = f"{base}.{alias.name}"
                    imported.add(child if child in modules else base)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                definitions += 1
                args = node.args
                positional = args.posonlyargs + args.args
                if positional and positional[0].arg in ("self", "cls"):
                    positional = positional[1:]
                params = [*positional, *args.kwonlyargs, args.vararg, args.kwarg]
                if node.returns and all(p.annotation for p in params if p is not None):
                    fully_annotated += 1
        dependencies[name] = imported.intersection(modules)

    cycle = None
    try:
        TopologicalSorter(dependencies).prepare()
    except CycleError as error:
        cycle = error.args[1]
    return {
        "modules": len(modules),
        "importEdges": sum(map(len, dependencies.values())),
        "cycleWitness": cycle,
        "functionDefinitions": definitions,
        "fullyAnnotatedSignatures": fully_annotated,
    }


def tool(*command: str, findings: bool = False) -> subprocess.CompletedProcess[str]:
    """Exit 1 is a measured finding for Ruff and mypy. Tool errors abort the baseline."""
    result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8")
    if result.returncode and not (findings and result.returncode == 1 and result.stdout.strip()):
        raise RuntimeError(f"{' '.join(command)}\n{result.stderr or result.stdout}")
    return result


def measure() -> dict[str, object]:
    ruff = [sys.executable, "-m", "ruff"]
    source_options = ["--isolated", "--no-cache", "--target-version", "py312"]
    lint = tool(
        *ruff,
        "check",
        *source_options,
        "--select",
        "C90,E4,E7,E9,F",
        "--config",
        "lint.mccabe.max-complexity = 70",
        "--statistics",
        "--output-format",
        "json",
        "src",
        findings=True,
    )
    rules = {row["code"]: row["count"] for row in json.loads(lint.stdout)}
    formatted = tool(
        *ruff, "format", *source_options, "--line-length", "100", "--check", "src", findings=True
    )
    reformat_files = [
        line for line in formatted.stdout.splitlines() if line.startswith("Would reformat:")
    ]

    typing = tool(
        sys.executable,
        "-m",
        "mypy",
        "--strict",
        "--config-file=",
        "--python-version",
        "3.12",
        "--follow-imports=skip",
        "--cache-dir",
        os.devnull,
        "-O",
        "json",
        "src",
        findings=True,
    )
    type_errors = Counter(
        row["code"]
        for row in map(json.loads, typing.stdout.splitlines())
        if row["severity"] == "error"
    )
    for result, findings in ((lint, rules), (formatted, reformat_files), (typing, type_errors)):
        if result.returncode == 1 and not findings:
            raise RuntimeError(f"{result.args}: {result.stderr or result.stdout}")

    node = shutil.which("node", path=str(Path(sys.executable).parent))
    if node is None:
        raise RuntimeError("Node is missing from the QA environment")
    scripts = sorted(SOURCE.rglob("*.js"))
    for script in scripts:
        tool(node, "--check", str(script))

    def inventory(folder: Path) -> dict[str, int]:
        return dict(
            sorted(
                Counter(
                    file.suffix
                    for file in folder.rglob("*")
                    if file.is_file() and "__pycache__" not in file.parts
                ).items()
            )
        )

    return {
        "platform": sys.platform,
        "versions": {
            "python": platform.python_version(),
            "node": tool(node, "--version").stdout.strip(),
            "ruff": version("ruff"),
            "mypy": version("mypy"),
            "coverage": version("coverage"),
        },
        "srcFilesByExtension": inventory(SOURCE),
        "releaseFilesByExtension": inventory(ROOT / "release"),
        "pythonSource": python_source_metrics(),
        "ruffLintByCode": rules,
        "ruffFilesToFormat": len(reformat_files),
        "mypyErrorsByCode": dict(sorted(type_errors.items())),
        "javascriptFilesSyntaxChecked": len(scripts),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Also write the JSON report to this file")
    args = parser.parse_args()
    try:
        result = json.dumps(measure(), indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(exist_ok=True, parents=True)
            args.output.write_text(result, encoding="utf-8")
        print(result, end="")
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(f"Source baseline failed: {error}")


if __name__ == "__main__":
    main()
