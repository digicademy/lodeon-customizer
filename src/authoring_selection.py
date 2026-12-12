"""Graph authoring preferences in the running desktop app. Call under settings_lock."""

from .errors import FormError


def available_models(server, preferred_connection=None):
    offers = server.models.catalog(server.models.profile_ids)["models"]
    rows = [
        {
            "id": offer["target"]["profileId"],
            "label": offer["label"],
            "provider": offer["provider"],
            "source": "personal",
        }
        for offer in offers
    ]
    connection, roster = server.grants.authoring_models(preferred_connection)
    for profile_id, item in roster.items():
        rows.append(
            {
                "id": f"instance:{connection}:{profile_id}",
                "profileId": profile_id,
                "connectionId": connection,
                "instance": server.models.instance,
                "label": item["label"],
                "provider": item["provider"],
                "source": "instance",
            }
        )
    return sorted(rows, key=lambda row: (row["label"].casefold(), row["id"]))


def authoring_state(server, root, key):
    choice = (root, key)
    previous = server.authoring_choices.get(choice)
    models = available_models(server, previous.get("connectionId") if previous else None)
    if choice in server.authoring_choices:
        selected = previous["id"] if previous else ""
        if previous and not any(row["id"] == selected for row in models):
            models.append({**previous, "available": False})
    else:
        default = server.models.default_model
        personal_ids = [row["id"] for row in models if row["source"] == "personal"]
        selected = default if default in personal_ids else next(iter(personal_ids), "")
    return {"models": models, "model": selected}


def choose_model(server, root, key, model_id):
    if not isinstance(model_id, str):
        raise FormError("Choose a model or Manual editing.")
    choice = None
    if model_id:
        rows = authoring_state(server, root, key)["models"]
        choice = next(
            (row for row in rows if row["id"] == model_id and row.get("available", True)), None
        )
        if choice is None:
            raise FormError(
                "This authoring model is unavailable. Open Authoring model to choose an available model."
            )
    server.authoring_choices[(root, key)] = choice
    return authoring_state(server, root, key)


def active_model(server, root, key):
    state = authoring_state(server, root, key)
    return next(
        (
            row
            for row in state["models"]
            if row["id"] == state["model"] and row.get("available", True)
        ),
        None,
    )
