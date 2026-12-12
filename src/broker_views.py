"""Broker cards and the three-step task assignment editor."""

from html import escape
from urllib.parse import quote

from .broker_form import BROKER_ROUTING_VARIABLES, ID, TASKS, prompt_files, values_for
from .configuration import config_revision, package_settings
from .form_fields import DEFAULT_HELP, workspace_field
from .errors import FormError
from .overview_ui import definition_actions, overview_group, overview_tile, removal_dialog
from .workspace_ui import CLOSE_ICON, help_button, lead, workspace_footer


TASK_NOTES = {
    "plan": "Plan the next research step.",
    "query": "Write or revise SPARQL.",
    "retry": "Respond to a retry instruction.",
    "propose": "Prepare a story proposal.",
    "answer": "Write the final answer.",
    "probe": "Check tool-calling support.",
    "suggest": "Generate suggested questions.",
}


def available_models(server, assistant):
    choices = {
        key: (model.get("label") or key, "Personal model")
        for key, model in assistant.get("modelProfiles", {}).items()
    }
    for key, model in server.grants.visible_models().items():
        choices.setdefault(key, (model["label"], "Instance model"))
    return choices


def brokers_view(server, contents, *, message=""):
    assistant = contents.get("assistant", {})
    models = available_models(server, assistant)
    cards = []
    for key, broker in assistant.get("modelBrokers", {}).items():
        members = [models.get(name, (name,))[0] for name in broker.get("members", {})]
        policies = broker.get("tasks", {})
        tasks = [
            task.capitalize()
            for task in TASKS
            if any(policies.get(task, {}).get(k) for k in ("model", "candidates", "fallbacks"))
        ]
        facts = (
            '<dl class="broker-facts"><div><dt>Member models</dt>'
            f"<dd>{escape(', '.join(members) or 'None selected')}</dd></div>"
            f"<div><dt>Assigned tasks</dt><dd>{', '.join(tasks) or 'None assigned'}</dd></div></dl>"
        )
        cards.append(
            overview_tile(
                "brokers",
                "/brokers/edit/" + quote(key, safe=""),
                broker.get("label") or key,
                facts,
                broker.get("description", ""),
                "Edit broker",
            )
        )
    actions = (
        '<a class="ld-button" href="/import/brokers">Import broker…</a>'
        '<a class="kg-primary" href="/brokers/new">Add broker</a>'
    )
    group = overview_group(
        "Model brokers", cards, "This package has no brokers yet.", actions=actions
    )
    return (
        lead("Brokers", "Choose which models can handle each Assistant task.")
        + f'<div class="broker-overview">{group}</div>',
        workspace_footer(
            message or "The broker uses your selected models and routing instructions."
        ),
    )


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'


def step(number, title, help_text):
    return (
        f'<div class="broker-step-title ui-section-heading"><h3 class="stephead"><span>{number}</span>{title}</h3>'
        + help_button(title, help_text)
        + "</div>"
    )


def members_section(fields, choices):
    current = {}
    for line in fields["members"].splitlines():
        key, _, hint = line.partition("|")
        key = key.strip()
        if ID.fullmatch(key):
            current[key] = hint.strip()
            choices.setdefault(key, (key, "Saved member · unavailable"))
    cards = []
    for key, (label, source) in choices.items():
        checked = key in current
        checked_attr = " checked" if checked else ""
        hint = workspace_field(
            f"hint.{key}",
            "When to choose " + label,
            current.get(key, ""),
            "A routing hint describes one candidate. The router receives it when this model is a candidate for a routed task.",
        )
        cards.append(
            f'<div class="member-card" data-selected="{str(checked).lower()}">'
            f'<label class="member-choice"><input type="checkbox" name="member.{escape(key, quote=True)}"'
            f' data-model-name="{escape(label, quote=True)}"{checked_attr}><span>{escape(label)}</span></label>'
            f'<small>{source}</small><div class="member-hint"{"" if checked else " hidden"}>{hint}</div></div>'
        )
    return (
        '<section class="broker-step">'
        + step(
            1,
            "Choose member models",
            "Select the models this broker can use. You will assign their roles below.",
        )
        + '<p class="broker-guidance">For each member, tell the router when to choose it. For example, “Use for writing SPARQL.”</p>'
        + '<div class="broker-member-grid">'
        + (
            "".join(cards)
            or '<p class="small">Add a personal model or connect your workbench to choose a member.</p>'
        )
        + "</div></section>"
    )


