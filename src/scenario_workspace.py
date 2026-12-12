"""Edit graph-scoped Gherkin features and their model instructions as one package change."""

from copy import deepcopy
import json
from textwrap import dedent

from gherkin.parser import Parser
from resolver.followup_actions import scenario_id, scenario_nodes
from resolver.resource_schemas import PROMPT_VARIABLE_PATTERN

from .broker_policy import ID
from .configuration import ConfigError
from .graph_resources import CORE, GraphResources, scenarios_in
from .import_source import local_path
from .errors import FormError
from .package_write import save_files
from .scenario_package import ScenarioPackage


def feature_details(text, path):
    """Use Core's Gherkin grammar and the source locations of the original document."""
    scenarios_in(text, path)
    feature = Parser().parse(text)["feature"]
    lines = text.splitlines()
    scenes = []
    for group, raw in scenario_nodes(feature):
        start = raw["location"]["line"] - 1
        last = raw["steps"][-1]
        end = last["location"]["line"]
        if table := last.get("dataTable"):
            end = table["rows"][-1]["location"]["line"]
        scenes.append(
            {
                "id": scenario_id(feature["name"], group, raw["name"]),
                "title": raw["name"],
                "group": group or "",
                "start": start,
                "end": end,
                "source": "\n".join(lines[start:end]),
            }
        )
    return {
        "title": feature["name"],
        "description": dedent(feature.get("description", "")).strip(),
        "scenarios": scenes,
    }


def origin(item):
    return "Core" if item.origin == CORE else "Package"


