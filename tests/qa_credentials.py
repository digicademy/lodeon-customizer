"""Recognize the synthetic credentials used by the package's own acceptance fixtures."""

import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

MODEL_KEY = "fixture-only-desktop-secret"
GIT_KEY = "fixture-only-git-secret"
RAGFLOW_KEY = "fixture-only-ragflow-secret"
ZOTERO_KEY = "fixture-only-zotero-secret"
MODEL_FAILURE_KEY = "test-only-private-token"
IMPORT_ENV_KEY = "secret-from-env"
IMPORT_INLINE_KEY = "secret-inline"
IMPORT_PRIVATE_VALUE = "fixture-only-private-setting"

MARKERS = tuple(
    value.encode()
    for value in (
        MODEL_KEY,
        GIT_KEY,
        RAGFLOW_KEY,
        ZOTERO_KEY,
        MODEL_FAILURE_KEY,
        IMPORT_ENV_KEY,
        IMPORT_INLINE_KEY,
        IMPORT_PRIVATE_VALUE,
    )
)


def contains_credential(data: bytes) -> bool:
    return any(marker in data for marker in MARKERS)


def check_public(data: bytes, surface: str) -> None:
    if contains_credential(data):
        raise ValueError(f"Synthetic credential exposed in {surface}.")


def checked_output(
    command: Sequence[str | os.PathLike[str]], *, cwd: Path, env: Mapping[str, str]
) -> None:
    """Check both output streams before displaying them, including a failed test's output."""
    found = False
    with subprocess.Popen(
        command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as child:
        assert child.stdout is not None
        for line in child.stdout:
            if contains_credential(line):
                found = True
            else:
                print(line.decode("utf-8", errors="replace").rstrip("\r\n"), flush=True)
        status = child.wait()
    if found:
        raise ValueError(
            "A QA process emitted a synthetic credential. Its output line was suppressed."
        )
    if status:
        raise subprocess.CalledProcessError(status, command)


def check_reports(paths: list[Path]) -> None:
    exposed = [p for p in paths if p.is_file() and contains_credential(p.read_bytes())]
    for path in exposed:
        path.unlink()
    if exposed:
        raise ValueError("Synthetic credential in QA report: " + ", ".join(p.name for p in exposed))
