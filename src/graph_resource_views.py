"""Render graph-scoped instructions, scenarios and their actual references."""

import json
from html import escape
from urllib.parse import urlencode

from assistant.followups.validation import parse_followup_rules
from resolver.prompt_policy import STEP_FACTS

from .form_fields import select_options
from .model_form import FormError

WORKFLOWS = {"chat": "Initial research", "synthesisContinuation": "Continue research", "finalSynthesis": "Final answer",
             "proposalRetry": "Retry a proposal", "starterSuggestions": "First suggestions",
             "followupSuggestions": "Follow-up suggestions", "toolCallingProbe": "Test tool calling"}
LABELS = {"rules": "Follow-up behavior", "prompts": "Instructions", "queries": "Query templates"}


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
    return (f'<div class="kg-page"><p class="kg-kicker"><a href="{link(kind)}">{LABELS[kind]}</a> &nbsp;/&nbsp; {escape(crumb)}</p>'
            f'<h1>{escape(heading)}</h1><p class="kg-lead">{escape(explanation)}</p>')


def footer(note, actions):
    return f'</div><footer class="kg-footer"><small>{escape(note)}</small>{actions}</footer>'


def listing(state, kind):
    kind = "rules" if kind == "rules" else "prompts"
    prompt = kind == "prompts"
    copy = ("Read what the model is told and choose where an instruction should be used." if prompt else
            "Choose a scenario to see what must be true and what the Assistant will do next.")
    html = header(kind, LABELS[kind], "From this graph and Core", copy)
    html += f'<div class="kg-between"><h2>{"Registered instructions" if prompt else "Scenarios"}</h2><a class="ld-button" href="{link(kind,new=1)}">+ New {"instruction" if prompt else "rule"}</a></div><div class="kg-list">'
    keys = dict.fromkeys(([] if prompt else state.chain) + sorted(state.items[kind]))
    for key in keys:
        if prompt and key in state.scenario_instructions:
            continue
        item = state.items[kind].get(key)
        if not item:
            continue
        rules = parse_followup_rules(item.text, source_path=item.path) if not prompt and item.text and not item.problem else []
        for i, label in enumerate([r.scenario_name for r in rules] or [title(item)]):
            target = link(kind, key, **({"scenario":i} if rules else {}))
            html += f'<a href="{target}"><strong>{escape(label)}</strong><small>{escape(item.origin)}</small></a>'
    return html + '</div></div>'


def scenario_steps(content, rule):
    lines = content.splitlines()
    def steps(records):
        return [dict(line=step.line, text=lines[step.line - 1].strip().partition(" ")[2])
                for step in records]
    return {"conditions": steps(rule.conditions), "actions": steps(rule.actions)}


