"""Render editorial instruction resources and read-only query templates."""

import json
from html import escape
from urllib.parse import quote, urlencode

from resolver.prompt_policy import STEP_FACTS

from .form_fields import select_options

WORKFLOWS = {
    "chat": "Initial research",
    "synthesisContinuation": "Continue research",
    "finalSynthesis": "Final answer",
    "proposalRetry": "Retry a proposal",
    "starterSuggestions": "First suggestions",
    "followupSuggestions": "Follow-up suggestions",
    "toolCallingProbe": "Test tool calling",
}
LABELS = {"prompts": "Instructions", "queries": "Query templates"}


def link(kind, key=None, **options):
    args = {"kind": kind}
    if key is not None:
        args["id"] = key
    return "?" + escape(urlencode({**args, **options}))


def title(item):
    first = (item.text or "").lstrip().splitlines()[:1]
    if first and first[0].startswith(("# ", "Feature: ")):
        return first[0].split(" ", 1)[1]
    return item.key


def header(kind, heading, crumb, explanation):
    return (
        f'<div class="kg-page"><p class="kg-kicker"><a href="{link(kind)}">{LABELS[kind]}</a> &nbsp;/&nbsp; {escape(crumb)}</p>'
        f'<h1>{escape(heading)}</h1><p class="kg-lead">{escape(explanation)}</p>'
    )


def footer(note, actions):
    return f'</div><footer class="kg-footer"><small>{escape(note)}</small>{actions}</footer>'


def listing(state):
    html = header(
        "prompts",
        LABELS["prompts"],
        "From this graph and Core",
        "Read what the model is told and choose where an instruction should be used.",
    )
    html += f'<div class="kg-between"><h2>Registered instructions</h2><a class="ld-button" href="{link("prompts", new=1)}">+ New instruction</a></div><div class="kg-list">'
    for key, item in sorted(state.items["prompts"].items()):
        if key not in state.scenario_instructions:
            html += f'<a href="{link("prompts", key)}"><strong>{escape(title(item))}</strong><small>{escape(item.origin)}</small></a>'
    return html + "</div></div>"


