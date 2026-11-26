"""Local canvas and optional detail editor, backed by the same package files."""

import json
from base64 import b64encode
from hashlib import sha256
from dataclasses import replace
from assistant.followups.contracts import FollowupContext, FollowupError
from assistant.followups.evaluation import match_followup_rule
from assistant.followups.validation import parse_followup_rules
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import yaml
from ruamel.yaml.error import YAMLError

from .execution import execute_model
from .configuration import ConfigError, config_revision
from .graph_resources import GraphResources
from .graph_resource_views import scenario_steps
from .graph_layout import graph_layout
from .graph_form import graph_key, save_graph
from .graph_request import endpoint_url
from .model_form import FormError
from .model_review import evaluate_drafts
from .profile_discovery import explore, ontology_terms
from .profile_workspace import preview_outputs, profile_files, save, snapshot
from .question_portfolio import portfolio, public, save_question, section_text


def model_preview(models, fields, action):
    model = fields["model"]
    if model not in models.profile_ids:
        raise FormError("Choose a model configured in this local package.")
    question, vocabulary = (fields[k].strip() for k in ("question", "vocabulary"))
    if not question:
        raise FormError("Enter the working question.")
    offer, = models.catalog([model])["models"]
    operation = str(uuid4())
    inputs = question + "\n\nVocabulary:\n" + vocabulary

    def call(instruction, text):
        result = execute_model(models, model, operation_id=operation, connection_id="local-authoring",
                               call_id=str(uuid4()), messages=[{"role":"system", "content":instruction},
                                                              {"role":"user", "content":text}], tools=[],
                               generation=offer["generation"], bounds={k: offer["limits"][k] for k in
                               ("maxInputCharacters", "maxOutputTokens", "modelRequestTimeoutSeconds")})
        content = result.get("completion", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise FormError(f"The model returned no draft ({result.get('error', {}).get('code', 'empty response')}).")
        return content.strip()

    if action == "suggest-path":
        answer = call('Suggest a path for this question using one connection or an ordered sequence of connected entries '
                      'from the vocabulary. Return only a JSON object with "steps" (array of exact IDs), "label" '
                      '(short path name) and "guidance" (explain the path to the Assistant). '
                      'Return an empty steps array if no path applies.', inputs)
        try:
            # Guidance is prose. Models may include literal line breaks in this JSON string.
            response = json.loads(answer.strip().removeprefix("```json").removeprefix("```").removesuffix("```"), strict=False)
            known = {entry["id"] for entry in json.loads(vocabulary)}
            steps, label, guidance = (response[k] for k in ("steps", "label", "guidance"))
            if (not isinstance(steps, list) or not steps or not all(isinstance(s,str) and s in known for s in steps)
                    or not isinstance(label,str) or not label.strip() or not isinstance(guidance,str) or not guidance.strip()):
                raise ValueError()
        except (KeyError, TypeError, ValueError):
            raise FormError("The model did not identify a path using entries in this vocabulary. Choose a connection or revise the question.") from None
        return {"steps": steps, "label": label.strip(), "explanation": guidance.strip()}
    guidance = fields["guidance"].strip()
    if not guidance:
        raise FormError("Enter the revised guidance.")
    instruction = "Write a read-only SPARQL query draft for the user's question using the supplied vocabulary."
    drafts = {"baseline":call(instruction,inputs), "guided":call(instruction,inputs + "\n\nGuidance:\n" + guidance)}
    records, reference = fields.get("records", "").strip(), fields.get("reference", "").strip()
    if records and reference:
        drafts["evaluation"] = evaluate_drafts(records, reference, drafts)
    return drafts


def handle(handler):
    from .desktop import layout, send_html, template
    server = handler.server
    new = handler.path == "/graphs/new"
    expert = handler.path.startswith("/graphs/details/")
    key = "" if new else handler.path.rsplit("/", 1)[1]
    fields = {}
    if handler.command == "POST":
        if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
            raise ValueError("denied")
        lengths = handler.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in handler.headers or handler.headers.get_content_type() != "application/json"
                or len(lengths) != 1 or not lengths[0].isdecimal() or not 0 < int(lengths[0]) <= 2_097_152):
            raise ValueError("invalid_request")
        fields = json.loads(handler.rfile.read(int(lengths[0])))
    try:
        with server.settings_lock:
            if server.folder_warning:
                raise FormError("Choose a local package first.")
            root = server.data
            config = root / "config.yml"
            raw = config.read_bytes()
            revision = config_revision(config, raw)
            state = {} if new else snapshot(root, key)
            if handler.command == "GET":
                payload = dict(key=key, revision=revision if new else state["revision"])
                if not new:
                    payload.update({k: state[k] for k in ("profile", "readonly")})
                    payload["hasOntologies"] = bool(state["graph"].get("contextFiles", {}).get("ontologies"))
                    payload["hasSource"] = state["original"][0] is not None
                    if not expert:
                        payload["ontologies"] = state["graph"].get("contextFiles", {}).get("ontologies", [])
                        payload["sourceFile"] = state["paths"][0].relative_to(root).as_posix()
                        payload["registeredFiles"] = {**state["graph"].get("contextFiles", {}), **{
                            k: state["graph"][k] for k in ("competencyQuestionsFile", "promptRegistryFile", "followupRegistryFile")
                            if state["graph"].get(k)}}
                        node = (yaml.safe_load(raw) or {}).get("nodes", {}).get("sparql", {}).get("profiles", {}).get(key, {})
                        if node.get("configFile"):
                            payload["registeredFiles"]["visualQueryBuilder"] = node["configFile"]
                        payload["models"] = {m["target"]["profileId"]: m["label"] for m in
                                             server.models.catalog(server.models.profile_ids)["models"]}
                        try:
                            payload["portfolio"] = public(portfolio(root, key))
                        except (FormError, UnicodeError) as error:
                            payload["questionError"] = str(error)
                name = "profile" if expert else "canvas"
                label = (state["profile"].get("title") or state["graph"].get("label", key)) if state else "Add a knowledge graph"
                content = template(name + ".html").substitute(state=escape(json.dumps(payload), quote=True),
                         label=escape(label), key=escape(key, quote=True))
                if not new:
                    content = graph_layout(key, label, content, "vocabulary" if expert else "overview")
                scripts = ["output-review.js"] + (["profile-designer.js"] if expert else ["question-editor.js", "connection-editor.js", "resource-editor.js", "canvas.js"])
                script = "\n".join(Path(__file__).with_name(name).read_text(encoding="utf-8") for name in scripts)
                return send_html(handler, layout(content + f"<script>{script}</script>", server=server),
                                 script_hash=b64encode(sha256(script.encode()).digest()).decode())
            if fields["revision"] != (revision if new else state["revision"]):
                raise ConfigError("config_changed")
            action = fields["action"]
            if new:
                address = endpoint_url({"endpoint": fields["endpoint"]})
                names = (yaml.safe_load(raw) or {}).get("knowledgeGraph", {}).get("profiles", {})
                if action != "address":
                    raise FormError("Save the graph connection first.")
                label = fields.get("label", "").strip()
                for existing, configured in names.items():
                    if configured.get("sparql", {}).get("endpoint") == address and (not label or configured.get("label") == label):
                        return handler._reply(200, {"existing": existing})
                if not label:
                    parts = urlsplit(address)
                    last = parts.path.rstrip("/").rsplit("/", 1)[-1]
                    brief = last.isascii() and last.isalnum() and 1 < len(last) <= 6 and last.lower() not in {"api", "query", "sparql"}
                    base = last.upper() if brief else parts.hostname
                    label = base
                    number = 1
                    labels = {p.get("label") for p in names.values()}
                    while graph_key(label) in names or label in labels:
                        number += 1
                        label = f"{base} {number}"
                key = graph_key(label)
                if any(path.exists() for path in profile_files(root, key, ())):
                    raise FormError("This graph folder already contains vocabulary files. Choose a different graph name.")
                key = save_graph(config, dict(original="", id=key, label=label, description="", revision=revision,
                                 endpoint=address, method=fields.get("method", "POST"), schema="", ontologies="",
                                 default=not names), {"schemaFile": [], "ontologyFiles": []})
                return handler._reply(200, {"key": key})
            graph = state["graph"]
            if action in {"scenario-steps", "wording-check"}:
                content = fields.get("content")
                if content is None:
                    content = GraphResources(root,key).items["rules"][fields["id"]].text
                try:
                    rule = parse_followup_rules(content)[int(fields["scenario"])]
                except (IndexError, FollowupError) as error:
                    raise FormError("Check the scenario wording before trying its conditions.") from error
                if action == "scenario-steps":
                    return handler._reply(200, scenario_steps(content, rule))
                lines = content.splitlines()
                results = []
                for cond in rule.conditions:
                    outcome = "Turn state needed"
                    if cond.type in ("userMessageMatches", "userMessageDoesNotMatch"):
                        matched = match_followup_rule(replace(rule, conditions=(cond,)), FollowupContext(user_message=fields["wording"])).matched
                        outcome = "Matches" if matched else "Does not match"
                    results.append((lines[cond.line-1].strip().partition(" ")[2], outcome))
                return handler._reply(200, {"conditions":results})
            if action in {"resource-review", "resource-save"}:
                data = fields["resource"]
                resources = GraphResources(root, key)
                book_revision = fields.get("portfolioRevision")
                if book_revision:
                    try:
                        book_revision = book_revision == portfolio(root,key)["revision"]
                    except (FormError, UnicodeError):
                        book_revision = False
                files = resources.save(data["kind"], data["id"], data["revision"], data["content"], server.identity,
                                       create=data["create"], workflow=data.get("workflow"), preview=action == "resource-review")
                if action == "resource-review":
                    return handler._reply(200, {"files":files})
                response = {"revision":snapshot(root, key)["revision"], "resourceRevision":GraphResources(root,key).digest.hexdigest()}
                if book_revision:
                    response["portfolioRevision"] = portfolio(root,key)["revision"]
                return handler._reply(200, response)
            if action == "question-markdown":
                return handler._reply(200, {"markdown": section_text("", None, fields["entry"])})
            if action in {"model-check", "suggest-path"}:
                models = server.models
            if action == "question":
                book = save_question(root, key, fields["portfolioRevision"], fields["original"], fields["entry"], server.identity)
                return handler._reply(200, {"portfolio": book, "revision": snapshot(root, key)["revision"]})
            if action == "review":
                return handler._reply(200, preview_outputs(root, state, fields["profile"]))
            if action == "save":
                synchronize_book = False
                if fields.get("portfolioRevision"):
                    try:
                        synchronize_book = portfolio(root, key)["revision"] == fields["portfolioRevision"]
                    except (FormError, UnicodeError):
                        pass
                updated = save(root, key, state["revision"], fields["profile"],
                               replace_divergent=fields.get("replaceDivergent") is True)
                response = {"key": key, "revision": updated}
                if synchronize_book:
                    try:
                        response["portfolioRevision"] = portfolio(root, key)["revision"]
                    except (FormError, UnicodeError):
                        pass
                return handler._reply(200, response)
        if action in {"model-check", "suggest-path"}:
            result = model_preview(models, fields, action)
        elif action == "ontology":
            result = ontology_terms(root, graph)
        elif expert and action in {"query", "preview"}:
            result = explore(graph, fields)
        else:
            raise FormError("Unknown graph action.")
        return handler._reply(200, result)
    except (BrokenPipeError, ConnectionResetError):
        return
    except ConfigError as error:
        stale = str(error) == "config_changed"
        message = "The package changed. Reopen the graph before saving." if stale else "Check the selected package configuration."
        return handler._reply(409 if stale else 400, {"message": message})
    except (ValueError, KeyError, TypeError, AttributeError, OSError, yaml.YAMLError, YAMLError, SyntaxError) as error:
        message = str(error) if isinstance(error, FormError) else "Could not read the graph data or package files."
        return handler._reply(400, {"message": message})
