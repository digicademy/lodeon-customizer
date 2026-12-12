"""Initialize desktop data and resolve personal models against the bundled Core package."""

import hashlib
import os
import re
import sys
from io import StringIO
from typing import Any
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

import yaml
from dotenv.parser import parse_stream
from resolver.assembler import resolve_personal_model_configuration
from resolver.configuration_merge import merge_configuration_layer
from resolver.configuration_schema import (
    validate_instance_model_settings,
    validate_personal_model_configuration,
)
from resolver.contract_validation import load_package_manifest
from resolver.contracts import PACKAGE_MANIFEST_NAME, ValueProvenance
from resolver.errors import ConfigResolverError
from resolver.product_validation import ResolvedPackageReader
from resolver.schema_validation import personal_instance_origin
from resolver.resource_schemas import (
    PROMPT_VARIABLE_PATTERN,
    valid_broker_routing_prompt,
    validate_prompt_registry,
)
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError


class ConfigError(ValueError):
    """Expose only a stable diagnostic from the personal configuration."""


def data_directory():
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ["LOCALAPPDATA"])
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "LODEON-Customizer" / "data"


def resource_paths():
    if getattr(sys, "frozen", False):
        assets = Path(__file__).resolve().parent.parent / "resources"
        return assets / "core" / "config.yml", assets / "package"
    package = Path(os.environ["LODEON_CUSTOMIZER_ROOT"])
    return Path(os.environ["LODEON_CORE_ROOT"]) / "config" / "config.yml", package


def create_if_absent(path, content):
    if path.exists():
        return False
    with NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        pending.write(content)
    try:
        # Publish complete bytes exclusively. Close the temporary file first on Windows.
        os.link(pending.name, path)
        return True
    except FileExistsError:
        return False
    finally:
        Path(pending.name).unlink()


PRIVATE_SETTINGS = Path(".data/customizer.yml")
IGNORE_RULES = (
    ".env",
    ".data/",
    ".runtime/",
    "__pycache__/",
    ".pytest_cache/",
    ".ruff_cache/",
    ".DS_Store",
)


def ensure_gitignore(path):
    original = path.read_bytes() if path.exists() else b""
    rules = [rule.encode() for rule in IGNORE_RULES]
    # Put required exclusions after existing negations, retaining all owner rules.
    lines = original.splitlines()
    last_negation = max((i for i, line in enumerate(lines) if line.startswith(b"!")), default=-1)
    missing = [rule for rule in rules if rule not in lines[last_negation + 1 :]]
    if missing:
        with path.open("ab") as stream:
            if original and not original.endswith(b"\n"):
                stream.write(b"\n")
            stream.write(b"\n".join(missing) + b"\n")


def read_manifest(path):
    try:
        return load_package_manifest(path)
    except ConfigResolverError:
        raise ConfigError("invalid_manifest") from None


def read_private_settings(path: Path) -> dict[str, Any]:
    try:
        doc = yaml.safe_load(path.read_bytes())
        if not isinstance(doc, dict) or doc.keys() - {
            "serviceId",
            "instance",
            "instanceModelSettings",
        }:
            raise ConfigError("invalid_private_settings")
        UUID(doc["serviceId"])
        if "instance" in doc:
            instance_origin(doc["instance"])
        for address, overrides in doc.get("instanceModelSettings", {}).items():
            instance_origin(address)
            validate_instance_model_settings(overrides)
        return doc
    except (KeyError, ValueError, TypeError, AttributeError, ConfigResolverError, yaml.YAMLError):
        raise ConfigError("invalid_private_settings") from None


def initialize(data: Path) -> UUID:
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    _, template = resource_paths()
    manifest = data / PACKAGE_MANIFEST_NAME
    config = data / "config.yml"
    private = data / PRIVATE_SETTINGS
    existing_package = manifest.exists()
    if existing_package:
        read_manifest(manifest)
    if config.exists():
        # Check an existing folder before adding any package or private files.
        load_configuration(config, package=data if manifest.exists() else template)
    if private.exists():
        read_private_settings(private)
    slug = re.sub(r"[^a-z0-9_-]+", "-", data.name.lower()).strip("-") or "package"
    ensure_gitignore(data / ".gitignore")
    create_if_absent(
        manifest,
        yaml.safe_dump(
            {"schemaVersion": 1, "id": f"local/{slug}", "version": "0.1.0"}, sort_keys=False
        ).encode(),
    )
    create_if_absent(
        config, b"{}\n" if existing_package else (template / "config.yml").read_bytes()
    )
    private.parent.mkdir(mode=0o700, exist_ok=True)
    create_if_absent(private, f"serviceId: {uuid4()}\n".encode())
    return UUID(read_private_settings(private)["serviceId"])