def resource_view(state, kind, item, *, edit=False, create=False, draft=None):
    prompt = kind == "prompts"
    key = item.key if item else ""
    content = draft if draft is not None else (item.text or "" if item else "")
    heading = "New instruction" if create else title(item)
    editing = create or bool(
        item and state.can_customize(kind, item) and (edit or item.origin == "From this package")
    )
    copy = (
        "Write what the model should be told and choose where the instruction applies."
        if prompt and editing
        else "Read the wording used by the Assistant and see where it applies."
        if prompt
        else "This query template is selected by a follow-up action."
    )
    crumb = (
        "New prompt"
        if create
        else "Edit local prompt"
        if editing
        else "Instruction"
        if prompt
        else "Query template"
    )
    html = header(kind, heading, crumb, copy)
    revision = state.digest.hexdigest()
    if item:
        html += f'<p><span class="kg-tag">{escape(item.origin)}</span> &nbsp; <strong>{escape(key)}</strong></p>'
    if create:
        field = f'<input class="kg-title-input" form="resource-form" aria-label="Name" name="label" placeholder="{escape(heading)}" required>'
        html = html.replace(f"<h1>{escape(heading)}</h1>", f"<h1>{field}</h1>")
    if editing:
        html += f'<form id="resource-form" method="post"><input type="hidden" name="revision" value="{revision}">'
        html += '<label for="resource-text">What should the Assistant do?</label>'
        html += f'<textarea id="resource-text" name="content" rows="4" required>\n{escape(content)}</textarea>'
        if prompt:
            variables = (
                item.entry.get("variables", ())
                if item
                else sorted(
                    {
                        v
                        for registered in state.items["prompts"].values()
                        for v in registered.entry.get("variables", ())
                    }
                )
            )
            if variables:
                html += (
                    '<details class="kg-variables"><summary class="kg-link">Markdown · Insert variable</summary><label>Available variable<select data-variable><option value="">Choose a variable…</option>'
                    + select_options((v, v) for v in variables)
                    + "</select></label></details>"
                )
        if create and prompt:
            data = escape(json.dumps(state.steps), quote=True)
            facts = escape(
                json.dumps({step: sorted(values) for step, values in STEP_FACTS.items()}),
                quote=True,
            )
            options = select_options((k, WORKFLOWS.get(k, k)) for k in state.steps)
            html += (
                f'<h2>When should the Assistant receive it?</h2><div class="kg-choice-pair" data-steps="{data}" data-facts="{facts}">'
                f'<fieldset><legend>Add to a step</legend><strong data-workflow-name></strong><p data-workflow-use></p><details><summary class="kg-link" data-placement>Choose position →</summary><label>Step<select name="step"><option value="">Register for later use</option>{options}</select></label><label>Position<select name="position"></select></label>'
                f'<label>Message role<select name="role"><option value="system">System</option><option value="user">User</option></select></label>'
                f'<label>Condition<select name="when"><option value="">Always</option></select></label></details></fieldset><fieldset><legend>Effect on this graph</legend><p data-effect></p></fieldset></div>'
                '<p class="kg-note">Other uses: select it from a follow-up rule or register it for later.</p>'
            )
        html += "</form>"
    if not editing:
        html += f'<h2>{"Instruction sent to the model" if prompt else "Query template"}</h2><pre class="kg-instruction">{escape(content)}</pre>'
    if item:
        for group, ref in item.references:
            html += f'<p><a class="kg-link" href="{link(group, ref)}">{"Read or edit this instruction" if group == "prompts" else "Open query template"} →</a> &nbsp; {escape(ref)}</p>'
        if prompt:
            for step_id, sequence in state.steps.items():
                for position, step in enumerate(sequence):
                    if step.get("prompt") != key:
                        continue
                    html += (
                        f"<h3>Where this text is used</h3><p>{escape(WORKFLOWS.get(step_id, step_id))} &nbsp;/&nbsp; "
                        f"{escape(step['role'].title())} message &nbsp;/&nbsp; {escape(step.get('when', 'Always'))}</p>"
                        '<details><summary class="kg-link">Open the ordered step →</summary><ol>'
                    )
                    for entry in sequence:
                        target = entry["prompt"]
                        html += f'<li><a href="{link("prompts", target)}">{escape(target)}</a></li>'
                    html += "</ol></details>"
        if item.uses:
            if any(use.startswith("Follow-up rule") for use in item.uses):
                html += "<h3>Used by</h3>"
            for use in item.uses:
                ref = use.removeprefix("Follow-up rule · ")
                if ref in state.items["rules"]:
                    target = f"/graphs/scenarios/{quote(state.key, safe='')}?" + urlencode(
                        {"feature": ref}
                    )
                    html += f'<p><a class="kg-link" href="{escape(target, quote=True)}">{escape(title(state.items["rules"][ref]))} →</a></p>'
                elif not prompt or " · position " not in use:
                    chain, sep, rest = use.partition(" · ")
                    html += f"<p>{escape(WORKFLOWS.get(chain, chain) + sep + rest)}</p>"
        references = "".join(
            f'<li><a href="{link(group, ref)}">{escape(ref)}</a></li>'
            for group, ref in item.references
        )
        html += f'<details><summary class="kg-link">Source and registration</summary><ul>{references}</ul><p>{escape(item.origin)} · <code>{escape(item.path)}</code></p><p>{escape(item.registration)} · <code>{escape(item.registry)}</code></p></details>'
    if editing:
        action = (
            '<button type="button" class="ld-button" data-preview-prompt>Preview model text</button>'
            if prompt
            else ""
        )
        label = "Add prompt to draft" if create else "Save wording to draft"
        action += f'<button form="resource-form" class="kg-primary">{label}</button>'
    elif item and state.can_customize(kind, item):
        label = (
            "Customize for this graph"
            if item.origin == "Inherited from Core"
            else "Edit for this graph"
        )
        action = f'<a class="kg-primary" href="{link(kind, key, edit=1)}">{label}</a>'
    else:
        action = f'<a class="ld-button" href="{link(kind)}">Back to list</a>'
    return html + footer(
        "New local Markdown file and prompt registration" if create else item.path, action
    )
