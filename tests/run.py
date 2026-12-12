"""Run package-owned checks against the installed LODEON Customizer."""

import argparse
import json
import shutil
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

from browser_qa import add_browser_options
from qa_setup import ROOT, WORK, checkout_revision, core_revision, environment, prepare


def static_checks(python: Path, env: dict[str, str], report: Path) -> None:
    report.unlink(missing_ok=True)
    node = shutil.which("node", path=str(python.parent))
    if node is None:
        raise ValueError("Node is missing from the QA environment. Run setup again.")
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
        "exitCodes": results,
    }
    report.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    failed = [name for name, code in results.items() if code]
    if failed:
        raise ValueError(f"Static checks failed: {', '.join(failed)}. See output above.")
    print(f"Static checks passed. Report: {report}", flush=True)


def run_checks(command: str, pattern: str, browser_args: list[str]) -> None:
    python, env = environment()
    reports = WORK / "reports"
    reports.mkdir(exist_ok=True)
    browser = [str(python), str(ROOT / "tests/browser_qa.py"), *browser_args]
    if command == "browser":
        subprocess.run(browser, env=env, check=True)
        return
    if command in {"all", "static"}:
        static_checks(python, env, reports / "static.json")
    if command == "static":
        return

    tests = ["-m", "unittest", "discover", "-s", "tests", "-p", pattern]
    if not any(fnmatchcase(test.name, pattern) for test in (ROOT / "tests").glob("test_*.py")):
        raise ValueError(f"No test files match {pattern!r} in tests/.")
    if command == "unit":
        subprocess.run([python, *tests], cwd=ROOT, env=env, check=True)
        return

    print("Running installed-package tests with branch coverage", flush=True)
    report = reports / "coverage.json"
    report.unlink(missing_ok=True)
    env["COVERAGE_FILE"] = str(reports / ".coverage")
    coverage = [str(python), "-m", "coverage"]
    subprocess.run(
        [*coverage, "run", "--branch", "--source=lodeon_customizer", *tests],
        cwd=ROOT,
        env=env,
        check=True,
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
    subprocess.run(browser, cwd=ROOT, env=env, check=True)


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
            run_checks(args.command, getattr(args, "pattern", "test_*.py"), options)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Customizer QA [{args.command}] failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
