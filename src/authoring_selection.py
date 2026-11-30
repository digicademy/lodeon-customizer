"""Graph authoring preferences in the running desktop app. Call under settings_lock."""

from .model_form import FormError


def _personal_models(models):
    offers = models.catalog(models.profile_ids)["models"]
    rows = [{"id": offer["target"]["profileId"], "label": offer["label"],
             "provider": offer["provider"], "source": "personal"} for offer in offers]
    return sorted(rows, key=lambda row: (row["label"].casefold(), row["id"]))


def authoring_state(server, root, key):
    models = _personal_models(server.models)
    choice = (root, key)
    if choice in server.authoring_choices:
        previous = server.authoring_choices[choice]
        selected = previous["id"] if previous else ""
        if previous and not any(row["id"] == selected for row in models):
            models.append({**previous, "available": False})
    else:
        default = server.models.default_model
        selected = default if any(row["id"] == default for row in models) else next((row["id"] for row in models), "")
    return {"models": models, "model": selected}


def choose_model(server, root, key, model_id):
    if not isinstance(model_id, str):
        raise FormError("Choose a model or Manual editing.")
    choice = None
    if model_id:
        choice = next((row for row in _personal_models(server.models) if row["id"] == model_id), None)
        if choice is None:
            raise FormError("This authoring model is unavailable. Choose a model from the current package.")
    server.authoring_choices[(root, key)] = choice
    return authoring_state(server, root, key)
