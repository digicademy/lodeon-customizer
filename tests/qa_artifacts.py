"""Verify what the desktop wheel and the native application actually deliver."""

import argparse
import json
import os
import sys
from contextlib import contextmanager
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_FILES = {"config.yml", "lodeon.package.yml"}
COMPILED = (
    "desktop.css",
    "desktop-theme.js",
    "graph-explorer-viewer.js",
    "sparnatural/sparnatural.js",
    "sparnatural/sparnatural.css",
    "sparnatural/icons.css",
    "sparnatural/icon-names.json",
    "sparnatural/LICENSE.md",
    "sparnatural/sparnatural.js.LICENSE.txt",
    "sparnatural/fontawesome-solid.LICENSE.txt",
    "sparnatural/fontawesome-regular.LICENSE.txt",
)


def same_resource(expected: Path, delivered: Path, name: str) -> None:
    if not expected.is_file() or not delivered.is_file():
        raise ValueError(f"Missing required resource: {name}")
    if expected.read_bytes() != delivered.read_bytes():
        raise ValueError(f"Content differs from the build input: {name}")


def verify_defaults(public: Path, core_config: Path) -> dict:
    from resolver.assembler import resolve_personal_model_configuration
    from resolver.configuration_schema import validate_configuration
    from resolver.contract_validation import load_package_manifest

    if {path.name for path in public.iterdir()} != PUBLIC_FILES:
        raise ValueError(
            "The distributed package defaults must contain the public manifest and config."
        )
    for name in PUBLIC_FILES:
        same_resource(ROOT / name, public / name, name)
    manifest = load_package_manifest(public / "lodeon.package.yml")
    resolved = resolve_personal_model_configuration(
        core_config=core_config, package_root=public, personal_config=public / "config.yml"
    )
    validate_configuration(resolved)
    return {"id": manifest.package_id, "version": manifest.version}


def package_inputs(source: Path, compiled: Path | None) -> tuple[dict, dict]:
    scripts = {path.relative_to(source).as_posix(): path for path in source.rglob("*.py")}
    suffixes = {".js", ".html", ".json", ".yml", ".md"} if compiled else {".json", ".typed"}
    resources = {
        path.relative_to(source).as_posix(): path
        for path in source.rglob("*")
        if path.suffix in suffixes
    }
    if compiled:
        resources.update({name: compiled / name for name in COMPILED})
    return scripts, resources


def check_wheel(package: str, scripts: dict, resources: dict) -> Path:
    install = distribution(package)
    target = Path(install.locate_file(package))
    records = {record.as_posix() for record in install.files or ()}
    expected = {f"{package}/{name}" for name in scripts.keys() | resources.keys()}
    if package == "lodeon_customizer":
        expected.add(f"{package}/build-info.json")
    if expected - records:
        raise ValueError(f"Missing from installed wheel RECORD: {sorted(expected - records)}")
    for name, origin in scripts.items():
        same_resource(origin, target / name, f"{package}/{name}")
    return target


def check_frozen_modules(package: str, scripts: dict, modules: set) -> None:
    for name in scripts:
        parts = (package, *Path(name).with_suffix("").parts)
        module = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        if module not in modules:
            raise ValueError(f"Python module missing from the native executable: {module}")


def check_bundled_core(core: Path, bundle: Path) -> int:
    preserved = {
        core / "LICENSE": bundle / "resources/core/LICENSE",
        core / "config/config.yml": bundle / "resources/core/config.yml",
    }
    for source, target in (
        (core / "resources/branding", bundle / "resources/branding"),
        (core / "config/runtime/prompts", bundle / "resources/core/runtime/prompts"),
        (core / "config/runtime/followups", bundle / "resources/core/runtime/followups"),
    ):
        for path in source.rglob("*"):
            if path.is_file() and not path.name.startswith("."):
                preserved[path] = target / path.relative_to(source)
    for origin, target in preserved.items():
        same_resource(origin, target, str(target.relative_to(bundle)))
    return len(preserved)


def verify_contents(
    core: Path, public: Path, compiled: Path, executable: Path | None, system: str | None
) -> dict:
    bundle = None
    modules = set()
    core_config = core / "config/config.yml"
    summary = {}
    if executable is not None:
        # PyInstaller keeps Python bytecode in its embedded archive on all three platforms.
        from PyInstaller.archive.readers import CArchiveReader

        modules = set(CArchiveReader(str(executable)).open_embedded_archive("PYZ.pyz").toc)
        bundle = (
            executable.parents[1] / "Resources"
            if system == "macos"
            else executable.parent / "_internal"
        )
        public = bundle / "resources/package"
        core_config = bundle / "resources/core/config.yml"
        summary["coreResourceFiles"] = check_bundled_core(core, bundle)
    summary["package"] = verify_defaults(public, core_config)
    for package, source, assets in (
        ("lodeon_customizer", ROOT / "src", compiled),
        ("lodeon_model_runtime", core / "api/lodeon_model_runtime", None),
    ):
        scripts, resources = package_inputs(source, assets)
        if bundle:
            target = bundle / package
            check_frozen_modules(package, scripts, modules)
        else:
            target = check_wheel(package, scripts, resources)
        for name, origin in resources.items():
            same_resource(origin, target / name, f"{package}/{name}")
        summary[package] = {"modules": len(scripts), "resourceFiles": len(resources)}
        if package == "lodeon_customizer":
            info = json.loads((target / "build-info.json").read_bytes())
            required = ("App version", "Channel", "Core revision", "Customizer revision")
            if not all(info.get(key) for key in required):
                raise ValueError("Missing desktop build identity.")
            keys = (*required, "Platform", "Built at (UTC)", "Build")
            summary["build"] = {key: info[key] for key in keys if key in info}
    return summary


@contextmanager
def artifact_report(report: Path, kind: str):
    evidence = {"artifact": kind, "status": "failed"}
    try:
        yield evidence
        evidence["status"] = "passed"
    except Exception as error:
        # Exceptions from the OS and libraries can contain paths or provider data.
        evidence["errorType"] = type(error).__name__
        raise
    finally:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"PASS {kind} contents and package defaults. Report: {report}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiled", type=Path, default=ROOT / "build/qa/ui/compiled")
    parser.add_argument("--report", type=Path, default=ROOT / "build/qa/reports/artifacts.json")
    args = parser.parse_args()
    try:
        with artifact_report(args.report, "installed wheel") as evidence:
            evidence.update(
                verify_contents(
                    Path(os.environ["LODEON_CORE_ROOT"]),
                    Path(os.environ["LODEON_CUSTOMIZER_ROOT"]),
                    args.compiled,
                    None,
                    None,
                )
            )
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(f"FAIL installed wheel: {error}")