def package_settings(path, *, raw=None):
    doc = yaml.safe_load(path.read_bytes() if raw is None else raw)
    if doc is None:
        return {}
    if not isinstance(doc, dict):
        raise ConfigError("invalid_config")
    return doc


def omit_inherited_definition(effective, base, error):
    path = error.variables.get("path", "").split(".")[1:]
    reason = error.variables.get("reason")
    if path == ["assistant", "defaultModel"] and reason in {
        "default_for_empty_registry",
        "unknown_or_missing_default",
    }:
        model = effective["assistant"].pop("defaultModel")
        return f"The package default model {model} needs a complete model or broker definition."
    extension_node = len(path) == 2 and path[0] == "nodes" and reason == "unknown_key"
    inherited_member = path[:2] == ["assistant", "modelBrokers"] and reason in {
        "unknown_broker_member",
        "broker_model_not_a_member",
        "mapping_must_not_be_empty",
    }
    if reason == "required_key_missing" or extension_node or inherited_member:
        # Only the local execution projection omits an entry that has no Core base.
        parent, defaults = effective, base
        for key in path:
            if key not in defaults and key in parent:
                del parent[key]
                return f"{'.'.join(path)} needs a definition from another package."
            if not isinstance(defaults.get(key), dict) or not isinstance(parent.get(key), dict):
                break
            parent, defaults = parent[key], defaults[key]
    raise error


def load_configuration(config: Path, *, package=None, dependencies=None) -> dict:
    """Validate the local execution projection, keeping partial definitions on disk."""
    core_config, _ = resource_paths()
    root = package or config.parent
    issues = dependencies if dependencies is not None else []
    try:
        try:
            effective = resolve_personal_model_configuration(
                core_config=core_config, package_root=root, personal_config=config
            )
        except ConfigResolverError as first_error:
            manifest = read_manifest(root / PACKAGE_MANIFEST_NAME)
            base = package_settings(core_config)
            effective = merge_configuration_layer(
                base,
                {},
                package_settings(config),
                source=ValueProvenance(manifest.package_id, manifest.root, "config.yml"),
            ).values
            error = first_error
            while True:
                issues.append(omit_inherited_definition(effective, base, error))
                try:
                    validate_personal_model_configuration(effective)
                    break
                except ConfigResolverError as remaining:
                    error = remaining
        assistant = effective["assistant"]
        profiles = assistant["modelProfiles"]
        for key, profile in list(profiles.items()):
            if "baseURL" not in profile and "baseURLEnv" not in profile:
                del profiles[key]
                issues.append(f"Model {key} needs an endpoint from another package.")
        if issues:
            # A partial local worker must never be reinterpreted as a hosted worker.
            local = package_settings(config).get("assistant", {})
            unavailable = local.get("modelProfiles", {}).keys() - profiles.keys()
            unavailable |= local.get("modelBrokers", {}).keys() - assistant["modelBrokers"].keys()
            for key, broker in list(assistant["modelBrokers"].items()):
                if missing := unavailable.intersection(broker["members"]):
                    del assistant["modelBrokers"][key]
                    issues.append(
                        f"Broker {key} needs complete local members: {', '.join(sorted(missing))}."
                    )
            if (
                (default := assistant.get("defaultModel"))
                and default not in profiles
                and default not in assistant["modelBrokers"]
            ):
                del assistant["defaultModel"]
        return effective
    except (OSError, yaml.YAMLError, ConfigResolverError, RecursionError):
        raise ConfigError("invalid_config") from None


