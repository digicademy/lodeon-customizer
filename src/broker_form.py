"""Local forms for canonical Assistant broker policies and their routing prompts."""

import hashlib
import re
from html import escape
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from resolver.configuration_schema import validate_delegated_broker
from resolver.contracts import PACKAGE_MANIFEST_NAME
from resolver.errors import ConfigResolverError
from resolver.prompt_policy import compose_prompt_policy
from resolver.resource_schemas import BROKER_ROUTING_VARIABLES, PROMPT_VARIABLE_PATTERN, valid_broker_routing_prompt
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from .configuration import (ConfigError, assigned_prompt_ids, config_revision, effective_prompt_registry,
                            load_configuration, package_settings, read_manifest, registered_routing_prompt, update_settings)
from .import_source import local_path, mapping, resource_name
from .form_fields import DEFAULT_HELP, field_help, form_field
from .model_form import FormError


TASKS = ("plan", "query", "retry", "propose", "answer", "probe", "suggest")
FIELDS = {"revision", "original", "id", "label", "description", "default", "members",
          "router", "prompt", "objective"} | {f"{task}-{k}" for task in TASKS for k in ("strategy", "workers", "fallbacks")}
ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


def values_for(key, broker, default):
    router = broker.get("router", {})
    values = dict(id=key, original=key, label=broker.get("label", ""), description=broker.get("description", ""),
                  default="on" if key and default == key else "", router=router.get("model", ""),
                  prompt=router.get("prompt", ""), objective=router.get("objective", ""),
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
    router = form["router"].strip() or next(iter(members))
    policy = {"label": form["label"].strip(), "members": members, "tasks": {},
              "router": {"model": router, "objective": form["objective"].strip(),
                         "prompt": form["prompt"].strip() or f"{key}-routing"}}
    if not ID.fullmatch(policy["router"]["prompt"]):
        raise FormError("Choose a routing prompt ID starting with a letter.")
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
    try:
        validate_delegated_broker(policy)
    except ConfigResolverError as error:
        raise FormError(f"Check {error.variables.get('path', 'the broker settings')} ({error.variables.get('reason', 'invalid value')}).") from None

    def edit(settings):
        assistant = settings.setdefault("assistant", {})
        brokers = assistant.setdefault("modelBrokers", {})
        if form["original"] and key not in brokers:
            raise ConfigError("config_changed")
        if not form["original"] and (key in brokers or key in assistant.get("modelProfiles", {})):
            raise FormError("That profile ID is already in use.")
        entry = brokers.setdefault(key, {})
        prompt_id = policy["router"]["prompt"]
        previously_routed = any(task.get("strategy") == "routed" for task in entry.get("tasks", {}).values())
        if any(task["strategy"] == "routed" for task in policy["tasks"].values()):
            if not previously_routed or entry.get("router", {}).get("prompt") != prompt_id:
                prompt_files(config, prompt_id, assign=True)
        if "description" not in policy:
            entry.pop("description", None)
        entry.update(policy)
        if form.get("default") == "on":
            assistant["defaultModel"] = key
        elif assistant.get("defaultModel") == key:
            assistant.pop("defaultModel")
    return key, update_settings(config, form["revision"], check, edit)


def render_broker(form, choices, revision):
    def field(name, label, explanation, **options):
        return form_field(name, label, explanation, value=form.get(name, ""), **options)

    current = {}
    for line in form["members"].splitlines():
        key, _, hint = line.partition("|")
        if key.strip():
            current[key.strip()] = hint.strip()
    rows_by_id = {**{k: choices.get(k, k) for k in current if ID.fullmatch(k)}, **choices}
    member_fields = []
    for key, label in rows_by_id.items():
        name = escape(key, quote=True)
        attrs = f'data-model-name="{escape(label, quote=True)}"' + (" checked" if key in current else "")
        member = form_field("member." + key, label, f"Make {key} available for assignment to this broker’s tasks.",
                            kind="checkbox", attrs=attrs)
        hint = form_field("hint." + key, "Routing hint", f"Tell the router when to choose {label}. For example, use this model for SPARQL queries.",
                          value=current.get(key, ""), attrs='placeholder="What does this model do well?"')
        member_fields.append(f'<div class="member-row">{member}<div class="member-hint">{hint}</div></div>')
    manual = "\n".join(f"{k} | {v}" for k, v in current.items() if k not in rows_by_id)
    options = "".join(f'<option value="{escape(k, quote=True)}">{escape(v)}</option>' for k,v in choices.items())
    rows = []
    for task in TASKS:
        routed = form[f"{task}-strategy"] == "routed"
        zones = []
        for role, label in (("workers", "Candidates" if routed else "Worker"), ("fallbacks", "Fallbacks")):
            zone_id = f"{task}-{role}"
            explanation = ("If the selected model fails, try these models in the order shown." if role == "fallbacks" else
                           "Assign one worker for a fixed task or the models the router may choose from for a routed task.")
            zones.append(f'''<div class="route-zone" data-role="{role}" role="group" aria-labelledby="{zone_id}-title" aria-describedby="help-{zone_id}">
<div class="zone-heading"><div class="field-caption"><strong id="{zone_id}-title">{label}</strong>{field_help(zone_id, task + " " + role, explanation)}</div><button class="ld-button" type="button" data-assign hidden>Assign</button></div>
<div class="route-chips" data-assignments></div>
<label data-manual>{label} IDs<input class="ld-metadata-input" name="{zone_id}" aria-describedby="help-{zone_id}" value="{escape(str(form[zone_id]), quote=True)}" list="member-ids"></label></div>''')
        strategy = form_field(f"{task}-strategy", "Strategy", "Fixed always uses the assigned worker. Routed asks the router to choose among the assigned candidates.",
                              value=form[f"{task}-strategy"], options={"fixed": "Fixed", "routed": "Routed"})
        rows.append(f'''<fieldset class="task-row" data-task="{task}"><legend>{task.capitalize()}</legend>
<div class="strategy">{strategy}</div>
<div class="task-zones">{"".join(zones)}</div></fieldset>''')
    identity = (field("label", "Display name", "Name shown in the Assistant model selector.", attrs="required") +
                field("id", "Broker ID", "Stable configuration ID. Leave blank to derive it from the display name.",
                      attrs="readonly" if form["original"] else 'placeholder="Generated from display name"') +
                field("description", "Description", "Describe when someone should select this broker.", kind="textarea", wide=True, attrs='rows="4"'))
    router = (field("router", "Router model", "Member that chooses among candidates for routed tasks. An empty value uses the first member as router.", attrs='list="member-ids" placeholder="First member"') +
              field("prompt", "Routing prompt ID", "Identifies the local Markdown routing prompt. Save the broker to edit that prompt.", attrs='placeholder="Assigned from broker ID"') +
              field("objective", "Routing objective", "Tell the router what to prioritise when choosing a candidate, for example query accuracy or response time.", kind="textarea", wide=True, attrs='rows="3" required'))
    manual_field = form_field("members", "Other members", "Use one line per model, with its ID and routing hint separated by |. Connect a LODEON tab to select available instance models by name.",
                              kind="textarea", value=manual, attrs='rows="3" placeholder="model-id | Routing hint"')
    default = field("default", "Use as my default model", DEFAULT_HELP, kind="checkbox", attrs="checked" if form.get("default") == "on" else "")
    return f'''<form class="panel profile-editor" method="post" action="/broker">
<input type="hidden" name="revision" value="{revision}"><input type="hidden" name="original" value="{escape(form["original"], quote=True)}">
<datalist id="member-ids">{options}</datalist>
<fieldset><legend>Broker profile</legend><div class="fields">{identity}</div>{default}</fieldset>
<fieldset class="broker-members"><legend>Broker members</legend>{"".join(member_fields)}
<details class="disclosure" {"open" if manual or not rows_by_id else ""}><summary>Enter model IDs manually</summary>{manual_field}</details></fieldset>
<fieldset><legend>Router</legend><div class="fields">{router}</div></fieldset>
<section class="task-routing" aria-labelledby="task-routing-heading"><h2 id="task-routing-heading">Task routing</h2>
<div class="member-palette" data-pool hidden><h3>Selected models</h3>
<p class="hint">Drag a model into a task, or select it and choose Assign. Drag an assignment back here to remove it.</p>
<div class="route-chips" data-palette></div></div>
<p class="sr-only" aria-live="polite" data-routing-status></p>
{"".join(rows)}</section>
<footer><button class="ld-button">Save broker</button><a href="/brokers">Back to brokers</a></footer></form>'''


def _local_path(root, relative, extensions):
    path = (root / relative).resolve()
    if path.suffix not in extensions or path == (root / "config.yml").resolve() or root.resolve() not in path.parents or ".git" in {part.casefold() for part in path.relative_to(root.resolve()).parts}:
        raise FormError("Use a prompt path inside the settings folder.")
    return path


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
    graphs = package_settings(config).get("knowledgeGraph", {}).get("profiles", {})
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
    registry = _local_path(config.parent, name, {".yml", ".yaml"})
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
    target = _local_path(config.parent, registry.parent / (entry["file"] if entry else f"broker/{prompt}.md"), {".md"})
    raw_content = target.read_bytes() if target.is_file() else b""
    content = raw_content.decode("utf-8")
    if not entry and target.exists():
        raise FormError("An unregistered file already uses this prompt path. Choose another prompt ID.")
    registered = entry and registered_routing_prompt(content, entry)
    if assign or (replacement is not None and (replacement != content or not registered)):
        check_routing_prompt_owner(config, name, effective, prompt, target, manifest.removals,
                                   changes_text=not assign or not registered)
    stamp = hashlib.sha256(raw).digest() + hashlib.sha256(raw_content).digest()
    return registry, doc, target, content, config_revision(target, stamp)


def _write(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(contents.encode())
    temp = Path(stream.name)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def save_prompt(config, prompt, content, revision):
    registry, doc, target, previous, stamp = prompt_files(config, prompt, replacement=content)
    if stamp != revision:
        raise ConfigError("config_changed")
    if not valid_broker_routing_prompt(content):
        raise FormError("Enter prompt text using the supported broker variables.")
    variables = sorted(set(PROMPT_VARIABLE_PATTERN.findall(content)))
    prompts = doc.setdefault("prompts", {})
    if previous == content and registered_routing_prompt(content, prompts.get(prompt, {})):
        return
    registration = {"file": target.relative_to(registry.parent).as_posix(), "variables": variables}
    if prompts.get(prompt) == registration:
        _write(target, content)
        return
    prompts.setdefault(prompt, {}).update(registration)
    stream = StringIO()
    YAML().dump(doc, stream)
    existed = target.exists()
    _write(target, content)
    try:
        _write(registry, stream.getvalue())
    except OSError:
        if existed:
            _write(target, previous)
        else:
            target.unlink()
        raise