class ScenarioWorkspace:
    def __init__(self, root, key):
        self.r = r = GraphResources(root, key)
        self.package = ScenarioPackage(r)
        self.lineage_name = f"{key}.scenario-origins.json"
        path = local_path(root / ".data", self.lineage_name)
        self.lineage_bytes = path.read_bytes() if path.exists() else None
        try:
            metadata = json.loads(self.lineage_bytes) if self.lineage_bytes else {}
            self.lineage = metadata.get("origins", {})
            self.suppressed = set(metadata.get("suppressed", []))
            if (
                not all(isinstance(sid, str) for sid in self.suppressed)
                or not isinstance(self.lineage, dict)
                or not all(
                    isinstance(rows, dict)
                    and all(isinstance(value, str) for value in rows.values())
                    for rows in self.lineage.values()
                )
            ):
                raise ValueError()
        except (AttributeError, TypeError, ValueError, UnicodeError):
            raise FormError(f"Check the scenario sources in .data/{self.lineage_name}.") from None
        r.digest.update(self.lineage_bytes or b"")
        self.revision = r.digest.hexdigest()
        self.base_bindings = (
            {}
            if "systemPrompt" in r.graph_prompts
            else (r.instance_prompts or {}).get("rulePrompts", {})
        )
        self.detached = deepcopy(r.detached)
        self.features = {}
        self.base = {}
        self.scenes = {}
        for fid, item in r.items["rules"].items():
            meta = {"title": fid, "description": "", "scenarios": []}
            if item.text is not None and not item.problem:
                meta = feature_details(item.text, item.path)
            runtime = r.instance_rules.get(fid)
            lower = {}
            if runtime and runtime.text and not runtime.problem:
                try:
                    inherited = (
                        meta if item is runtime else feature_details(runtime.text, runtime.path)
                    )
                    lower = {s["id"]: dict(s) for s in inherited["scenarios"]}
                except FormError:
                    pass  # The graph can replace a defective inherited definition.
            self.base[fid] = lower
            local = bool(
                item.registry == r.graph.get("followupRegistryFile") and item is not runtime
            )
            for scene in meta["scenarios"]:
                sid = scene["id"]
                base_id = self.lineage.get(fid, {}).get(sid, sid)
                binding = r.rule_prompts.get(sid) if fid in r.chain else None
                inherited_binding = self.base_bindings.get(base_id)
                own_binding = sid in r.graph_prompts.get("rulePrompts", {})
                original = lower.get(base_id)
                edited = local and (original is None or original["source"] != scene["source"])
                scene.update(
                    origin=origin(item if edited or not runtime else runtime),
                    editable=edited or own_binding,
                    inherited=original,
                    inheritedInstruction=self.instruction(inherited_binding, False),
                )
                assigned = binding or r.graph_prompts.get("rulePrompts", {}).get(sid)
                if fid not in r.chain:
                    suspended = next(
                        (
                            {"prompt": pid, "role": note.get("role", "system")}
                            for pid, note in self.detached.items()
                            if note["scenario"] == sid and note.get("resume")
                        ),
                        None,
                    )
                    assigned = suspended or (
                        self.base_bindings.get(sid) if sid not in self.suppressed else None
                    )
                scene["instruction"] = self.instruction(assigned, bool(binding))
                inherited_role = (
                    (r.instance_prompts or {}).get("rulePrompts", {}).get(sid) or {}
                ).get("role", "system")
                retained = [
                    self.instruction(
                        {
                            "prompt": pid,
                            "role": self.detached.get(pid, {}).get("role", inherited_role),
                        },
                        False,
                    )
                    for pid, owner in r.scenario_instructions.items()
                    if owner == sid
                ]
                scene["retainedInstructions"] = [
                    note
                    for note in retained
                    if note and (not assigned or note["id"] != assigned["prompt"])
                ]
                if any(note["id"] in self.detached for note in scene["retainedInstructions"]):
                    scene["editable"] = True
                if fid in r.chain or sid not in self.scenes:
                    self.scenes[sid] = scene
            self.features[fid] = dict(
                meta,
                id=fid,
                path=item.path,
                origin=origin(item),
                text=item.text or "",
                local=local,
                enabled=fid in r.chain,
                problem=item.problem,
            )

    def instruction(self, binding, active):
        if not binding or (item := self.r.items["prompts"].get(binding["prompt"])) is None:
            return None
        return {
            "id": item.key,
            "role": binding["role"],
            "text": item.text,
            "path": item.path,
            "origin": origin(item),
            "active": active,
        }

    def state(self):
        r = self.r
        return {
            "key": r.key,
            "label": r.graph.get("label", r.key),
            "revision": self.revision,
            "features": list(self.features.values()),
            "order": list(r.chain),
            "limits": r.registries["rules"][3].get("limits", {}),
            "templates": {
                key: row.path for key, row in r.items["queries"].items() if row.text is not None
            },
            "issues": list(r.issues),
        }

    def feature_edits(self, edits, renames, order):
        ids = {key: [s["id"] for s in f["scenarios"]] for key, f in self.features.items()}
        for key, value in edits.items():
            previous = ids.get(key, [])
            old_scenes = self.features.get(key, {}).get("scenarios", [])
            if value is None:
                if not self.features.get(key, {}).get("local"):
                    raise FormError("Only a graph's own feature can be removed or restored.")
                self.package.remove("rules", key)
                new_scenes = list(self.base.get(key, {}).values())
                for sid, original in self.lineage.get(key, {}).items():
                    if sid in previous and original in self.base[key]:
                        renames.setdefault(sid, original)
                ids[key] = [s["id"] for s in new_scenes]
                if key not in self.r.instance_rules:
                    ids.pop(key)
                    if key in order:
                        order.remove(key)
            elif isinstance(value, str):
                new = feature_details(value, key)
                new_scenes = new["scenarios"]
                ids[key] = [s["id"] for s in new_scenes]
                runtime = self.r.instance_rules.get(key)
                if runtime and runtime.text == value:
                    if self.features[key]["local"]:
                        self.package.remove("rules", key)
                else:
                    self.package.put("rules", key, value)
            else:
                raise FormError("Enter Gherkin text for each feature.")
            following = ids.get(key, [])
            # Changing the Feature heading changes every ID. Match its children by
            # Rule and Scenario heading, even when the source has also been reordered.
            titles = {(s["group"], s["title"]): s["id"] for s in new_scenes}
            for old in old_scenes:
                before, after = old["id"], titles.get((old["group"], old["title"]))
                if (
                    before not in following
                    and after
                    and after not in previous
                    and after not in renames.values()
                ):
                    renames.setdefault(before, after)
            missing = set(previous) - set(following) - renames.keys()
            added = set(following) - set(previous) - set(renames.values())
            if added and missing.intersection(self.r.scenario_instructions.values()):
                raise FormError(
                    "Rename the scenario in the designer to keep its instruction when replacing the source."
                )
            for old, new in renames.items():
                if old in previous and new in following and old != new:
                    base_id = self.lineage.get(key, {}).get(old, old)
                    if base_id in self.base.get(key, {}) and base_id != new:
                        self.lineage.setdefault(key, {})[new] = base_id
            if key in self.lineage:
                self.lineage[key] = {
                    sid: base for sid, base in self.lineage[key].items() if sid in following
                }
                if not self.lineage[key]:
                    del self.lineage[key]
        for old, new in renames.items():
            if not any(
                old in {s["id"] for s in self.features.get(key, {}).get("scenarios", [])}
                and new in ids.get(key, [])
                for key in edits
            ):
                raise FormError("A renamed scenario must belong to the same edited feature.")
        return ids

    def forget_instruction(self, pid, all_bindings):
        if (
            pid not in self.r.graph_prompts.get("prompts", {})
            or pid in (self.r.instance_prompts or {}).get("prompts", {})
            or any(row and row["prompt"] == pid for row in all_bindings.values())
            or pid not in self.r.scenario_instructions
        ):
            return
        self.package.remove("prompts", pid)
        self.detached.pop(pid, None)

    def write_instructions(self, edits, renames, ids, order):
        r = self.r
        children = {sid for rows in ids.values() for sid in rows}
        active = {sid for fid in order for sid in ids.get(fid, [])}
        before = deepcopy(r.graph_prompts.get("rulePrompts", {}))
        bindings = dict(before)
        effective = {**self.base_bindings, **before}
        for old in renames:
            bindings.pop(old, None)
        for old, new in renames.items():
            if old in effective:
                bindings[new] = effective[old]
            elif new in self.base_bindings:
                bindings[new] = None
        for pid, row in self.detached.items():
            row["scenario"] = renames.get(row["scenario"], row["scenario"])
        self.suppressed = {renames.get(sid, sid) for sid in self.suppressed} & children
        obsolete = set()
        for sid in list(bindings):
            if sid not in active:
                row = bindings.pop(sid)
                if row and sid in children:
                    item = r.items["prompts"][row["prompt"]]
                    self.detached[item.key] = {
                        "scenario": sid,
                        "file": item.path,
                        "role": row["role"],
                        "resume": True,
                    }
                elif row:
                    obsolete.add(row["prompt"])
                elif sid in children:
                    self.suppressed.add(sid)
        for sid in self.suppressed & active:
            bindings[sid] = None
        self.suppressed -= active
        for pid, row in list(self.detached.items()):
            sid = row["scenario"]
            if sid not in children:
                obsolete.add(pid)
                del self.detached[pid]
            elif row.get("resume") and sid in active:
                bindings[sid] = {"prompt": pid, "role": row.get("role", "system")}
                del self.detached[pid]
        for sid, edit in edits.items():
            if sid not in children:
                raise FormError("Choose an existing scenario for its instruction.")
            previous = next((old for old, new in renames.items() if new == sid), sid)
            scene = self.scenes.get(previous, {})
            note = scene.get("instruction")
            if edit is None or edit == "inherit":
                self.suppressed.discard(sid)
                bindings.pop(sid, None)
                if edit is None and self.base_bindings.get(sid) and sid in active:
                    bindings[sid] = None
                elif edit is None and self.base_bindings.get(sid):
                    self.suppressed.add(sid)
                elif edit == "inherit" and sid in active:
                    source_id = next(
                        (entries[sid] for entries in self.lineage.values() if sid in entries), sid
                    )
                    inherited = self.base_bindings.get(source_id)
                    if inherited and inherited != self.base_bindings.get(sid):
                        bindings[sid] = inherited
                if note:
                    obsolete.add(note["id"])
                    self.detached.pop(note["id"], None)
                continue
            if (
                not isinstance(edit, dict)
                or set(edit) - {"text", "role", "active", "id"}
                or not isinstance(edit.get("text"), str)
                or not edit["text"].strip()
                or edit.get("role") not in ("system", "user")
                or type(edit.get("active", True)) is not bool
            ):
                raise FormError("Enter an instruction and select its message role.")
            if edit.get("id") and (not note or edit["id"] != note["id"]):
                note = next(
                    (
                        candidate
                        for candidate in scene.get("retainedInstructions", [])
                        if candidate["id"] == edit["id"]
                    ),
                    None,
                )
                if not note:
                    raise FormError("Choose an instruction owned by this scenario.")
            pid = note["id"] if note else None
            if note and edit["text"] == note["text"]:
                path = note["path"]
            else:
                if not pid or pid in (r.instance_prompts or {}).get("prompts", {}):
                    stem = f"rule-{sid}"
                    pid = stem
                    index = 2
                    while pid in r.items["prompts"] or pid in self.package.registry("prompts")[
                        1
                    ].get("prompts", {}):
                        pid = f"{stem}-{index}"
                        index += 1
                variables = list(dict.fromkeys(PROMPT_VARIABLE_PATTERN.findall(edit["text"])))
                path = self.package.put(
                    "prompts", pid, edit["text"], {"variables": variables} if variables else {}
                )
            attach = edit.get("active", note["active"] if note else True)
            if sid in active and attach:
                replaced = bindings.get(sid) or self.base_bindings.get(sid)
                if (
                    replaced
                    and (prior := replaced["prompt"]) != pid
                    and prior in r.graph_prompts.get("prompts", {})
                ):
                    self.detached[prior] = {
                        "scenario": sid,
                        "file": r.items["prompts"][prior].path,
                        "role": replaced["role"],
                    }
                bindings[sid] = {"prompt": pid, "role": edit["role"]}
                self.detached.pop(pid, None)
            else:
                if note and note["active"]:
                    bindings.pop(sid, None)
                    if sid in active and self.base_bindings.get(sid):
                        bindings[sid] = None
                self.detached[pid] = {
                    "scenario": sid,
                    "file": path,
                    "role": edit["role"],
                    "resume": sid not in active
                    and (attach or self.detached.get(pid, {}).get("resume", False)),
                }
        if bindings != before:
            self.package.registry("prompts")[1]["rulePrompts"] = bindings
        for pid in obsolete:
            self.forget_instruction(pid, bindings)

    def prepare(self, revision, changes):
        if self.revision != revision:
            raise ConfigError("config_changed")
        if not isinstance(changes, dict) or set(changes) - {
            "features",
            "order",
            "limits",
            "renames",
            "instructions",
        }:
            raise FormError("Choose the scenario changes to save.")
        r = self.r
        edits, renames, instructions = (
            changes.get(k, {}) for k in ("features", "renames", "instructions")
        )
        if not all(isinstance(v, dict) for v in (edits, renames, instructions)) or not all(
            isinstance(k, str) and ID.fullmatch(k) for k in edits
        ):
            raise FormError("Choose valid feature and scenario identifiers.")
        if not all(isinstance(v, str) for v in renames.values()) or len(
            set(renames.values())
        ) != len(renames):
            raise FormError("Each renamed scenario needs a distinct identity.")
        order = changes.get("order", list(r.chain))
        if (
            not isinstance(order, list)
            or not all(isinstance(k, str) for k in order)
            or len(set(order)) != len(order)
        ):
            raise FormError("Use each enabled feature once in the follow-up order.")
        order = list(order)
        renames = dict(renames)
        ids = self.feature_edits(edits, renames, order)
        if set(order) - ids.keys():
            raise FormError("The follow-up order includes an unknown feature.")
        if order != list(r.chain) or "limits" in changes:
            _, rules = self.package.registry("rules")
            rules["chain"] = order
            if "limits" in changes:
                rules["limits"] = changes["limits"]
        self.write_instructions(instructions, renames, ids, order)
        self.package.finish()
        pending = {name: new for name, (_, new) in self.package.files.items()}
        proposed = GraphResources(
            r.root, r.key, pending=pending, registration=self.package.registration
        )
        for kind in self.package.registries:
            if not proposed.registries[kind][-1]:
                raise FormError(proposed.issues[0])
        for issue in proposed.issues:
            if issue not in r.issues or issue in proposed.policy_issues:
                raise FormError(issue)
        return proposed

    def publish(self, identity):
        r, package = self.r, self.package

        def register(doc):
            doc["knowledgeGraph"]["profiles"][r.key].update(package.registration)

        private = r.detached_changes(self.detached)
        metadata = {
            k: v
            for k, v in (("origins", self.lineage), ("suppressed", sorted(self.suppressed)))
            if v
        }
        new_lineage = json.dumps(metadata, indent=2).encode() if metadata else None
        if new_lineage != self.lineage_bytes:
            private[self.lineage_name] = self.lineage_bytes, new_lineage
        save_files(
            r.root / "config.yml",
            r.config_revision,
            package.files,
            register if package.registration else None,
            identity,
            private_files=private,
        )


def scenario_state(root, key):
    return ScenarioWorkspace(root, key).state()


def save_scenarios(root, key, revision, changes, identity):
    workspace = ScenarioWorkspace(root, key)
    workspace.prepare(revision, changes)
    workspace.publish(identity)
    return scenario_state(root, key)