def effective_prompt_registry(root, name, contribution, removals, *, graph=False):
    """Validate the registry after the same file-level merge used in Core assembly."""
    base = {}
    removed = any(name == path or name.startswith(path + "/") for path in removals)
    if name.startswith("runtime/prompts/") and not removed:
        reader = ResolvedPackageReader(resource_paths()[0].parent)
        if reader.path(name, required=False) is not None:
            base = reader.load_yaml(name)
    merged = merge_configuration_layer(
        base, {}, contribution, source=ValueProvenance("local", root, name)
    ).values
    validate_prompt_registry(merged, overlay=graph, path=name)
    return merged


def registered_routing_prompt(content, entry):
    return valid_broker_routing_prompt(content) and set(
        PROMPT_VARIABLE_PATTERN.findall(content)
    ) == set(entry.get("variables", []))


def assigned_prompt_ids(registry):
    ids = {item["prompt"] for entries in registry.get("steps", {}).values() for item in entries}
    ids.update(binding["prompt"] for binding in registry.get("rulePrompts", {}).values() if binding)
    if "systemPrompt" in registry:
        ids.add(registry["systemPrompt"])
    return ids


def load_routing_prompts(data: Path, registry_file: str, brokers: dict) -> dict[str, str]:
    """Snapshot only the Markdown explicitly referenced by personal routed brokers."""
    ids = {
        broker["router"]["prompt"]
        for broker in brokers.values()
        if any(task["strategy"] == "routed" for task in broker["tasks"].values())
    }
    if not ids:
        return {}
    reader = ResolvedPackageReader(data)
    try:
        registry_path = reader.path(registry_file)
        if not registry_path.is_file() or registry_path.suffix.lower() not in {".yaml", ".yml"}:
            return {}
        local = reader.load_yaml(registry_file)
        manifest = read_manifest(data / PACKAGE_MANIFEST_NAME)
        registry = effective_prompt_registry(data, registry_file, local, manifest.removals)
    except (ConfigResolverError, OSError, ValueError, RecursionError):
        return {}

    prompts = {}
    for prompt_id in ids:
        entry = registry.get("prompts", {}).get(prompt_id)
        if not entry:
            continue
        try:
            path = reader.path(Path(registry_file).parent / entry["file"])
            if not path.is_file() or path.suffix.lower() != ".md":
                continue
            content = path.read_text(encoding="utf-8").strip()
        except (ConfigResolverError, OSError, ValueError):
            continue
        if registered_routing_prompt(content, entry):
            prompts[prompt_id] = content
    return prompts


def instance_origin(address: str) -> str:
    try:
        return personal_instance_origin(address)
    except ConfigResolverError:
        raise ConfigError("invalid_instance") from None


def save_instance(path, address, revision, check):
    """Preserve edited YAML and publish a validated replacement on the same filesystem."""
    instance_origin(address)
    return update_settings(
        path, revision, check, lambda settings: settings.update(instance=address)
    )


def config_revision(path, raw):
    return hashlib.sha256(os.fsencode(path.resolve()) + b"\0" + raw).hexdigest()


def update_settings(path, revision, check, edit):
    original = path.read_bytes()
    if config_revision(path, original) != revision:
        raise ConfigError("config_changed")
    yaml = YAML()
    yaml.preserve_quotes = True
    try:
        settings = yaml.load(original.decode("utf-8"))
    except YAMLError:
        raise ConfigError("invalid_config") from None
    if settings is None:
        settings = {}
    if not isinstance(settings, dict):
        raise ConfigError("invalid_config")
    if edit(settings) is False:
        # An untouched form must preserve even the original YAML formatting.
        return check(path)
    output = StringIO()
    yaml.dump(settings, output)
    with NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        pending.write(output.getvalue().encode("utf-8"))
    candidate = Path(pending.name)
    try:
        models = check(candidate)
        if path.read_bytes() != original:
            raise ConfigError("config_changed")
        os.replace(candidate, path)
        return models
    finally:
        candidate.unlink(missing_ok=True)


def read_model_environment(path: Path) -> dict[str, str]:
    values = {}
    try:
        with path.open(encoding="utf-8") as stream:
            for binding in parse_stream(stream):
                if binding.error:
                    raise ConfigError("invalid_model_environment")
                if binding.key is not None and binding.value is not None:
                    values[binding.key] = binding.value
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError):
        raise ConfigError("invalid_model_environment") from None
    return values
