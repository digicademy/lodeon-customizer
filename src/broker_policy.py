"""Project a submitted broker's members, tasks and router into its canonical policy."""

import re
from collections.abc import Mapping
from typing import NotRequired, TypedDict

from resolver.configuration_schema import validate_delegated_broker
from resolver.errors import ConfigResolverError

from .errors import FormError

ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
TASKS = ("plan", "query", "retry", "propose", "answer", "probe", "suggest")


class TaskPolicy(TypedDict):
    strategy: str
    fallbacks: list[str]
    model: NotRequired[str]
    candidates: NotRequired[list[str]]


class BrokerPolicy(TypedDict):
    label: str
    members: dict[str, dict[str, str]]
    tasks: dict[str, TaskPolicy]
    description: NotRequired[str]
    router: NotRequired[dict[str, str]]


def policy_from_form(form: Mapping[str, str]) -> tuple[str, BrokerPolicy]:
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
    policy: BrokerPolicy = {"label": form["label"].strip(), "members": members, "tasks": {}}
    if form["description"].strip():
        policy["description"] = form["description"].strip()
    for task in TASKS:
        strategy = form[f"{task}-strategy"]
        workers = [x.strip() for x in form[f"{task}-workers"].split(",") if x.strip()]
        target: TaskPolicy = {
            "strategy": strategy,
            "fallbacks": [x.strip() for x in form[f"{task}-fallbacks"].split(",") if x.strip()],
        }
        if not workers:
            raise FormError(
                f"Assign {'a worker' if strategy == 'fixed' else 'at least one candidate'} to {task} before saving."
            )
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
        raise FormError(
            f"Check {error.variables.get('path', 'the broker settings')} ({error.variables.get('reason', 'invalid value')})."
        ) from None

    return key, policy
