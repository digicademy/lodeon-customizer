"""Select a local settings directory without copying credentials between folders."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from .configuration import ConfigError, PRIVATE_SETTINGS, initialize, read_private_settings
from .profiles import LocalModels


def pick_folder(*, archive=False):
    title = "Choose a package ZIP" if archive else "Choose a LODEON package folder"
    if sys.platform == "darwin":
        kind = 'file of type {"zip"}' if archive else "folder"
        command = ["osascript", "-e", f'POSIX path of (choose {kind} with prompt "{title}")']
    elif os.name == "nt":
        dialog = (
            "$d = New-Object Windows.Forms.OpenFileDialog; $d.Filter = 'Package ZIP (*.zip)|*.zip'; "
            if archive
            else "$d = New-Object Windows.Forms.FolderBrowserDialog; "
        )
        result_path = "$d.FileName" if archive else "$d.SelectedPath"
        command = [
            "powershell.exe",
            "-NoProfile",
            "-STA",
            "-Command",
            "Add-Type -AssemblyName System.Windows.Forms; "
            + dialog
            + "if ($d.ShowDialog() -eq 'OK') { [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
            f"[Console]::WriteLine({result_path}) }}",
        ]
    elif shutil.which("zenity"):
        command = [
            "zenity",
            "--file-selection",
            "--file-filter=*.zip" if archive else "--directory",
            f"--title={title}",
        ]
    elif shutil.which("kdialog"):
        command = (
            ["kdialog", "--getopenfilename", ".", "*.zip"]
            if archive
            else ["kdialog", "--getexistingdirectory"]
        )
    else:
        raise ConfigError("folder_picker_unavailable")
    result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace")
    return result.stdout.rstrip("\r\n") if result.returncode == 0 else ""


def load_folder(data, *, reload=False):
    data = data.resolve()
    if ".git" in {part.casefold() for part in data.parts}:
        raise ConfigError("folder_invalid")
    for name in (
        "config.yml",
        "lodeon.package.yml",
        ".gitignore",
        ".env",
        PRIVATE_SETTINGS.parent,
        PRIVATE_SETTINGS,
    ):
        if (data / name).is_symlink():
            raise ConfigError("folder_invalid")
    config = data / "config.yml"
    identity = (
        UUID(read_private_settings(data / PRIVATE_SETTINGS)["serviceId"])
        if reload
        else initialize(data)
    )
    return identity, LocalModels.load(config, identity)


def open_folder(server, value):
    data = Path(value).expanduser()
    if not value or not data.is_absolute() or not data.is_dir():
        raise ConfigError("folder_invalid")
    data = data.resolve()
    same_folder = not server.folder_warning and data == server.data.resolve()
    identity, models = load_folder(data, reload=same_folder)
    if server.folder_preference and not same_folder:
        preference = server.folder_preference
        preference.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=preference.parent, delete=False) as pending:
            pending.write(os.fsencode(data))
        candidate = Path(pending.name)
        try:
            candidate.replace(preference)
        finally:
            candidate.unlink(missing_ok=True)
    server.data, server.identity = data, identity
    server.set_models(models, new_package=not same_folder, graphs_changed=True)
    server.folder_warning = ""
    return same_folder