def slot(name, value, title, empty):
    return (
        f'<div class="broker-slot ui-drop" data-zone="{name}" data-role="{name.split("-")[-1]}">'
        + hidden(name, value)
        + f'<button type="button" class="slot-target" aria-label="Assign to {name.replace("-", " ")}">'
        f"<strong>{title}</strong><span>{empty}</span></button><div data-assignments></div>"
        '<small class="broker-slot-message" role="status"></small></div>'
    )


def task_card(task, values):
    name = task.capitalize()
    strategy = values[f"{task}-strategy"]
    strategies = "".join(
        f'<button class="ui-segment" type="button" data-strategy="{value}" '
        f'aria-pressed="{str(strategy == value).lower()}">{value.capitalize()}</button>'
        for value in ("fixed", "routed")
    )
    workers = slot(
        f"{task}-workers",
        values[f"{task}-workers"],
        "Worker" if strategy == "fixed" else "Candidates",
        "Drop one model" if strategy == "fixed" else "Drop candidate models",
    )
    fallbacks = slot(
        f"{task}-fallbacks", values[f"{task}-fallbacks"], "Fallbacks", "Optional · tried in order"
    )
    return (
        f'<section class="broker-task" data-task="{task}" aria-label="{name} task"><header class="task-heading">'
        f"<div><h4>{name}</h4><p>{TASK_NOTES[task]}</p></div>"
        f'<div class="broker-strategies" role="group" aria-label="{name} strategy">{strategies}'
        + hidden(f"{task}-strategy", strategy)
        + "</div></header>"
        f'<div class="task-slots">{workers}{fallbacks}</div></section>'
    )


def assignment_sections(fields, shared_with, show_prompt_id):
    pool = (
        '<div class="broker-pool ui-drop" data-pool><div class="pool-caption"><strong>Selected models</strong>'
        + help_button(
            "Selected models",
            "Drag from here to assign a model as router, worker, candidate or fallback. "
            "Drag an assigned model back here to remove it. You can also select a model and then a slot. "
            "Use the left and right arrow keys on a placed model to change its order.",
        )
        + '</div><div class="pool-chips" data-palette></div><small class="pool-tip">'
        "Drag a model to a slot, or select it and click a slot.</small></div>"
    )
    variables = ", ".join("{{" + key + "}}" for key in sorted(BROKER_ROUTING_VARIABLES))
    instructions = workspace_field(
        "content",
        "Router instructions (routing prompt)",
        fields["content"],
        "These shared instructions tell the router how to weigh the task and the candidate models’ hints. "
        "They apply to every routed task. Available variables: " + variables + ".",
        multiline=True,
    )
    shared_note = (
        f'<p class="small">These instructions are also used by {escape(", ".join(shared_with))}.</p>'
        if shared_with
        else ""
    )
    prompt_id = (
        workspace_field(
            "prompt",
            "Routing prompt ID",
            fields["prompt"],
            "Keep the ID to edit this prompt. Enter a new ID to save a separate copy for this broker.",
        )
        if show_prompt_id
        else hidden("prompt", fields["prompt"])
    )
    objective = workspace_field(
        "objective",
        "Routing objective (optional)",
        fields["objective"],
        "Describe what should matter most when choosing a candidate. "
        "Your instructions can refer to this value with {{objective}}.",
    )
    router = (
        '<section class="broker-step">'
        + step(
            2,
            "Set up the router",
            "The router chooses one of the candidates assigned to a "
            "routed task. Fixed tasks go directly to their assigned worker.",
        )
        + '<p class="broker-guidance">Leave the router empty when every task has a fixed worker. '
        "For routed tasks, choose the model that selects a candidate and give it routing instructions.</p>"
        + slot("router", fields["router"], "Router model", "Drop a selected model here")
        + '<div class="broker-instruction">'
        + objective
        + instructions
        + '<p class="small">One prompt for the whole broker. For example, “For query writing, prefer a candidate '
        "whose hint mentions SPARQL.”</p>" + shared_note + prompt_id + "</div></section>"
    )
    tasks = (
        '<section class="broker-step">'
        + step(
            3,
            "Assign models to tasks",
            "Each task has its own strategy and optional ordered "
            "fallbacks. Drag a placed model onto another chip to put it before that model. The × removes one assignment.",
        )
        + '<p class="broker-guidance">Assign models to all seven tasks. <strong>Fixed</strong> uses one worker. <strong>Routed</strong> lets the router choose '
        "from the candidates you place in that task. Fallbacks are tried in the order shown.</p>"
    )
    for title, group in (
        ("During an Assistant turn", TASKS[:5]),
        ("Model checks and question suggestions", TASKS[5:]),
    ):
        tasks += (
            f'<div class="broker-task-group"><h3>{title}</h3><div class="broker-task-grid">'
            + "".join(task_card(task, fields) for task in group)
            + "</div></div>"
        )
    return (
        '<div class="broker-assignment-work">' + pool + router + tasks + "</section></div>"
        '<p class="sr-only" aria-live="polite" data-routing-status></p>'
        f'<template id="broker-remove-icon">{CLOSE_ICON}</template>'
    )


