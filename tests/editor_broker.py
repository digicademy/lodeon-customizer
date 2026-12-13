"""Supply the Editor test's local model and correlate its Assistant answer with the real API trace."""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

from archive_smoke import Provider, ProviderServer
from qa_credentials import MODEL_KEY, check_public


class ReceiptProvider(Provider):
    """Reply through the OpenAI-compatible provider API used by the saved worker."""

    def do_POST(self):
        if (
            self.path != "/v1/chat/completions"
            or self.headers.get("Authorization") != "Bearer " + MODEL_KEY
        ):
            self.send_error(403)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body.get("model") != "fixture":
            self.send_error(400)
            return
        text = json.dumps(body["messages"])
        tools = [item["function"]["name"] for item in body.get("tools", [])]
        message = {"role": "assistant", "content": None}
        if tools == ["lodeon_probe_tool"]:
            message["tool_calls"] = [
                {
                    "id": "probe-fixture",
                    "type": "function",
                    "function": {"name": tools[0], "arguments": '{"ok":"ready"}'},
                }
            ]
        elif str(body["messages"][-1].get("content", "")).startswith("Model task: suggest"):
            message["content"] = '[{"text":"Which records are in this archive?"}]'
        elif receipt := re.search(r"Please confirm archive receipt ([0-9a-f-]{36})\.", text):
            self.server.calls += 1
            message["content"] = f"The archive receipt is confirmed: {receipt.group(1)}."
        else:
            self.send_error(422, "Unrecognized fixture request")
            return
        self.send_json(
            {
                "id": "local-worker",
                "object": "chat.completion",
                "created": 1234,
                "model": "fixture",
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": "tool_calls" if "tool_calls" in message else "stop",
                    }
                ],
            }
        )


@contextmanager
def broker_provider() -> Iterator[str]:
    with ProviderServer(("127.0.0.1", 0), ReceiptProvider) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
            if not server.calls:
                raise ValueError(
                    "The fixed broker's saved provider never received the reader’s question."
                )
        finally:
            server.shutdown()
            thread.join()


def verify_broker_trace(trace_directory: Path, trace_id: str, turn_id: str) -> dict:
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", trace_id):
        raise ValueError("The Editor returned an invalid trace ID.")
    files = list(Path(trace_directory).glob(f"*/trace-{trace_id}.jsonl"))
    if len(files) != 1:
        raise ValueError("Missing or ambiguous Assistant chat trace.")
    raw = files[0].read_bytes()
    check_public(raw, "hosted Assistant trace")
    events = [json.loads(line) for line in raw.splitlines() if line.strip()]
    turn = [
        e
        for e in events
        if e["operation"] == "assistant.chat"
        and e["traceId"] == trace_id
        and e.get("turnId") == turn_id
    ]

    def unique(span, **fields):
        matches = [
            e for e in turn if e["span"] == span and all(e.get(k) == v for k, v in fields.items())
        ]
        if len(matches) != 1:
            raise ValueError(
                f"Expected one correlated {span} event in the fixed-broker Assistant turn."
            )
        return matches[0]

    output = unique("turn.output", answerSource="model")
    broker = output["modelId"]
    if not broker.startswith("personal:") or not broker.endswith(":fixed-team"):
        raise ValueError("The completed turn did not use the selected personal broker.")
    route = unique(
        "model.broker.route",
        modelTask="answer",
        brokerId=broker,
        strategy="fixed",
        selectedModelId="keyed-worker",
    )
    request = unique(
        "model.request",
        brokerId=broker,
        brokerRole="member",
        brokerStrategy="fixed",
        resolvedModelProfileId=route["selectedModelId"],
        executionSource="personal",
        modelTask="answer",
    )
    unique("model.response.full", modelCallId=request["modelCallId"], content=output["message"])
    unique("operation.end", status="success")
    question = unique("turn.input")["message"]
    receipt = re.fullmatch(r"Please confirm archive receipt ([0-9a-f-]{36})\.", question)
    if not receipt or output["message"] != f"The archive receipt is confirmed: {receipt.group(1)}.":
        raise ValueError("The traced answer did not confirm the reader's unique request.")
    return {
        "traceId": trace_id,
        "turnId": turn_id,
        "brokerId": broker,
        "strategy": route["strategy"],
        "worker": route["selectedModelId"],
        "executionSource": request["executionSource"],
        "answerCallId": request["modelCallId"],
    }
