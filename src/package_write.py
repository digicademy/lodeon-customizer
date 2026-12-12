"""Publish package resources and configuration together, with rollback on failure."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .configuration import ConfigError, config_revision, create_if_absent, update_settings
from .import_source import local_path
from .profiles import LocalModels


def replace_bytes(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        temp = Path(pending.name)
        try:
            pending.write(content)
        except BaseException:
            pending.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save_files(config, revision, files, edit, identity, *, private_files=None):
    return publish_files(
        config,
        revision,
        files,
        edit,
        lambda candidate: LocalModels.load(candidate, identity),
        private_files=private_files,
    )


def publish_files(config, revision, files, edit, check, *, private_files=None):
    created_dirs = []
    written = []

    def publish(candidate):
        destinations = [(local_path(config.parent, name), change) for name, change in files.items()]
        if private_files:
            private = config.parent / ".data"
            if private.is_symlink() or not private.is_dir():
                raise ConfigError("invalid_private_settings")
            destinations.extend(
                (local_path(private, name), change) for name, change in private_files.items()
            )
        for path, (old, new) in destinations:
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
            if new is None:
                path.unlink()
            elif old is None:
                if not create_if_absent(path, new):
                    raise ConfigError("config_changed")
            else:
                replace_bytes(path, new)
            written.append((path, old, new))
        return check(candidate)

    try:
        if edit is None:
            original = config.read_bytes()
            if config_revision(config, original) != revision:
                raise ConfigError("config_changed")
            result = publish(config)
            if config.read_bytes() != original:
                raise ConfigError("config_changed")
            return result
        return update_settings(config, revision, publish, edit)
    except BaseException:
        for path, old, new in reversed(written):
            if new is None:
                create_if_absent(path, old)
            elif path.is_file() and path.read_bytes() == new:
                if old is None:
                    path.unlink()
                else:
                    replace_bytes(path, old)
        for directory in reversed(created_dirs):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        raise
