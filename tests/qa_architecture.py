"""Check dependency direction, cycles and the complexity of reviewed Customizer functions."""

import ast
import json
import re
import subprocess
import sys
from graphlib import CycleError, TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "lodeon_customizer"

# Production imports may point down or sideways. Cycles, including lazy imports, are forbidden.
FOUNDATION = {"configuration", "errors", "graph_request", "local_credentials", "portable_story"}
UI = {
    "desktop",
    "desktop_submission",
    "form_fields",
    "graph_layout",
    "instance_form",
    "sparnatural_preview",
}


def layer(name: str) -> int:
    if name == "cli":
        return 4
    if name == "http_service":
        return 3
    if name in UI or name.endswith(("_page", "_ui", "_view", "_views")):
        return 2
    return 0 if name in FOUNDATION else 1


def import_graph(source: Path) -> dict[str, set[str]]:
    modules = {}
    for path in source.rglob("*.py"):
        parts = path.relative_to(source).with_suffix("").parts
        package = parts[-1] == "__init__"
        name = ".".join((PACKAGE, *(parts[:-1] if package else parts)))
        modules[name] = (path, name if package else name.rpartition(".")[0])
    graph = {}
    for name, (path, parent) in modules.items():
        targets: set[str] = set()
        for node in ast.walk(ast.parse(path.read_bytes(), str(path))):
            if isinstance(node, ast.Import):
                targets.update(item.name for item in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = resolve_name("." * node.level + (node.module or ""), parent)
                for item in node.names:
                    module = f"{base}.{item.name}"
                    targets.add(module if module in modules else base)
        graph[name] = targets.intersection(modules)
    return graph


def check_imports(source: Path) -> tuple[int, int]:
    graph = import_graph(source)
    problems = []
    for name, targets in graph.items():
        for target in sorted(targets):
            if layer(name.removeprefix(PACKAGE + ".")) < layer(target.removeprefix(PACKAGE + ".")):
                problems.append(f"Forbidden dependency: {name} -> {target}")
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        problems.append("Import cycle: " + " -> ".join(error.args[1]))
    if problems:
        raise ValueError("\n".join(problems))
    return len(graph), sum(map(len, graph.values()))


# Ruff's McCabe score per reviewed function. New branches in any one function must be reviewed.
COMPLEXITY = {
    ("http_service.py", "_handle"): 33,
    ("http_service.py", "_serve_desktop"): 15,
    ("http_service.py", "_serve_desktop_get"): 12,
    ("desktop.py", "local_action"): 46,
    ("grants.py", "update"): 13,
    ("broker_form.py", "save_broker"): 8,
    ("broker_policy.py", "policy_from_form"): 17,
    ("graph_execution.py", "graph_action"): 22,
    ("document_sync.py", "_transfer"): 30,
    ("story_sync.py", "batch_row_review"): 17,
}


def check_complexity(source: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--exit-zero",
            "--no-cache",
            "--select",
            "C901",
            "--config",
            "lint.mccabe.max-complexity=0",
            "--output-format",
            "json",
            *sorted({source / file for file, _ in COMPLEXITY}),
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    scores = {}
    for finding in json.loads(result.stdout):
        match = re.fullmatch(r"`(.+)` is too complex \((\d+) > 0\)", finding["message"])
        if not match:
            raise ValueError(f"Unexpected Ruff diagnostic: {finding['message']}")
        scores[Path(finding["filename"]).name, match[1]] = int(match[2])
    for (module, function), limit in COMPLEXITY.items():
        actual = scores.get((module, function))
        if actual is None:
            raise ValueError(
                f"{module}:{function} missing from Ruff complexity output; review its bound."
            )
        if actual > limit:
            raise ValueError(
                f"{module}:{function} complexity {actual} exceeds its reviewed bound {limit}."
            )


if __name__ == "__main__":
    from qa_page_scripts import check_pages

    try:
        count, edges = check_imports(ROOT / "src")
        check_complexity(ROOT / "src")
        print(
            f"Architecture passed: {count} modules, {edges} imports, zero cycles, "
            f"{len(COMPLEXITY)} function complexity bounds.",
            flush=True,
        )
        check_pages()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Architecture check failed: {error}")
