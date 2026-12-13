"""Exercise the installed desktop UI on loopback with isolated packages and providers."""

import argparse
import os
import shutil
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from archive_smoke import KEY, Provider, ProviderServer
from qa_credentials import GIT_KEY, RAGFLOW_KEY, ZOTERO_KEY
from qa_setup import ROOT, WORK

CASES = (
    "connection",
    "models",
    "path",
    "path-options",
    "designer",
    "prompt-drafts",
    "workspace",
    "search-explorer",
    "graph-sources",
    "authoring",
    "stories",
    "documents",
)


FIXTURE_SERVICES = {"stories", "documents"}


def add_browser_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--case", choices=CASES, help="Run a single workflow.")
    parser.add_argument("--engine", choices=("chromium", "firefox", "webkit"), default="chromium")
    parser.add_argument(
        "--app", type=Path, help="Run an extracted executable instead of the installed wheel."
    )


def desktop_url(process: subprocess.Popen[bytes], port_file: Path) -> str:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Test desktop exited during startup ({process.returncode}).")
        if port_file.is_file() and (port := port_file.read_text(encoding="ascii").strip()):
            return f"http://127.0.0.1:{int(port)}"
        time.sleep(0.1)
    raise TimeoutError("Test desktop did not publish its loopback port within 60 seconds.")


@contextmanager
def test_desktop(package: Path, directory: Path, app: Path | None = None):
    """Start an isolated installed desktop, including normal shutdown on a failed check."""
    executable = [str(app)] if app else [sys.executable, "-m", "lodeon_customizer.cli"]
    port_file = directory / "port"
    with subprocess.Popen(
        [*executable, "--no-browser", "--data", package, "--test-port-file", port_file],
    ) as process:
        try:
            yield desktop_url(process, port_file), process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


def run_case(scenario: str, engine: str, app: Path | None) -> None:
    print(f"Testing browser workflow: {scenario}", flush=True)
    with TemporaryDirectory(prefix="browser-", dir=WORK) as tmp, ExitStack() as fixtures:
        directory = Path(tmp)
        package = directory / "package"
        package.mkdir()
        env = {
            **os.environ,
            "PLAYWRIGHT_BROWSERS_PATH": str(WORK / "browser/browsers"),
        }
        provider_url = ""
        if scenario == "models":
            provider = fixtures.enter_context(ProviderServer(("127.0.0.1", 0), Provider))
            Thread(target=provider.serve_forever, daemon=True).start()
            fixtures.callback(provider.shutdown)
            provider_url = f"http://127.0.0.1:{provider.server_port}/v1"
            env["QA_PROVIDER_KEY"] = KEY
        if scenario == "workspace":
            from browser_workspace import prepare_workspace

            prepare_workspace(package)
            env["QA_WORKSPACE"] = str(directory)
        if scenario == "authoring":
            from browser_graph_fixture import graph_authoring_fixture

            env["QA_GRAPH_PACKAGE"] = str(package)
            provider_url = fixtures.enter_context(graph_authoring_fixture(package))
        if scenario in (
            "path",
            "path-options",
            "designer",
            "prompt-drafts",
            "search-explorer",
            "graph-sources",
        ):
            from browser_rdf import graph_fixture, EXPLORER_DATA

            endpoint = fixtures.enter_context(graph_fixture(package))
            if scenario == "graph-sources":
                from browser_graph_fixture import package_model_fixture

                env["QA_GRAPH_PACKAGE"] = str(package)
                provider_url = fixtures.enter_context(package_model_fixture(package))
            if scenario == "search-explorer":
                endpoint.rdf.parse(data=EXPLORER_DATA, format="turtle")

        def drive(local: str) -> None:
            subprocess.run(
                ["node", ROOT / "tests/browser.cjs", scenario, engine, local, provider_url],
                cwd=ROOT,
                env=env,
                check=True,
                timeout=180,
            )

        if scenario in FIXTURE_SERVICES:
            from browser_sync import sync_desktop

            if app:
                raise ValueError(
                    f"{scenario} requires isolated service fixtures. Choose a native-app workflow with --case."
                )
            if scenario == "stories":
                env["QA_GIT_KEY"] = GIT_KEY
            else:
                env.update(QA_RAGFLOW_KEY=RAGFLOW_KEY, QA_ZOTERO_KEY=ZOTERO_KEY)
            drive(fixtures.enter_context(sync_desktop(package, scenario)))
            return

        with test_desktop(package, directory, app) as (local, process):
            drive(local)
            if scenario == "models" and provider.calls != 1:
                raise RuntimeError(
                    f"Expected one authenticated model request, got {provider.calls}."
                )
            if scenario == "connection" and process.wait(timeout=10) != 0:
                raise RuntimeError("The desktop failed to quit normally.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_browser_options(parser)
    args = parser.parse_args()
    selected_cases = (
        (args.case,)
        if args.case
        else [case for case in CASES if not args.app or case not in FIXTURE_SERVICES]
    )
    with ExitStack() as run:
        if os.environ.get("CUSTOMIZER_COVERAGE_DIR"):
            if args.app:
                parser.error(
                    "Coverage uses the installed package. Run a native app with browser --app."
                )
            temporary = Path(run.enter_context(TemporaryDirectory(prefix="coverage-ui-", dir=WORK)))
            installed = Path(find_spec("lodeon_customizer").origin).parent
            instrumented = temporary / installed.name
            shutil.copytree(installed, instrumented, ignore=shutil.ignore_patterns("__pycache__"))
            baseline = temporary / "baseline.json"
            subprocess.run(
                [
                    "node",
                    ROOT / "tests/frontend-coverage.cjs",
                    "instrument",
                    instrumented,
                    baseline,
                ],
                check=True,
            )
            os.environ["CUSTOMIZER_COVERAGE_BASELINE"] = str(baseline)
            os.environ["PYTHONPATH"] = os.pathsep.join([str(temporary), os.environ["PYTHONPATH"]])
            sys.path.insert(0, str(temporary))
        for selected in selected_cases:
            run_case(selected, args.engine, args.app.resolve() if args.app else None)
