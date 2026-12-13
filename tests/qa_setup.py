"""Prepare the same installed package as a native build, without packaging the app."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from venv import EnvBuilder

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build" / "qa"
STAMP = WORK / "setup.json"
PYTHON = WORK / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
QA_REQUIREMENTS = ROOT / "tests" / "requirements-qa.txt"

# Both native releases and package QA use the desktop build's public input staging.
sys.path.insert(0, str(ROOT / "release"))
from build import PYINSTALLER_REQUIREMENT, checkout_revision, package_environment, stage_packages  # noqa: E402
from build_ui import EDITOR_FILES  # noqa: E402


def source_digest(core: Path) -> str:
    """Detect changes to sources installed or compiled once during setup."""
    digest = hashlib.sha256()
    inputs = (
        (
            ROOT,
            (
                "src",
                "pyproject.toml",
                "config.yml",
                "lodeon.package.yml",
                "release/build_ui.py",
                "release/build.py",
                "release/compile-ui.mjs",
                "tests/requirements-qa.txt",
                "tests/package.json",
                "tests/package-lock.json",
            ),
        ),
        (core, ("api/lodeon_model_runtime", "api/pyproject.toml", "LICENSE")),
        (core / "editor", ("package.json", "package-lock.json", *EDITOR_FILES)),
    )
    for root, names in inputs:
        for name in names:
            path = root / name
            files = sorted(path.rglob("*")) if path.is_dir() else [path]
            for file in files:
                relative = file.relative_to(root)
                if "__pycache__" in relative.parts or file.is_dir():
                    continue
                digest.update(relative.as_posix().encode() + b"\0")
                digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def core_revision(core: Path) -> str:
    """Accept the public revision file from release CI or a developer checkout."""
    marker = core / "CORE-REVISION"
    return (
        marker.read_text(encoding="ascii").strip() if marker.is_file() else checkout_revision(core)
    )


def prepare_frontend_tools(env: dict[str, str]) -> None:
    """Install the package's locked frontend checks, Playwright and its matching Chromium."""
    directory = WORK / "browser"
    directory.mkdir(exist_ok=True)
    for name in ("package.json", "package-lock.json"):
        shutil.copyfile(ROOT / "tests" / name, directory / name)
    npm = shutil.which("npm", path=str(PYTHON.parent))
    node = shutil.which("node", path=str(PYTHON.parent))
    if not node or not npm:
        raise ValueError("The desktop staging environment is missing Node or npm.")
    env = {
        **env,
        "PATH": str(PYTHON.parent) + os.pathsep + env["PATH"],
        "PLAYWRIGHT_BROWSERS_PATH": str(directory / "browsers"),
    }
    subprocess.run(
        [npm, "ci", "--include=dev", "--no-audit", "--no-fund", "--ignore-scripts"],
        cwd=directory,
        env=env,
        check=True,
    )
    if not env.get("CHROMIUM_PATH"):
        subprocess.run(
            [node, "node_modules/playwright-core/cli.js", "install", "chromium", "--only-shell"],
            cwd=directory,
            env=env,
            check=True,
        )


def prepare(core: Path) -> None:
    """Install the stage and QA tools. A failed setup cannot leave a valid stamp."""
    core = core.resolve()
    if sys.version_info[:2] != (3, 12):
        raise ValueError("Use native CPython 3.12 for Customizer QA setup.")
    if not (core / "config/config.yml").is_file():
        raise ValueError(
            f"No public Core configuration in {core}. Pass --core PATH to a checkout or extracted build inputs."
        )
    signature = source_digest(core)
    WORK.mkdir(parents=True, exist_ok=True)
    STAMP.unlink(missing_ok=True)
    if not PYTHON.is_file():
        EnvBuilder(with_pip=True).create(WORK / "venv")
    env = os.environ.copy()
    env.setdefault("PIP_CACHE_DIR", str(WORK / "pip-cache"))
    env.setdefault("npm_config_cache", str(WORK / "npm-cache"))
    info = {
        "Channel": "qa",
        "App version": tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
            "project"
        ]["version"],
        "Customizer revision": checkout_revision(ROOT),
        "Core revision": core_revision(core),
    }
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        runtime, package, public = stage_packages(core, Path(tmp), WORK / "ui", PYTHON, info, env)
        subprocess.run(
            [
                PYTHON,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                runtime,
                package,
                PYINSTALLER_REQUIREMENT,
                "-r",
                QA_REQUIREMENTS,
            ],
            env=env,
            check=True,
        )
        subprocess.run([PYTHON, "-m", "pip", "check"], env=env, check=True)
        shutil.copytree(public, WORK / "public", dirs_exist_ok=True)
    prepare_frontend_tools(env)
    STAMP.write_text(json.dumps({"core": str(core), "digest": signature}), encoding="utf-8")


def environment() -> tuple[Path, dict[str, str]]:
    """Return the prepared interpreter and desktop environment for offline checks."""
    if not STAMP.is_file() or not PYTHON.is_file():
        raise ValueError("Run setup --core PATH in this Customizer checkout first.")
    saved = json.loads(STAMP.read_text(encoding="utf-8"))
    prepared = Path(saved["core"])
    if not prepared.is_dir() or source_digest(prepared) != saved["digest"]:
        raise ValueError("Installed or compiled inputs have changed. Run setup --core PATH again.")
    env = package_environment(prepared, WORK / "public")
    env.update(PATH=str(PYTHON.parent) + os.pathsep + env["PATH"], PYTHONDONTWRITEBYTECODE="1")
    print(f"Customizer: {checkout_revision(ROOT)} | Core: {core_revision(prepared)}", flush=True)
    return PYTHON, env
