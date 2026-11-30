"""Publish package resources and configuration together, with rollback on failure."""

from .configuration import ConfigError, create_if_absent, update_settings
from .import_source import local_path
from .profile_workspace import replace_bytes
from .profiles import LocalModels


def save_files(config, revision, files, edit, identity):
    return publish_files(config, revision, files, edit, lambda candidate: LocalModels.load(candidate, identity))


def publish_files(config, revision, files, edit, check):
    created_dirs = []
    written = []

    def publish(candidate):
        for name, (old, new) in files.items():
            path = local_path(config.parent, name)
            if (path.read_bytes() if path.exists() else None) != old:
                raise ConfigError("config_changed")
            if new == old:
                continue
            missing = []
            parent = path.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            for directory in reversed(missing):
                directory.mkdir()
                created_dirs.append(directory)
            if old is None:
                if not create_if_absent(path, new):
                    raise ConfigError("config_changed")
            else:
                replace_bytes(path, new)
            written.append((path, old, new))
        return check(candidate)

    try:
        return update_settings(config, revision, publish, edit)
    except BaseException:
        for path, old, new in reversed(written):
            if path.is_file() and path.read_bytes() == new:
                if old is None:
                    path.unlink()
                else:
                    replace_bytes(path, old)
        for directory in reversed(created_dirs):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        raise
