"""Local forms for canonical Assistant broker policies and their routing prompts."""

import hashlib
import re
from io import StringIO
from pathlib import Path

from resolver.configuration_schema import validate_delegated_broker
from resolver.contracts import PACKAGE_MANIFEST_NAME
from resolver.errors import ConfigResolverError
from resolver.prompt_policy import compose_prompt_policy
from resolver.resource_schemas import BROKER_ROUTING_VARIABLES, PROMPT_VARIABLE_PATTERN, valid_broker_routing_prompt
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from .configuration import (ConfigError, assigned_prompt_ids, config_revision, effective_prompt_registry,
                            load_configuration, package_settings, read_manifest, registered_routing_prompt)
from .import_source import local_path, mapping, resource_name
from .package_write import publish_files
from .model_form import FormError


TASKS = ("plan", "query", "retry", "propose", "answer", "probe", "suggest")
FIELDS = {"revision", "original", "id", "label", "description", "default", "members",
          "router", "prompt", "objective", "content", "promptRevision"} | {f"{task}-{k}" for task in TASKS for k in ("strategy", "workers", "fallbacks")}
ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


def values_for(key, broker, default):
    router = broker.get("router", {})
    values = dict(id=key, original=key, label=broker.get("label", ""), description=broker.get("description", ""),
                  default="on" if key and default == key else "", router=router.get("model", ""),
                  content="", promptRevision="", prompt=router.get("prompt", ""), objective=router.get("objective", ""),
                  members="\n".join(f"{k} | {v.get('routingHint', '')}" for k, v in broker.get("members", {}).items()))
    for task in TASKS:
        policy = broker.get("tasks", {}).get(task, {})
        values[f"{task}-strategy"] = policy.get("strategy", "fixed")
        values[f"{task}-workers"] = policy.get("model") or ", ".join(policy.get("candidates", []))
        values[f"{task}-fallbacks"] = ", ".join(policy.get("fallbacks", []))
    return values


def save_broker(config, form, check):
    key = form["id"].strip() or re.sub(r"[^a-z0-9]+", "-", form["label"].lower()).strip("-")
    if not ID.fullmatch(key) or (form["original"] and key != form["original"]):
        raise FormError("Choose a stable profile ID starting with a letter.")
    members = {}
    for line in form["members"].splitlines():
        if not line.strip():
            continue
        name, _, hint = line.partition("|")
        name = name.strip()
        if not ID.fullmatch(name) or name in members:
            raise FormError("Use one distinct model ID per member line.")
        members[name] = {"routingHint": hint.strip() or name}
    if not members or not form["label"].strip():
        raise FormError("Enter a broker name and at least one member.")
    policy = {"label": form["label"].strip(), "members": members, "tasks": {}}
    if form["description"].strip():
        policy["description"] = form["description"].strip()
    for task in TASKS:
        strategy = form[f"{task}-strategy"]
        workers = [x.strip() for x in form[f"{task}-workers"].split(",") if x.strip()]
        target = {"strategy": strategy, "fallbacks": [x.strip() for x in form[f"{task}-fallbacks"].split(",") if x.strip()]}
        if not workers:
            raise FormError(f"Assign {'a worker' if strategy == 'fixed' else 'at least one candidate'} to {task} before saving.")
        if strategy == "fixed":
            if len(workers) > 1:
                raise FormError(f"Choose one fixed worker for {task}.")
            target["model"] = workers[0]
        else:
            target["candidates"] = workers
        policy["tasks"][task] = target
    routed = any(task["strategy"] == "routed" for task in policy["tasks"].values())
    router = form["router"].strip()
    if routed and not router:
        raise FormError("Assign a router model to choose candidates for routed tasks.")
    if router:
        settings = {"model": router}
        if objective := form["objective"].strip():
            settings["objective"] = objective
        if routed or form["content"].strip():
            settings["prompt"] = form["prompt"].strip() or f"{key}-routing"
            if not ID.fullmatch(settings["prompt"]):
                raise FormError("Choose a routing prompt ID starting with a letter.")
        policy["router"] = settings
    try:
        validate_delegated_broker(policy)
    except ConfigResolverError as error:
        raise FormError(f"Check {error.variables.get('path', 'the broker settings')} ({error.variables.get('reason', 'invalid value')}).") from None

    files = {}

    def edit(settings):
        assistant = settings.setdefault("assistant", {})
        brokers = assistant.setdefault("modelBrokers", {})
        if form["original"] and key not in brokers:
            raise ConfigError("config_changed")
        if not form["original"] and (key in brokers or key in assistant.get("modelProfiles", {})):
            raise FormError("That profile ID is already in use.")
        entry = brokers.setdefault(key, {})
        files.update(policy_prompt_changes(config, entry, policy, form))
        for field in ("description", "router"):
            if field not in policy:
                entry.pop(field, None)
        entry.update(policy)
        if form.get("default") == "on":
            assistant["defaultModel"] = key
        elif assistant.get("defaultModel") == key:
            assistant.pop("defaultModel")
    return key, publish_files(config, form["revision"], files, edit, check)


def policy_prompt_changes(config, existing, policy, form):
    previous = existing.get("router", {}).get("prompt")
    requested = policy.get("router", {}).get("prompt")
    content = form["content"].replace("\r\n", "\n")
    revision = form["promptRevision"]
    if previous and previous != requested and revision:
        if prompt_files(config, previous)[-1] != revision:
            raise ConfigError("config_changed")
    if not requested:
        return {}
    was_routed = any(task.get("strategy") == "routed" for task in existing.get("tasks", {}).values())
    return prompt_changes(config, requested, content, revision if previous == requested else "",
                          assign=previous != requested or not was_routed)


