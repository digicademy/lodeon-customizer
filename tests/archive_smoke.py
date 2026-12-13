"""Exercise the extracted app, personal files and a real LiteLLM HTTP request."""

import argparse
import hashlib
import re
import html
import json
import os
import shutil
import subprocess
import tarfile
import threading
import time
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from qa_artifacts import artifact_report, verify_contents

from qa_credentials import MODEL_KEY as KEY

ORIGIN = "https://stories.example.org"


class ProviderServer(ThreadingHTTPServer):
    calls: int = 0


class Provider(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.partition("?")[0] != "/api/v1/datasets" or self.headers.get("Authorization") != "Bearer " + KEY:
            self.send_error(400)
            return
        self.send_json({"code": 0, "data": [{"id": "sample-dataset", "name": "Sample documents"}]})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if (self.path != "/v1/chat/completions" or self.headers.get("Authorization") != "Bearer " + KEY
                or payload["model"] != "fixture" or payload["messages"][-1]["content"] != "ping"):
            self.send_error(400)
            return
        self.server.calls += 1
        result = {"id": "fixture", "object": "chat.completion", "created": 1234, "model": "fixture",
                  "choices": [{"index": 0, "message": {"role": "assistant", "content": "pong"},
                               "finish_reason": "stop"}]}
        self.send_json(result)

    def send_json(self, result):
        body = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def request(port, method, path, body=None, *, origin=None, grant=None, status=200, form=False, timeout=45):
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        headers = {}
        if origin:
            headers["Origin"] = origin
        if grant:
            headers["Authorization"] = "Bearer " + grant
        if body is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
            body = urlencode(body) if form else json.dumps(body)
        conn.request(method, path, body, headers)
        res = conn.getresponse()
        raw = res.read()
        if res.status != status:
            raise RuntimeError(f"{method} {path} returned {res.status}, expected {status}")
        if KEY.encode() in raw:
            raise RuntimeError("Credential in a public response")
        if res.getheader("Content-Type", "").startswith("application/json") and raw:
            return json.loads(raw)
        return raw.decode()
    finally:
        conn.close()


def check_archive(archive, scratch, system, name, build_info):
    scratch.mkdir(parents=True)
    if system == "macos":
        subprocess.run(["ditto", "-x", "-k", archive, scratch], check=True)
        exe = scratch / (name + ".app") / "Contents/MacOS" / name
    elif system == "windows":
        shutil.unpack_archive(archive, scratch)
        exe = scratch / name / (name + ".exe")
    else:
        with tarfile.open(archive) as package:
            package.extractall(scratch, filter="data")
        exe = scratch / name / name
    # Use the normal desktop data path in a fresh home. No source checkout or Python path.
    home = scratch / "User Renée"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "LODEON_", "VIRTUAL_ENV"))}
    env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home / "local"),
               XDG_DATA_HOME=str(home / "xdg"), TOKENIZERS_PARALLELISM="false")
    data_base = {"windows": home / "local", "linux": home / "xdg",
                 "macos": home / "Library/Application Support"}[system]
    data = data_base / "LODEON-Customizer" / "data"
    config = data / "config.yml"
    proc = None
    port_file = scratch / "desktop-port"
    desktop_args = [exe, "--test-port-file", port_file]
    if system == "linux":
        browser = home / "smoke-browser"
        browser.write_text(
            """#!/bin/sh
printf '%s\\n' "$1" "${LD_LIBRARY_PATH-<unset>}" > "$HOME/browser-launch"
""",
            encoding="utf-8",
        )
        browser.chmod(0o700)
        env.update(BROWSER="smoke-browser %s", PATH=str(home) + os.pathsep + env["PATH"])
        env.pop("LD_LIBRARY_PATH", None)
        env.pop("LD_LIBRARY_PATH_ORIG", None)
    else:
        desktop_args.append("--no-browser")

    def launch(phase):
        nonlocal proc
        port_file.unlink(missing_ok=True)
        proc = subprocess.Popen(desktop_args, cwd=home, env=env)
        until = time.monotonic() + 60
        last_error = None
        while proc.poll() is None:
            remaining = until - time.monotonic()
            if remaining <= 0:
                raise RuntimeError(f"{phase}: the extracted app was not ready within 60 seconds") from last_error
            value = port_file.read_text(encoding="ascii") if port_file.exists() else ""
            if not value:
                time.sleep(0.15)
                continue
            port = int(value)
            try:
                page = request(port, "GET", "/", timeout=min(2, remaining))
            except (ConnectionRefusedError, TimeoutError) as error:
                last_error = error
                time.sleep(0.15)
                continue
            if f'name="current" value="{data.resolve()}"' not in html.unescape(page):
                raise RuntimeError(f"{phase}: the extracted app did not open its test data folder")
            if any(f"<dt>{html.escape(k)}</dt><dd>{html.escape(v)}</dd>" not in page
                   for k, v in build_info.items()):
                raise RuntimeError(f"{phase}: Help does not identify this archive build")
            return port
        raise RuntimeError(f"{phase}: desktop exited with status {proc.returncode} before it was ready")

    def quit_app(port):
        request(port, "POST", "/quit", origin=f"http://127.0.0.1:{port}")
        if proc.wait(timeout=15) != 0:
            raise RuntimeError("Desktop did not quit cleanly")

    with ProviderServer(("127.0.0.1", 0), Provider) as provider:
        threading.Thread(target=provider.serve_forever, daemon=True).start()
        try:
            port = launch("First launch")
            if system == "linux":
                record = home / "browser-launch"
                if record.read_text().splitlines() != [f"http://127.0.0.1:{port}/", "<unset>"]:
                    raise RuntimeError("Browser inherited the bundled library path on first launch")
                record.unlink()
                env["LD_LIBRARY_PATH"] = str(home / "host libraries")
            subprocess.run(desktop_args, cwd=home, env=env, timeout=15, check=True)
            if system == "linux" and record.read_text().splitlines() != [f"http://127.0.0.1:{port}/", env["LD_LIBRARY_PATH"]]:
                raise RuntimeError("Browser did not receive the original host library path on relaunch")
            if not (data / "lodeon.package.yml").is_file() or ".env" not in (data / ".gitignore").read_text().splitlines() or (data / "models").exists():
                raise RuntimeError("First launch did not create the expected local package")
            request(port, "POST", "/v1/connect", origin=ORIGIN, status=403)
            form = {"instance": ORIGIN + "/lodeon/", "revision": re.search(r'name="revision" value="([a-f0-9]+)"', request(port, "GET", "/"))[1]}
            request(port, "POST", "/instance", form, origin=ORIGIN, form=True, status=403)
            request(port, "POST", "/instance", form, origin=f"http://127.0.0.1:{port}", form=True)
            request(port, "POST", "/v1/connect", origin="https://other.example.org", status=403)
            handshake = {"instance": ORIGIN + "/lodeon/", "models": True, "knowledgeGraphs": False}
            pair = request(port, "POST", "/v1/connect", handshake, origin=ORIGIN)
            story = {"id": "first-story", "title": "First story"}
            reply = request(port, "POST", "/v1/update", {"models": [], "stories": [story],
                            "storyWorkspaceId": str(uuid4())}, origin=ORIGIN, grant=pair["grant"])
            if reply != {"modelSettings": {}} or request(port, "GET", "/stories/status")["stories"] != [story]:
                raise RuntimeError("The extracted app could not exchange the connected Editor lists")
            catalog = request(port, "GET", "/v1/targets", origin=ORIGIN, grant=pair["grant"])
            if catalog["models"]:
                raise RuntimeError("Expected an empty first-run catalog")
            quit_app(port)
            config.write_text(f"""assistant:
  defaultModel: sample
  modelProfiles:
    sample:
      label: Desktop test
      provider: openai-compatible
      model: fixture
      baseURL: http://127.0.0.1:{provider.server_port}/v1
      apiKeyEnv: TEST_MODEL_KEY
      promptCaching: {{enabled: false, retention: default}}
knowledgeGraph:
  profiles:
    sample:
      label: Desktop test
      sparql: {{endpoint: https://example.org/query, method: GET}}
      externalMcpTools:
        - {{server: ragflow, tool: retrieve}}
""", encoding="utf-8")
            keyfile = data / ".env"
            keyfile.write_text("TEST_MODEL_KEY=" + KEY + "\n", encoding="utf-8")
            private = data / ".data/customizer.yml"
            original = config.read_bytes(), keyfile.read_bytes(), private.read_bytes()
            port = launch("Restart")
            page = request(port, "GET", "/graphs/scenarios/sample?feature=empty-sparql-result&scenario=0")
            snapshot = re.search(r'id="scenario-workbench" data-state="([^"]+)"', page)
            if not snapshot:
                raise RuntimeError("The extracted app cannot open Scenarios")
            state = json.loads(html.unescape(snapshot[1]))
            feature = next((row for row in state["features"] if row["id"] == "empty-sparql-result"), None)
            if state["issues"] or not feature or not any((scene["instruction"] or {}).get("id") == "empty-sparql-result"
                                                        for scene in feature["scenarios"]):
                raise RuntimeError("The extracted app cannot resolve its bundled scenario and instruction")
            for area in ("search", "explorer"):
                page = request(port, "GET", f"/graphs/{area}/sample")
                if f'id="{area}-workbench"' not in page:
                    raise RuntimeError(f"The extracted app cannot open the graph’s {area} settings")
            workspace = "/graphs/tools/sample/ragflow"
            page = request(port, "GET", workspace)
            context = re.search(r'data-context="([a-f0-9]+)"', page)
            if not context:
                raise RuntimeError("The extracted app cannot open the graph’s document workspace")
            datasets = request(port, "POST", workspace + "/ragflow/test",
                               {"context": context[1], "revision": "", "server": f"http://127.0.0.1:{provider.server_port}",
                                "key": KEY}, origin=f"http://127.0.0.1:{port}")
            if datasets.get("choices") != [{"id": "sample-dataset", "label": "Sample documents"}]:
                raise RuntimeError("The extracted app could not list RAGFlow datasets")
            if (config.read_bytes(), keyfile.read_bytes(), private.read_bytes()) != original:
                raise RuntimeError("Desktop restart changed personal data")
            request(port, "GET", "/v1/targets", origin=ORIGIN, grant=pair["grant"], status=403)
            if request(port, "GET", "/stories/status")["status"] != "disconnected":
                raise RuntimeError("A connected Editor list survived restart")
            pair = request(port, "POST", "/v1/connect", handshake, origin=ORIGIN)
            access = {"origin": ORIGIN, "grant": pair["grant"]}
            catalog = request(port, "GET", "/v1/targets", **access)
            call = {"operationId": "desktop", "callId": "one", "connectionId": pair["connectionId"],
                    "revision": catalog["revision"], "target": catalog["models"][0]["target"],
                    "task": "answer", "generation": {}, "tools": [], "messages": [{"role":"user","content":"ping"}],
                    "bounds": {"maxInputCharacters": 1024, "maxOutputTokens": 8, "modelRequestTimeoutSeconds": 30}}
            result = request(port, "POST", "/v1/invoke", call, **access)
            if result.get("completion", {}).get("content") != "pong" or provider.calls != 1:
                raise RuntimeError("The packaged model did not return the expected provider response")
            quit_app(port)
        finally:
            if proc and proc.poll() is None:
                proc.kill()
                proc.wait()
            provider.shutdown()
    print(f"{system}: extracted app passed first launch, local setup, restart, dataset discovery and provider invocation")
    return exe


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("system", choices=("linux", "macos", "windows"))
    parser.add_argument("name")
    parser.add_argument("build_info", type=Path)
    parser.add_argument("--compiled", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    with artifact_report(args.report, "extracted native app") as evidence:
        executable = check_archive(
            args.archive.resolve(), args.scratch.resolve(), args.system, args.name,
            json.loads(args.build_info.read_text(encoding="utf-8")),
        )
        evidence["archive"] = args.archive.name
        with args.archive.open("rb") as stream:
            evidence["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        evidence["startupAndRestart"] = "passed"
        evidence.update(verify_contents(
            Path(os.environ["LODEON_CORE_ROOT"]), Path(os.environ["LODEON_CUSTOMIZER_ROOT"]),
            args.compiled, executable, args.system,
        ))
