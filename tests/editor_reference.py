"""Start the real Editor, gateway and API for the package's compatibility check."""

import json
import os
import re
import secrets
import subprocess
import sys
import tarfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

FIXTURE = Path(__file__).resolve().with_name("editor-reference")
CORE_INPUTS = (
    "api",
    "config",
    "editor",
    "mcp",
    "resources",
    "shmarql/site",
    "gateway/nginx.conf",
    "LICENSE",
)


@dataclass(frozen=True)
class ReferenceEditor:
    url: str
    revision: str
    traces: Path
    author_token: str
    reader_token: str


def require_committed_inputs(git: list[str], inputs: tuple[str, ...]) -> None:
    status = subprocess.check_output(
        [*git, "status", "--porcelain", "--untracked-files=normal", "--", *inputs]
    )
    if status:
        raise ValueError(
            "The selected Editor/API sources have local changes. "
            "Use a Core checkout or full source snapshot containing the reference revision to test."
        )


def reference_source(core: Path, work: Path) -> tuple[Path, str]:
    """Build the named commit from tracked sources. Also accept an extracted full CI snapshot."""
    if (core / ".git").exists():
        git = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(core)]
        require_committed_inputs(git, CORE_INPUTS)
        revision = subprocess.check_output(
            [*git, "rev-parse", "--verify", "HEAD"], text=True
        ).strip()
        source = work / "core"
        source.mkdir()
        # The Docker build context excludes deployment settings, user files and the Git directory.
        with subprocess.Popen(
            [*git, "archive", revision, "--", *CORE_INPUTS], stdout=subprocess.PIPE
        ) as archive:
            assert archive.stdout is not None
            with tarfile.open(fileobj=archive.stdout, mode="r|") as files:
                files.extractall(source, filter="data")
            if archive.wait():
                raise RuntimeError("Could not export the selected Core revision.")
    else:
        source = core
        marker = core / "CORE-REVISION"
        revision = marker.read_text(encoding="ascii").strip() if marker.is_file() else ""
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", revision) or not all(
        (source / path).exists() for path in (*CORE_INPUTS, "api/Dockerfile", "editor/Dockerfile")
    ):
        raise ValueError(
            "The Editor check needs a full Core checkout or full public source snapshot with CORE-REVISION."
        )
    return source, revision


def wait_ready(origin: str) -> None:
    client = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            with client.open(origin + "/lodeon/", timeout=3) as page:
                if "text/html" not in page.headers.get("Content-Type", ""):
                    raise ValueError("Unexpected Editor content type.")
            with client.open(origin + "/api/auth/status", timeout=3) as status:
                auth = json.load(status)
                if auth.get("authEnabled") and auth.get("methods", {}).get("token"):
                    return
        except (URLError, OSError):
            pass
        time.sleep(0.25)
    raise RuntimeError("The reference Editor and authenticated API did not become ready.")


@contextmanager
def editor_reference(core: Path, work: Path) -> Iterator[ReferenceEditor]:
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    source, revision = reference_source(core.resolve(), work)
    product = work / "resolved"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "resolver.cli",
            "assemble",
            FIXTURE / "registry.yml",
            source / "config",
            source / "shmarql/site",
            source / "resources",
            product,
        ],
        env={**os.environ, "PYTHONPATH": str(source / "config"), "PYTHONDONTWRITEBYTECODE": "1"},
        cwd=work,
        check=True,
    )
    traces = work / "traces"
    traces.mkdir()
    author, reader = secrets.token_urlsafe(), secrets.token_urlsafe()
    env = {
        **os.environ,
        "QA_CORE_SOURCE": str(source.resolve()),
        "QA_PRODUCT": str(product.resolve()),
        "QA_TRACES": str(traces.resolve()),
        "QA_AUTHOR_TOKEN": author,
        "QA_READER_TOKEN": reader,
        "QA_UID": str(os.getuid() if hasattr(os, "getuid") else 1000),
        "QA_GID": str(os.getgid() if hasattr(os, "getgid") else 1000),
    }
    # The unique Compose project has its own network, service names and dynamic loopback port.
    # An explicit empty env file keeps the developer's Compose deployment separate.
    empty_env = work / "compose.env"
    empty_env.touch()
    compose = [
        "docker",
        "compose",
        "--project-name",
        "customizer-qa-" + uuid4().hex[:12],
        "--env-file",
        str(empty_env),
        "-f",
        str(FIXTURE / "compose.yml"),
    ]
    try:
        subprocess.run([*compose, "up", "-d", "--build"], cwd=work, env=env, check=True)
        binding = subprocess.check_output(
            [*compose, "port", "gateway", "80"], cwd=work, env=env, text=True
        ).strip()
        origin = "http://" + binding
        wait_ready(origin)
        yield ReferenceEditor(origin + "/lodeon/", revision, traces, author, reader)
    finally:
        subprocess.run(
            [*compose, "down", "--rmi", "local", "--timeout", "2"], cwd=work, env=env, check=True
        )
