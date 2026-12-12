"""Exercise the installed desktop UI on loopback with isolated packages and providers."""

import argparse
import os
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from archive_smoke import KEY, Provider, ProviderServer
from qa_setup import ROOT, WORK

CASES = ("connection", "models", "path")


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
        if scenario == "path":
            from browser_rdf import graph_fixture

            fixtures.enter_context(graph_fixture(package))

        executable = [str(app)] if app else [sys.executable, "-m", "lodeon_customizer.cli"]
        port_file = directory / "port"
        with subprocess.Popen(
            [*executable, "--no-browser", "--data", package, "--test-port-file", port_file],
        ) as process:
            try:
                local = desktop_url(process, port_file)
                subprocess.run(
                    [
                        "node",
                        ROOT / "tests/browser.cjs",
                        scenario,
                        engine,
                        local,
                        provider_url,
                    ],
                    cwd=ROOT,
                    env=env,
                    check=True,
                    timeout=180,
                )
                if scenario == "models" and provider.calls != 1:
                    raise RuntimeError(
                        f"Expected one authenticated model request, got {provider.calls}."
                    )
                if scenario == "connection" and process.wait(timeout=10) != 0:
                    raise RuntimeError("The desktop failed to quit normally.")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_browser_options(parser)
    args = parser.parse_args()
    for selected in (args.case,) if args.case else CASES:
        run_case(selected, args.engine, args.app.resolve() if args.app else None)
