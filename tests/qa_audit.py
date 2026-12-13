"""Check the native desktop build's resolved dependencies and their OSV advisories."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from importlib.metadata import distribution
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from qa_setup import PYINSTALLER_REQUIREMENT, ROOT, WORK, checkout_revision, core_revision
from build import ARCH, SYSTEM

FIRST_PARTY = {"lodeon-customizer", "lodeon-model-runtime"}
OSV = "https://api.osv.dev/v1"


def python_packages(roots):
    """Follow installed requirements with this interpreter's markers and selected extras."""
    pending = [Requirement(name) for name in roots]
    visited = set()
    packages = {}
    while pending:
        req = pending.pop()
        name = canonicalize_name(req.name)
        installed = distribution(name)
        if req.specifier and not req.specifier.contains(installed.version, prereleases=True):
            raise ValueError(f"Installed {name} does not meet {req.specifier}.")
        packages[name] = installed.version
        for extra in {"", *req.extras}:
            if (name, extra) in visited:
                continue
            visited.add((name, extra))
            for raw in installed.requires or []:
                child = Requirement(raw)
                if child.marker is None or child.marker.evaluate({"extra": extra}):
                    pending.append(child)
    return sorted(packages.items())


def npm_packages(tree):
    """Read npm's logical installed tree, excluding optional packages absent on this host."""
    if not tree.get("dependencies"):
        raise ValueError("The staged desktop frontend has no installed dependencies.")
    packages = set()
    pending = [tree]
    while pending:
        for name, item in pending.pop().get("dependencies", {}).items():
            if not item:  # npm ls emits {} for absent platform-specific optional packages.
                continue
            if not item.get("version") or item.get("missing") or item.get("invalid"):
                raise ValueError(f"Incomplete installed npm package: {name}.")
            packages.add((item.get("name", name), item["version"]))
            pending.append(item)
    if not packages:
        raise ValueError("No installed npm package versions found.")
    return sorted(packages)


def osv_json(path, data=None):
    payload = None if data is None else json.dumps(data).encode()
    request = Request(OSV + path, data=payload, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=30) as reply:
        return json.load(reply)


def advisory_matches(coordinates, fetch=osv_json):
    matches = {}
    for start in range(0, len(coordinates), 200):
        batch = coordinates[start : start + 200]
        queries = [
            {"package": {"ecosystem": ecosystem, "name": name}, "version": version}
            for ecosystem, name, version in batch
        ]
        results = fetch("/querybatch", {"queries": queries})["results"]
        for coordinate, result in zip(batch, results, strict=True):
            if not isinstance(result, dict) or result.keys() - {"vulns", "next_page_token"}:
                raise ValueError("Unexpected OSV package result.")
            if result.get("next_page_token"):
                raise ValueError("OSV returned a partial package result.")
            vulnerabilities = result.get("vulns", [])
            if not isinstance(vulnerabilities, list):
                raise ValueError("Unexpected OSV vulnerability list.")
            for item in vulnerabilities:
                matches.setdefault(item["id"], []).append(coordinate)

    def details(advisory_id):
        record = fetch("/vulns/" + quote(advisory_id, safe=""))
        if record["id"] != advisory_id:
            raise ValueError("OSV returned a different advisory ID.")
        level = str(record.get("database_specific", {}).get("severity", "UNKNOWN")).upper()
        severity = {"MEDIUM": "MODERATE"}.get(level, level)
        if severity not in {"LOW", "MODERATE", "HIGH", "CRITICAL"}:
            severity = "UNKNOWN"
        return {"id": advisory_id, "severity": severity, "packages": matches[advisory_id]}

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(details, sorted(matches)))


def advisory_status(advisories):
    levels = {item["severity"] for item in advisories}
    if "UNKNOWN" in levels:
        return "incomplete"
    return "failed" if levels & {"HIGH", "CRITICAL"} else "passed"


def main(ui: Path, target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "checkedAt": datetime.now(UTC).isoformat(),
        "platform": f"{sys.platform}-{platform.machine()}",
        "target": f"{SYSTEM}-{ARCH}",
        "python": platform.python_version(),
        "source": OSV,
        "consistency": {},
        "packages": {},
        "advisoryStatus": "incomplete",
        "advisories": [],
    }
    stage = "reading native build inputs"
    try:
        report["customizerRevision"] = checkout_revision(ROOT)
        report["coreRevision"] = core_revision(Path(os.environ["LODEON_CORE_ROOT"]))
        stage = "checking installed package consistency"
        report["consistency"]["pipCheck"] = subprocess.run(
            [sys.executable, "-m", "pip", "check"]
        ).returncode
        npm = shutil.which("npm", path=str(Path(sys.executable).parent))
        if not npm:
            raise ValueError("The installed Node wheel has no npm executable.")
        tree = subprocess.run(
            [npm, "ls", "--all", "--long", "--json"], cwd=ui, stdout=subprocess.PIPE
        )
        report["consistency"]["npmLs"] = tree.returncode
        stage = "collecting the resolved Python and npm packages"
        packages = report["packages"]
        packages["pythonRuntime"] = python_packages(sorted(FIRST_PARTY))
        packages["pythonBuild"] = python_packages([PYINSTALLER_REQUIREMENT, "nodejs-wheel", "pip"])
        packages["desktopFrontend"] = npm_packages(json.loads(tree.stdout))
        coordinates = {
            ("PyPI", name, version)
            for name, version in packages["pythonRuntime"] + packages["pythonBuild"]
            if name not in FIRST_PARTY
        }
        coordinates.update(("npm", name, version) for name, version in packages["desktopFrontend"])
        stage = "looking up public packages and advisory details in OSV"
        report["advisories"] = advisory_matches(sorted(coordinates))
        report["advisoryStatus"] = advisory_status(report["advisories"])
        if report["advisoryStatus"] == "incomplete":
            report["error"] = "At least one advisory has no recognized severity."
    except Exception as error:
        # Avoid storing response bodies, npm diagnostics, URLs or local paths in public reports.
        report["error"] = f"Audit failed while {stage} ({type(error).__name__})."
    if "error" in report:
        print(report["error"], file=sys.stderr)
    report["passed"] = report["advisoryStatus"] == "passed" and all(
        code == 0 for code in report["consistency"].values()
    )
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for finding in report["advisories"]:
        if finding["severity"] in {"HIGH", "CRITICAL", "UNKNOWN"}:
            print(f"{finding['severity']} {finding['id']} {finding['packages']}")
    outcome = "passed" if report["passed"] else "failed"
    print(
        f"Desktop dependency audit {outcome}. Advisory gate: {report['advisoryStatus']}. Report: {target}"
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ui", type=Path, default=WORK / "ui")
    parser.add_argument("--report", type=Path, default=WORK / "reports/audit.json")
    args = parser.parse_args()
    raise SystemExit(main(args.ui, args.report))