def check_routing_prompt_owner(config, name, registry, prompt, target, removals, *, changes_text):
    def check(policy, graph_definitions, graph_path):
        rule_ids = {entry["prompt"] for entry in policy["rulePrompts"].values()}
        for key in assigned_prompt_ids(policy):
            entry = policy["prompts"].get(key, {})
            directory = graph_path.parent if key in graph_definitions else Path(name).parent
            same_assignment = key == prompt and key not in graph_definitions
            same_file = entry.get("file") and (config.parent / directory / entry["file"]).resolve() == target.resolve()
            if (key == prompt and key in rule_ids) or (changes_text and (same_assignment or same_file)):
                raise FormError(f"The Assistant already uses {key}. Choose a separate routing prompt ID and Markdown file.")

    check(compose_prompt_policy(registry), {}, Path(name))
    package = package_settings(config)
    if changes_text:
        for broker_id, broker in package.get("assistant", {}).get("modelBrokers", {}).items():
            other = broker.get("router", {}).get("prompt")
            file = registry.get("prompts", {}).get(other, {}).get("file")
            if other != prompt and file and (config.parent / Path(name).parent / file).resolve() == target.resolve():
                raise FormError(f"The routing prompt for {broker_id} also uses this file under a different ID. Choose a separate routing prompt ID.")
    graphs = package.get("knowledgeGraph", {}).get("profiles", {})
    paths = {graph["promptRegistryFile"] for graph in graphs.values() if graph.get("promptRegistryFile")}
    for path in paths - {name}:
        graph_file = local_path(config.parent, resource_name(path, (".yml", ".yaml")))
        if graph_file.is_file():
            try:
                local = mapping(graph_file.read_bytes(), path)
                overlay = effective_prompt_registry(config.parent, path, local, removals, graph=True)
            except ConfigResolverError as error:
                raise FormError(f"Check the graph prompt registry {path} ({error.variables.get('reason', 'invalid registry')}).") from None
            definition = overlay.get("prompts", {}).get(prompt, {})
            if set(definition.get("variables", [])) - BROKER_ROUTING_VARIABLES:
                raise FormError(f"The graph registry {path} uses {prompt} with variables unavailable to a router.")
            check(compose_prompt_policy(registry, overlay), overlay.get("prompts", {}), Path(path))


def prompt_files(config, prompt, *, assign=False, replacement=None):
    if not ID.fullmatch(prompt):
        raise FormError("Choose a valid routing prompt ID.")
    name = load_configuration(config)["assistant"]["promptRegistryFile"]
    registry = local_path(config.parent, resource_name(name, (".yml", ".yaml")))
    raw = registry.read_bytes() if registry.exists() else b""
    try:
        doc = YAML().load(raw.decode()) if raw else {"schemaVersion": 1}
        if not isinstance(doc, dict):
            raise FormError("Check the local prompt registry.")
        manifest = read_manifest(config.parent / PACKAGE_MANIFEST_NAME)
        effective = effective_prompt_registry(config.parent, name, doc, manifest.removals)
    except (ConfigResolverError, TypeError, ValueError, YAMLError):
        raise FormError("Check the local prompt registry.") from None
    entry = effective.get("prompts", {}).get(prompt)
    if entry and set(entry.get("variables", [])) - BROKER_ROUTING_VARIABLES:
        raise FormError("This prompt ID is already used by a different kind of prompt.")
    relative = Path(name).parent / (entry["file"] if entry else f"broker/{prompt}.md")
    target = local_path(config.parent, resource_name(relative.as_posix(), (".md",)))
    raw_content = target.read_bytes() if target.is_file() else b""
    content = raw_content.decode("utf-8")
    if not entry and target.exists():
        raise FormError("An unregistered file already uses this prompt path. Choose another prompt ID.")
    registered = entry and registered_routing_prompt(content, entry)
    changes = replacement is not None and (replacement != content.replace("\r\n", "\n") or not registered)
    if assign or changes:
        check_routing_prompt_owner(config, name, effective, prompt, target, manifest.removals,
                                   changes_text=changes or not registered)
    stamp = hashlib.sha256(raw).digest() + hashlib.sha256(raw_content).digest()
    return registry, doc, target, content, config_revision(target, stamp)


def prompt_changes(config, prompt, content, revision, *, assign):
    """Stage a registered routing prompt and its Markdown in the broker save transaction."""
    registry, doc, target, previous, stamp = prompt_files(config, prompt, assign=assign, replacement=content)
    if revision and revision != stamp:
        raise ConfigError("config_changed")
    if not revision and (target.exists() or prompt in doc.get("prompts", {})):
        raise FormError("That routing prompt already exists. Choose another routing prompt ID to save a separate copy.")
    if not valid_broker_routing_prompt(content):
        raise FormError("Enter router instructions using the supported broker variables.")
    if content == previous.replace("\r\n", "\n"):
        content = previous
    raw = registry.read_bytes() if registry.exists() else None
    old = target.read_bytes() if target.exists() else None
    if config_revision(target, hashlib.sha256(raw or b"").digest() + hashlib.sha256(old or b"").digest()) != stamp:
        raise ConfigError("config_changed")
    files = {target.relative_to(config.parent).as_posix(): (old, content.encode("utf-8"))}
    new = raw
    definitions = doc.setdefault("prompts", {})
    entry = definitions.get(prompt, {})
    if not registered_routing_prompt(content, entry) or not entry:
        registration = {"file": target.relative_to(registry.parent).as_posix(),
                        "variables": sorted(set(PROMPT_VARIABLE_PATTERN.findall(content)))}
        definitions.setdefault(prompt, {}).update(registration)
        stream = StringIO()
        YAML().dump(doc, stream)
        new = stream.getvalue().encode("utf-8")
    files[registry.relative_to(config.parent).as_posix()] = (raw, new)
    return files