def broker_editor(server, key="", *, submitted=None, message=""):
    config = server.data / "config.yml"
    revision = config_revision(config, config.read_bytes())
    assistant = package_settings(config).get("assistant", {})
    brokers = assistant.get("modelBrokers", {})
    if key and key not in brokers:
        raise FormError("This broker no longer exists in the selected package.")
    fields = submitted or values_for(key, brokers.get(key, {}), assistant.get("defaultModel"))
    read_error = ""
    if submitted is None:
        if not key and not brokers and not assistant.get("modelProfiles"):
            fields["default"] = "on"
        if fields["prompt"]:
            try:
                *_, fields["content"], fields["promptRevision"] = prompt_files(
                    config, fields["prompt"]
                )
            except (FormError, OSError, UnicodeError) as error:
                read_error = (
                    str(error)
                    if isinstance(error, FormError)
                    else "The local routing prompt could not be read."
                )

    shared = [
        b.get("label") or name
        for name, b in brokers.items()
        if name != key
        and fields["prompt"]
        and b.get("router", {}).get("prompt") == fields["prompt"]
    ]
    title = fields["label"] or "Add a broker"
    identity = (
        '<div class="broker-identity"><div class="editor-grid">'
        + workspace_field(
            "label",
            "Broker name",
            fields["label"],
            "Display name in the model selector.",
            required=True,
        )
        + workspace_field(
            "id",
            "Broker ID",
            fields["id"],
            "Stable identifier for this package. Leave blank to use the broker name.",
            readonly=bool(key),
        )
        + "</div>"
        + workspace_field(
            "description",
            "Description",
            fields["description"],
            "Explain which jobs this broker handles.",
            multiline=True,
        )
        + '<div class="broker-default"><label class="member-choice"><input type="checkbox" name="default"'
        + (" checked" if fields.get("default") == "on" else "")
        + ">Use as my default model</label>"
        + help_button("Use as my default model", DEFAULT_HELP)
        + "</div></div>"
    )
    content = (
        lead(title, "Set up the models that handle each Assistant task.")
        + '<form method="post" action="/broker" id="broker-editor" data-workspace-save="Save broker">'
        + hidden("revision", revision)
        + hidden("original", key)
        + hidden("members", "")
        + hidden("promptRevision", fields["promptRevision"])
        + (
            f'<p class="feedback error" role="alert">{escape(read_error)} Choose a separate routing prompt ID to continue.</p>'
            if read_error
            else ""
        )
        + identity
        + members_section(fields, available_models(server, assistant))
        + assignment_sections(fields, shared, bool(shared or submitted or read_error))
        + "</form>"
    )
    if key:
        content += removal_dialog("brokers", key, assistant, revision)
    actions = definition_actions("broker", "broker-editor", saved=bool(key))
    return title, content, workspace_footer(message or "config.yml · broker task policies", actions)
