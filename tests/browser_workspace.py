"""Public import sources and two separate destination packages for the browser test."""

from pathlib import Path
from zipfile import ZipFile

import yaml


def prepare_workspace(package: Path) -> None:
    source = package.parent / "source"
    source.mkdir()
    (package.parent / "second").mkdir()
    (package / "sample.rq").write_text("ASK { ?s ?p ?o }\n", encoding="utf-8")
    (source / "lodeon.package.yml").write_text(
        "schemaVersion: 1\nid: qa/source\nversion: '1'\n", encoding="utf-8"
    )
    model = {
        "label": "Imported worker",
        "provider": "ollama",
        "model": "fixture",
        "baseURL": "http://127.0.0.1:12345",
        "promptCaching": {"enabled": False, "retention": "default"},
    }
    graph = {
        "label": "Imported archive",
        "sparql": {"endpoint": "https://example.invalid/query", "method": "POST"},
        "contextFiles": {"ontologies": ["terms.ttl"]},
    }
    config = {
        "assistant": {"modelProfiles": {"worker": model}},
        "knowledgeGraph": {"profiles": {"archive": graph}},
    }
    (source / "config.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    (source / "terms.ttl").write_text("<urn:one> <urn:links> <urn:two> .\n", encoding="utf-8")
    with ZipFile(package.parent / "source.zip", "w") as archive:
        for path in source.iterdir():
            archive.write(path, "published/" + path.name)
