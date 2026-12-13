"""Run package-owned checks against the installed LODEON Customizer."""

import argparse
import json
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from fnmatch import fnmatchcase
from pathlib import Path

from browser_qa import add_browser_options
from qa_credentials import checked_output, check_reports
from qa_setup import ROOT, WORK, checkout_revision, core_revision, environment, prepare


def qa_node(python: Path) -> str:
    node = shutil.which("node", path=str(python.parent))
    if node is None:
        raise ValueError("Node is missing from the QA environment. Run setup again.")
    return node


def static_checks(python: Path, env: dict[str, str], report: Path) -> None:
    report.unlink(missing_ok=True)
    node = qa_node(python)
    installed = json.loads(
        subprocess.check_output(
            [python, "-m", "pip", "--disable-pip-version-check", "list", "--format=json"],
            env=env,
        )
    )
    tools = {
        p["name"]: p["version"] for p in installed if p["name"] in {"coverage", "mypy", "ruff"}
    }
    tools["python"] = subprocess.check_output([python, "--version"], env=env, text=True).strip()
    tools["node"] = subprocess.check_output([node, "--version"], env=env, text=True).strip()
    for package in ("eslint", "prettier", "typescript", "playwright-core"):
        manifest = WORK / "browser/node_modules" / package / "package.json"
        tools[package] = json.loads(manifest.read_bytes())["version"]
    checks = {
        "python": [str(python), "tests/qa_python.py"],
        "frontend": [node, "tests/qa_frontend.cjs"],
        "architecture": [str(python), "tests/qa_architecture.py"],
    }
    results: dict[str, int] = {}
    for name, command in checks.items():
        print(f"Checking {name}", flush=True)
        results[name] = subprocess.run(command, cwd=ROOT, env=env).returncode
    data = {
        "customizerRevision": checkout_revision(ROOT),
        "coreRevision": core_revision(Path(env["LODEON_CORE_ROOT"])),
        "tools": tools,
        "exitCodes": results,
    }
    report.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    failed = [name for name, code in results.items() if code]
    if failed:
        raise ValueError(f"Static checks failed: {', '.join(failed)}. See output above.")
    print(f"Static checks passed. Report: {report}", flush=True)


def check_python_coverage(data: dict) -> None:
    src = ROOT / "src"
    shipped = {path.relative_to(src).as_posix() for path in src.rglob("*.py")}
    measured = {}
    for path, item in data["files"].items():
        parts = Path(path).parts
        name = Path(*parts[parts.index("lodeon_customizer") + 1 :]).as_posix()
        measured[name] = item["summary"]
    if shipped != measured.keys() or not data["meta"]["branch_coverage"]:
        raise ValueError(
            f"Incomplete Python branch coverage or inventory: {sorted(shipped ^ measured.keys())}"
        )
    scores = {"all": data["totals"]["percent_covered"]}
    floors = {"all": 75, "graph_request.py": 85, "grants.py": 90, "local_credentials.py": 83}
    scores.update({name: measured[name]["percent_covered"] for name in floors if name != "all"})
    failures = [
        f"{name} {scores[name]:.2f}% < {floor}%"
        for name, floor in floors.items()
        if scores[name] < floor
    ]
    if failures:
        raise ValueError("Python coverage below minimum: " + ", ".join(failures))


def run_checks(command: str, pattern: str, browser_args: list[str]) -> None:
    reports = WORK / "reports"
    report = reports / "coverage.json"
    frontend = reports / "frontend-coverage.json"
    python, env = environment()
    reports.mkdir(exist_ok=True)
    browser = [str(python), str(ROOT / "tests/browser_qa.py"), *browser_args]
    if command == "editor":
        checked_output([python, ROOT / "tests/editor_qa.py"], cwd=ROOT, env=env)
        return
    if command == "browser":
        checked_output(browser, cwd=ROOT, env=env)
        return
    if command in {"all", "static"}:
        static_checks(python, env, reports / "static.json")
    if command == "static":
        return

    if command in {"audit", "artifacts", "all"}:
        script = "qa_audit.py" if command == "audit" else "qa_artifacts.py"
        checked_output([python, ROOT / "tests" / script], cwd=ROOT, env=env)
        if command != "all":
            return

    tests = ["-m", "unittest", "discover", "-s", "tests", "-p", pattern]
    if not any(fnmatchcase(test.name, pattern) for test in (ROOT / "tests").glob("test_*.py")):
        raise ValueError(f"No test files match {pattern!r} in tests/.")
    if command == "unit":
        checked_output([python, *tests], cwd=ROOT, env=env)
        return

    print("Running installed-package tests with branch coverage", flush=True)
    env["COVERAGE_FILE"] = str(reports / ".coverage")
    coverage = [str(python), "-m", "coverage"]
    checked_output(
        [*coverage, "run", "--branch", "--source=lodeon_customizer", *tests],
        cwd=ROOT,
        env=env,
    )
    subprocess.run([*coverage, "json", "-o", report], cwd=ROOT, env=env, check=True)
    data = json.loads(report.read_text(encoding="utf-8"))
    totals = data["totals"]
    print(
        f"Python coverage: {totals['percent_covered']:.2f}% across {len(data['files'])} modules "
        f"({totals['covered_lines']}/{totals['num_statements']} statements, "
        f"{totals['covered_branches']}/{totals['num_branches']} branches)."
    )
    print(f"QA reports: {reports}", flush=True)
    check_python_coverage(data)
    with TemporaryDirectory(prefix="browser-coverage-", dir=WORK) as captures:
        checked_output(browser, cwd=ROOT, env={**env, "CUSTOMIZER_COVERAGE_DIR": captures})
        subprocess.run(
            [qa_node(python), "tests/frontend-coverage.cjs", "report", captures, frontend],
            cwd=ROOT,
            env=env,
            check=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup", help="Prepare the isolated QA environment.")
    setup.add_argument(
        "--core",
        type=Path,
        required=True,
        help="Core checkout or extracted public Core build inputs.",
    )
    commands.add_parser(
        "all",
        help="Run source quality checks, installed-package tests with coverage and browser workflows.",
    )
    commands.add_parser("static", help="Check source quality, types and architecture.")
    commands.add_parser(
        "editor", help="Test the installed Customizer with a real, isolated Editor and API."
    )
    commands.add_parser("audit", help="Check desktop dependencies against live advisories.")
    commands.add_parser("artifacts", help="Verify the installed wheels and public package inputs.")
    unit = commands.add_parser("unit", help="Run installed-package tests without coverage.")
    unit.add_argument("--pattern", default="test_*.py", help="Test filename pattern inside tests/.")
    browser = commands.add_parser("browser", help="Run the desktop browser workflows.")
    add_browser_options(browser)
    args = parser.parse_args()
    try:
        if args.command == "setup":
            prepare(args.core)
            print("QA environment ready. Run tests/run.py all.")
        else:
            options = sys.argv[2:] if args.command == "browser" else []
            reports = {
                "all": ["static.json", "coverage.json", "frontend-coverage.json", "artifacts.json"],
                "editor": ["editor.json"],
                "static": ["static.json"],
                "artifacts": ["artifacts.json"],
                "audit": ["audit.json"],
            }
            outputs = [WORK / "reports" / name for name in reports.get(args.command, [])]
            for report in outputs:
                report.unlink(missing_ok=True)
            try:
                run_checks(args.command, getattr(args, "pattern", "test_*.py"), options)
            finally:
                check_reports(outputs)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Customizer QA [{args.command}] failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
