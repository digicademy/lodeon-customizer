"""Read the script scopes delivered by the installed desktop views, including the widget frame."""

import base64
import hashlib
import json
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import httpx
import yaml
from lodeon_customizer import desktop
from lodeon_customizer.configuration import PRIVATE_SETTINGS, initialize
from lodeon_customizer.folders import load_folder
from lodeon_customizer.http_service import ModelService
from lodeon_customizer.profile_workspace import snapshot

from qa_setup import ROOT, WORK

# Views may share the same bundle. Keep distinct renderers, including the optional tool workspace.
PAGES = (
    "/",
    "/models",
    "/brokers",
    "/graphs",
    "/models/new",
    "/brokers/new",
    "/files",
    "/instance-models/edit/shared",
    "/instance-graphs/edit/shared",
    "/instance-graphs/tools/shared",
    "/instance-graphs/tools/shared/ragflow",
    "/stories",
    "/stories/git-sync",
    "/import/graphs",
    "/import/models",
    "/import/brokers",
    *(
        f"/graphs/{page}/archive"
        for page in (
            "edit",
            "ontologies",
            "query-builder",
            "prompts",
            "questions",
            "scenarios",
            "search",
            "explorer",
            "tools",
            "resources",
            "design",
            "details",
        )
    ),
    "/graphs/tools/archive/ragflow",
)


class InlineScripts(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.scripts: list[tuple[str | None, str]] = []
        self.active = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            attributes = dict(attrs)
            if "src" in attributes:
                raise ValueError(f"Uninspected external script: {attributes['src']}")
            self.scripts.append((attributes.get("nonce"), ""))
            self.active = True

    def handle_data(self, data: str) -> None:
        if self.active:
            nonce, source = self.scripts[-1]
            self.scripts[-1] = (nonce, source + data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self.active = False


def scripts_for(response: httpx.Response) -> list[str]:
    response.raise_for_status()
    document = InlineScripts()
    document.feed(response.text)
    document.close()
    policy = next(
        (
            p.split()[1:]
            for p in response.headers["Content-Security-Policy"].split(";")
            if p.strip().startswith("script-src ")
        ),
        [],
    )
    if not document.scripts:
        raise ValueError(f"{response.url.path}: no script was rendered")
    scripts = []
    for nonce, source in document.scripts:
        digest = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode("ascii")
        if f"'sha256-{digest}'" not in policy and (not nonce or f"'nonce-{nonce}'" not in policy):
            raise ValueError(
                f"{response.url.path}: inline script rejected by its Content-Security-Policy"
            )
        scripts.append(source)
    return scripts


def check_pages() -> None:
    with TemporaryDirectory(prefix="page-scopes-", dir=WORK) as tmp:
        package = Path(tmp)
        initialize(package)
        origin = "https://editor.example"
        with (package / PRIVATE_SETTINGS).open("a", encoding="utf-8") as settings:
            settings.write(f"instance: {origin}/\n")
        identity, models = load_folder(package)
        graph = {
            "label": "Archive",
            "sparql": {"endpoint": "https://example.test/query", "method": "POST"},
            "externalMcpTools": [{"server": "ragflow", "tool": "retrieve"}],
        }
        (package / "config.yml").write_text(
            yaml.safe_dump(
                {
                    "knowledgeGraph": {"profiles": {"archive": graph}},
                    "nodes": {"sparql": {"profiles": {"archive": {"configFile": "builder.ttl"}}}},
                }
            ),
            encoding="utf-8",
        )
        (package / "builder.ttl").write_text("# Archive\n", encoding="utf-8")
        revision = snapshot(package, "archive")["revision"]
        with ModelService(("127.0.0.1", 0), models, data=package, identity=identity) as service:
            token = service.grants.connect(origin, models=True, graphs=True)["grant"]
            service.grants.update(
                origin,
                token,
                {
                    "models": [
                        {
                            "id": "shared",
                            "label": "Shared model",
                            "provider": "ollama",
                            "sampling": {},
                        }
                    ],
                    "knowledgeGraphs": [
                        {
                            "id": "shared",
                            "label": "Shared graph",
                            "externalTools": graph["externalMcpTools"],
                        }
                    ],
                },
                {},
            )
            thread = Thread(target=service.serve_forever)
            thread.start()
            try:
                with httpx.Client(
                    base_url=f"http://127.0.0.1:{service.server_port}", trust_env=False
                ) as client:
                    pages = {
                        route: scripts_for(client.get(route))
                        for route in (*PAGES, f"/graphs/sparnatural/archive?revision={revision}")
                    }
            finally:
                service.shutdown()
                thread.join()

    # Keep upstream bundles opaque to first-party lint. Their public symbol is present only on
    # pages that really included that exact compiled asset. Preserve every other inline statement.
    ui = desktop.compiled_ui()
    theme = (ui / "desktop-theme.js").read_text(encoding="utf-8")
    explorer = (ui / "graph-explorer-viewer.js").read_text(encoding="utf-8")
    export = re.search(r"\bvar\s+(LodeonExplorer)\s*=", explorer)
    if not export:
        raise ValueError("The compiled Explorer viewer does not export LodeonExplorer.")
    widget = re.sub(
        r"</script",
        lambda _: r"<\/script",
        (ui / "sparnatural/sparnatural.js").read_text(encoding="utf-8"),
        flags=re.I,
    )
    found = set()
    authored = {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "src").glob("*.js")}
    for route, scripts in pages.items():
        frame = route.startswith("/graphs/sparnatural/")
        required = {"Sparnatural": widget} if frame else {"desktop theme": theme}
        if route == "/graphs/explorer/archive":
            required["Explorer viewer"] = explorer
        for name, asset in required.items():
            if not any(asset in code for code in scripts):
                raise ValueError(f"{route}: missing compiled {name} script.")
        for index, code in enumerate(scripts):
            code = (
                code.replace(theme, "")
                .replace(explorer, f"var {export[1]} = {{}};")
                .replace(widget, "")
            )
            found.update(name for name, body in authored.items() if body in code)
            scripts[index] = code
    if missing := authored.keys() - found:
        raise ValueError("Scripts missing from the rendered pages: " + ", ".join(sorted(missing)))
    subprocess.run(
        ["node", ROOT / "tests/page-scripts.cjs"],
        cwd=ROOT,
        input=json.dumps(pages),
        text=True,
        encoding="utf-8",
        check=True,
    )
    print(
        f"Page dependencies passed: {len(pages)} rendered pages, {len(found)} owned browser scripts."
    )
