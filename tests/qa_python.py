"""Lint all application and release Python and type-check the reviewed runtime boundaries."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    core = Path(os.environ["LODEON_CORE_ROOT"]).resolve()
    # Read the same typed resolver and runtime interfaces used to build this desktop app.
    env = {
        **os.environ,
        "MYPYPATH": os.pathsep.join(str(core / folder) for folder in ("config", "api")),
    }
    for arguments in (
        ["ruff", "check", "src", "release"],
        ["ruff", "format", "--check", "src", "release"],
        ["mypy", "--config-file", "pyproject.toml"],
    ):
        subprocess.run([sys.executable, "-m", *arguments], cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