def resource_view(state, kind, item, *, edit=False, create=False, scenario=0, draft=None, test=False, origin=None):
    prompt = kind == "prompts"
    rule = kind == "rules"
    key = item.key if item else ""
    content = draft if draft is not None else (item.text or "" if item else "")
    rules = parse_followup_rules(item.text, source_path=item.path) if rule and item and item.text and not item.problem else []
    selected = rules[scenario] if 0 <= scenario < len(rules) else None
    heading = (("New instruction" if prompt else "New rule") if create else selected.scenario_name if selected else title(item))
    if test and selected:
        html = header("rules", selected.scenario_name, "Try question wording",
                      "See which conditions the question wording satisfies. Conditions about a running turn need turn evidence.")
        html += (f'<div class="kg-wording" data-trial="{scenario}"><label>Question wording<textarea rows="2"></textarea></label>'
                 '<button class="ld-button">Check wording</button><div aria-live="polite"></div></div>'
                 '<h2>If every condition is satisfied</h2><ol>')
        lines = item.text.splitlines()
        for action in selected.actions:
            html += f'<li>{escape(lines[action.line-1].strip().partition(" ")[2])}</li>'
        html += '</ol>'
        links = "".join(f'<a class="ld-button" href="{link("queries",a.template)}">Read query template</a>'
                        for a in selected.actions if a.template)
        links += f'<a class="kg-primary" href="{link("rules",key,scenario=scenario)}">Open this scenario</a>'
        return html + footer("Text check only. No tool or model is called.",links)
    editing = create or bool(item and state.can_customize(kind,item) and (edit or item.origin == "From this package"))
    copy = ("Write what the model should be told and choose where the instruction applies." if prompt and editing else
            "Read the wording used by the Assistant and see where it applies." if prompt else
            "When every condition below matches, the Assistant takes the actions in the order shown." if rule else
            "This query template is selected by a follow-up action.")
    crumb = ("New prompt" if prompt else "New scenario") if create else ("Edit scenario" if rule else "Edit local prompt" if editing else "Instruction")
    html = header(kind, heading, crumb, copy)
    if prompt and key in state.scenario_instructions:
        owner = state.scenario_instructions[key]
        location = state.scenario_locations.get(owner)
        if not location or (origin, scenario) != location[:2]:
            raise FormError("Open this instruction from its scenario.")
        active = state.rule_prompts.get(owner, {}).get("prompt") == key
        copy = ("Read or edit the instruction used by this scenario." if active else
                "This instruction is detached. You can edit its wording here. Saving leaves it inactive.")
        html = header("rules", location[2], "Scenario instruction", copy)
    revision = state.digest.hexdigest()
    if item and not rule:
        html += f'<p><span class="kg-tag">{escape(item.origin)}</span> &nbsp; <strong>{escape(key)}</strong></p>'
    if create:
        field = f'<input class="kg-title-input" form="resource-form" aria-label="Name" name="label" placeholder="{escape(heading)}" required>'
        html = html.replace(f"<h1>{escape(heading)}</h1>", f"<h1>{field}</h1>")
    if editing:
        html += f'<form id="resource-form" method="post"><input type="hidden" name="revision" value="{revision}">'
        # Keep Markdown and original Gherkin available, including tables and scenarios outside the selection.
        html += f'<label for="resource-text">{"What should the Assistant do?" if prompt else "Rule text"}</label>'
        html += f'<textarea id="resource-text" name="content" rows="4" required>\n{escape(content)}</textarea>'
        if prompt:
            variables = (item.entry.get("variables", ()) if item else
                         sorted({v for registered in state.items["prompts"].values() for v in registered.entry.get("variables", ())}))
            if variables:
                html += '<details class="kg-variables"><summary class="kg-link">Markdown · Insert variable</summary><label>Available variable<select data-variable><option value="">Choose a variable…</option>' + select_options((v,v) for v in variables) + '</select></label></details>'
        if create and prompt:
            data = escape(json.dumps(state.steps), quote=True)
            facts = escape(json.dumps({step: sorted(values) for step, values in STEP_FACTS.items()}), quote=True)
            options = select_options((k, WORKFLOWS.get(k,k)) for k in state.steps)
            html += (f'<h2>When should the Assistant receive it?</h2><div class="kg-choice-pair" data-steps="{data}" data-facts="{facts}">'
                     f'<fieldset><legend>Add to a step</legend><strong data-workflow-name></strong><p data-workflow-use></p><details><summary class="kg-link" data-placement>Choose position →</summary><label>Step<select name="step"><option value="">Register for later use</option>{options}</select></label><label>Position<select name="position"></select></label>'
                     f'<label>Message role<select name="role"><option value="system">System</option><option value="user">User</option></select></label>'
                     f'<label>Condition<select name="when"><option value="">Always</option></select></label></details></fieldset><fieldset><legend>Effect on this graph</legend><p data-effect></p></fieldset></div>'
                     '<p class="kg-note">Other uses: select it from a follow-up rule or register it for later.</p>')
        html += '</form>'
    if rule and (selected or create):
        html += f'<div class="kg-between kg-new-rule"><a class="ld-button" href="{link("rules",new=1)}">+ New rule</a></div>' if not create else ""
        steps = scenario_steps(content, selected) if selected else {"conditions": [], "actions": []}
        info = {**steps, "create":create,"scenario":scenario,
                "name":heading}
        html += (f'<div class="kg-rule-columns" data-scenario="{escape(json.dumps(info), quote=True)}">'
                 '<section><h2>When all of these conditions match</h2><div data-rule-conditions></div></section>'
                 '<section><h2>Then take this action</h2><div data-rule-actions></div></section></div>')
        if selected:
            binding = state.rule_prompts.get(selected.id)
            if binding:
                target = link("prompts", binding["prompt"], fromRule=key, scenario=scenario)
                html += f'<p><a class="kg-link" href="{target}">Read or edit this scenario’s instruction →</a> &nbsp; {escape(binding["role"].title())}</p>'
            for pid, owner in state.scenario_instructions.items():
                if owner == selected.id and pid in state.items["prompts"] and (not binding or pid != binding["prompt"]):
                    target = link("prompts", pid, fromRule=key, scenario=scenario)
                    html += (f'<p><a class="kg-link" href="{target}">Edit detached instruction · '
                             f'{escape(title(state.items["prompts"][pid]))}</a> &nbsp; Inactive</p>')
            html += '<h3>Where does this apply?</h3>'
            if key in state.chain:
                html += f'<p>This scenario is checked when follow-ups are evaluated. Its file is at position {state.chain.index(key)+1} in this graph’s follow-up order.</p>'
            else:
                html += '<p>The file is registered but is outside this graph’s active follow-up order.</p>'
        if create:
            html += '<details data-wording><summary class="kg-link">Try conditions with a question →</summary><label>Question wording<textarea rows="2"></textarea></label><button type="button" class="ld-button">Check wording</button><div aria-live="polite"></div></details>'
    elif not editing:
        html += f'<h2>{"Instruction sent to the model" if prompt else "Query template"}</h2><pre class="kg-instruction">{escape(content)}</pre>'
    if item:
        for group, ref in item.references:
            if selected and group=="prompts":
                continue
            html += f'<p><a class="kg-link" href="{link(group,ref)}">{"Read or edit this instruction" if group=="prompts" else "Open query template"} →</a> &nbsp; {escape(ref)}</p>'
        if prompt:
            for step_id, sequence in state.steps.items():
                for position, step in enumerate(sequence):
                    if step.get("prompt") != key:
                        continue
                    html += (f'<h3>Where this text is used</h3><p>{escape(WORKFLOWS.get(step_id,step_id))} &nbsp;/&nbsp; '
                             f'{escape(step["role"].title())} message &nbsp;/&nbsp; {escape(step.get("when","Always"))}</p>'
                             '<details><summary class="kg-link">Open the ordered step →</summary><ol>')
                    for entry in sequence:
                        target = entry["prompt"]
                        html += f'<li><a href="{link("prompts",target)}">{escape(target)}</a></li>'
                    html += '</ol></details>'
        if item.uses and not rule:
            if any(use.startswith("Follow-up rule") for use in item.uses):
                html += '<h3>Used by</h3>'
            for use in item.uses:
                ref = use.removeprefix("Follow-up rule · ")
                if ref in state.items["rules"]:
                    html += f'<p><a class="kg-link" href="{link("rules",ref)}">{escape(title(state.items["rules"][ref]))} →</a></p>'
                elif not prompt or " · position " not in use:
                    chain, sep, rest = use.partition(" · ")
                    html += f'<p>{escape(WORKFLOWS.get(chain,chain)+sep+rest)}</p>'
        references = "".join(f'<li><a href="{link(group,ref)}">{escape(ref)}</a></li>' for group,ref in item.references
                             if not selected or group != "prompts")
        html += f'<details><summary class="kg-link">Source and registration</summary><ul>{references}</ul><p>{escape(item.origin)} · <code>{escape(item.path)}</code></p><p>{escape(item.registration)} · <code>{escape(item.registry)}</code></p></details>'
    if editing:
        action = ('<button type="button" class="ld-button" data-preview-prompt>Preview model text</button>' if prompt else "")
        label = "Add prompt to draft" if create and prompt else "Save wording to draft" if prompt else "Save rule to draft"
        action += f'<button form="resource-form" class="kg-primary">{label}</button>'
    elif item and state.can_customize(kind,item):
        label = "Customize for this graph" if item.origin == "Inherited from Core" else "Edit for this graph"
        parent_link = {"fromRule": origin} if origin and prompt else {}
        action = f'<a class="kg-primary" href="{link(kind,key,edit=1,scenario=scenario,**parent_link)}">{label}</a>'
    else:
        action = f'<a class="ld-button" href="{link(kind)}">Back to list</a>'
    if selected:
        action = f'<a class="ld-button" href="{link(kind,key,scenario=scenario,test=1)}">Try conditions</a>' + action
    note = ("New local Markdown file and prompt registration" if prompt else "New local follow-up rule") if create else item.path
    if selected and key in state.chain:
        note = f"Graph rule · File {state.chain.index(key)+1} in follow-up order"
    return html + footer(note, action)
