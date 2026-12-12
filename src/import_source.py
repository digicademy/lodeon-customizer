"""Read selected public package files in place, including files inside ZIPs."""

import stat
from contextlib import contextmanager
from pathlib import Path, PurePosixPath, PureWindowsPath
from zipfile import BadZipFile, ZipFile

import yaml
from resolver.contract_validation import parse_lodeon_package_manifest
from resolver.contracts import PACKAGE_MANIFEST_NAME

from .errors import FormError
from .package_inventory import public_name


ZIP_READ_LIMIT = 64 * 1024 * 1024


def relative_name(name, suffixes=()):
    if (
        not isinstance(name, str)
        or not name
        or (suffixes and PurePosixPath(name).suffix.lower() not in suffixes)
    ):
        raise FormError("A resource has an invalid package path or file type.")
    for part in name.split("/"):
        if (
            not part
            or part.startswith(".")
            or not public_name(part)
            or part.endswith((" ", "."))
            or PureWindowsPath(part).is_reserved()
            or any(c in '<>:"\\|?*' or ord(c) < 32 for c in part)
        ):
            raise FormError("A resource path must stay inside the public package.")
    return name


def resource_name(name, suffixes):
    name = relative_name(name, suffixes)
    if name.casefold() in {"config.yml", PACKAGE_MANIFEST_NAME}:
        raise FormError("A package manifest or configuration cannot be copied as a resource.")
    return name


def local_path(root, name):
    path = root / relative_name(name)
    if (
        path.resolve() != root.resolve() / name
        or path.is_symlink()
        or (path.exists() and not path.is_file())
        or any(parent.exists() and not parent.is_dir() for parent in path.parents if parent != root)
    ):
        raise FormError(f"Expected a regular package file at {name}.")
    return path


def mapping(raw, name):
    try:
        value = yaml.safe_load(raw) if raw is not None else None
    except (ValueError, yaml.YAMLError):
        raise FormError(f"Cannot read YAML from {name}.") from None
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise FormError(f"Expected a YAML mapping in {name}.")
    return value


class PackageSource:
    def __init__(self, path, archive):
        self.path = path
        self.archive = archive
        self.prefix = ""
        if archive:
            manifests = [
                n
                for n in archive.namelist()
                if n.endswith("/" + PACKAGE_MANIFEST_NAME)
                and n.count("/") == 1
                and not n.startswith("__MACOSX/")
            ]
            if PACKAGE_MANIFEST_NAME not in archive.NameToInfo:
                if len(manifests) != 1:
                    raise FormError(
                        "Choose a ZIP containing one package at its root or in one enclosing folder."
                    )
                self.prefix = relative_name(manifests[0]).rsplit("/", 1)[0] + "/"
            self.duplicates = set()
            seen = set()
            for info in archive.infolist():
                if info.filename in seen:
                    self.duplicates.add(info.filename)
                seen.add(info.filename)
        self.bytes_read = 0
        self.cache = {}
        data = mapping(self.read(PACKAGE_MANIFEST_NAME), PACKAGE_MANIFEST_NAME)
        self.manifest = parse_lodeon_package_manifest(
            data, root=path, source=path / PACKAGE_MANIFEST_NAME
        )
        self.config = mapping(self.read("config.yml", optional=True), "config.yml")

    def contains(self, name):
        name = relative_name(name)
        if self.archive:
            return self.prefix + name in self.archive.NameToInfo
        return local_path(self.path, name).is_file()

    def read(self, name, *, optional=False):
        name = relative_name(name)
        if name in self.cache:
            return self.cache[name]
        if self.archive:
            member = self.prefix + name
            info = self.archive.NameToInfo.get(member)
            if info is not None:
                if member in self.duplicates or stat.S_IFMT(info.external_attr >> 16) not in (
                    0,
                    stat.S_IFREG,
                ):
                    raise FormError(f"Ambiguous or non-regular ZIP entry at {name}.")
                size = info.file_size
        else:
            path = local_path(self.path, name)
            info = path.stat() if path.exists() else None
            if info is not None:
                size = info.st_size
        if info is None:
            if optional:
                return None
            raise FormError(f"Required source file is missing: {name}.")
        self.bytes_read += size
        if self.bytes_read > ZIP_READ_LIMIT:
            raise FormError("The selected package resources exceed 64 MiB. Select fewer entries.")
        try:
            content = self.archive.read(info) if self.archive else path.read_bytes()
        except (BadZipFile, NotImplementedError, RuntimeError):
            raise FormError(
                f"Cannot read ZIP entry {name}. Choose a valid, unencrypted ZIP."
            ) from None
        self.cache[name] = content
        return content


@contextmanager
def open_source(value, destination):
    path = Path(value).expanduser()
    if not path.is_absolute() or ".git" in {p.casefold() for p in path.resolve().parts}:
        raise FormError("Choose a local package folder or ZIP using an absolute path.")
    path = path.resolve()
    if path.is_dir():
        if path == destination or path in destination.parents:
            raise FormError("Choose a source folder separate from the open package.")
        yield PackageSource(path, None)
    elif path.is_file() and path.suffix.lower() == ".zip":
        try:
            with ZipFile(path) as archive:
                yield PackageSource(path, archive)
        except BadZipFile:
            raise FormError(
                "Cannot read this ZIP. Choose a valid, unencrypted package ZIP."
            ) from None
    else:
        raise FormError("Choose an existing package folder or ZIP.")
