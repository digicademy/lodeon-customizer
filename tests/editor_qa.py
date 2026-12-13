"""Run the installed desktop and the selected Core together on isolated loopback services."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from browser_qa import test_desktop
from browser_rdf import graph_fixture
from editor_broker import broker_provider, verify_broker_trace
from editor_reference import editor_reference
from qa_credentials import MODEL_KEY
from qa_setup import ROOT, WORK, checkout_revision, core_revision


def main() -> None:
    core = Path(os.environ["LODEON_CORE_ROOT"])
    target = WORK / "reports/editor.json"
    evidence = {
        "status": "failed",
        "checkedAt": datetime.now(UTC).isoformat(),
        "coreRevision": core_revision(core).removesuffix(" (working tree changes)"),
        "customizerRevision": checkout_revision(ROOT),
        "installedBuild": json.loads(
            files("lodeon_customizer").joinpath("build-info.json").read_bytes()
        ),
    }
    try:
        evidence["stage"] = "reference Editor and API"
        with TemporaryDirectory(prefix="connected-editor-", dir=WORK) as tmp:
            directory = Path(tmp)
            package = directory / "package"
            with editor_reference(core, directory) as reference:
                installed_core = evidence["installedBuild"]["Core revision"].removesuffix(
                    " (working tree changes)"
                )
                if (
                    reference.revision != evidence["coreRevision"]
                    or reference.revision != installed_core
                ):
                    raise ValueError(
                        "The reference instance and installed desktop use different Core revisions. "
                        "Run setup --core PATH again with the selected reference."
                    )
                evidence["stage"] = "desktop and fixture services"
                with graph_fixture(package, large_results=True), broker_provider() as provider_url:
                    with test_desktop(package, directory) as (desktop, _):
                        observations = directory / "browser.json"
                        env = {
                            **os.environ,
                            "PLAYWRIGHT_BROWSERS_PATH": str(WORK / "browser/browsers"),
                            "QA_EDITOR_AUTHOR": reference.author_token,
                            "QA_EDITOR_READER": reference.reader_token,
                            "QA_PROVIDER_KEY": MODEL_KEY,
                        }
                        evidence["stage"] = "connected browser workflow"
                        try:
                            subprocess.run(
                                [
                                    "node",
                                    ROOT / "tests/editor.cjs",
                                    reference.url,
                                    desktop,
                                    provider_url,
                                    observations,
                                ],
                                cwd=ROOT,
                                env=env,
                                timeout=300,
                                check=True,
                            )
                        finally:
                            if observations.is_file():
                                evidence["browser"] = json.loads(observations.read_bytes())
                evidence["stage"] = "correlate broker turn with API trace"
                turn = evidence["browser"]["broker"]
                evidence["trace"] = verify_broker_trace(
                    reference.traces, turn["traceId"], turn["turnId"]
                )
        evidence["status"] = "passed"
        del evidence["stage"]
    finally:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(f"Connected Editor check {evidence['status']}. Report: {target}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"Connected Editor check failed: {error}")
