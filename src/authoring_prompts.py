"""System instructions for the Customizer's own graph authoring actions."""

from importlib.resources import files

import yaml
from resolver.resource_schemas import validate_prompt_registry


def authoring_system_prompt(action: str) -> str:
    directory = files(__package__).joinpath("authoring-prompts")
    registry = yaml.safe_load(directory.joinpath("registry.yml").read_text(encoding="utf-8"))
    validate_prompt_registry(registry, overlay=True)
    filename = registry["prompts"][action]["file"]
    return directory.joinpath(filename).read_text(encoding="utf-8").strip()
