"""Reusable real local HTTP/SSE provider test fixture."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from wenyi_core.llm.configuration import LLMConfig
from wenyi_core.llm.router import RoutedLLMClient

from .model_fixtures import routes_for

SECRET = "fake-local-http-key-not-real"


class ProviderHTTPServer:
    """Threaded raw HTTP server; behaviors write real HTTP/SSE bytes."""

    def __init__(self, behavior: Callable[[BaseHTTPRequestHandler, dict], None]) -> None:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length)
                body = json.loads(raw.decode("utf-8")) if raw else {}
                owner.requests.append({"path": self.path, "body": body})
                with owner.lock:
                    owner.active += 1
                    owner.max_active = max(owner.max_active, owner.active)
                try:
                    owner.behavior(self, body)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
                finally:
                    with owner.lock:
                        owner.active -= 1

        self.behavior = behavior
        self.requests: list[dict[str, Any]] = []
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.httpd.owner = self  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/v1"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)

    def __enter__(self) -> ProviderHTTPServer:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


def chunk(
    content: str | None = None,
    *,
    reasoning: str | None = None,
    finish_reason: str | None = None,
) -> dict[str, Any]:
    delta: dict[str, Any] = {}
    if content is not None:
        delta["content"] = content
    if reasoning is not None:
        delta["reasoning_content"] = reasoning
    return {
        "id": "chatcmpl-http",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "demo",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
        "usage": None,
    }


def usage_chunk(prompt: int = 10, completion: int = 5) -> dict[str, Any]:
    return {
        "id": "chatcmpl-http",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "demo",
        "choices": [],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
        },
    }


def event(value: dict[str, Any]) -> bytes:
    return b"data: " + json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n\n"


DONE = b"data: [DONE]\n\n"


def json_response(
    handler: BaseHTTPRequestHandler, payload: dict[str, Any], status: int = 200
) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
    handler.wfile.flush()


def error_response(
    handler: BaseHTTPRequestHandler,
    status: int,
    message: str = "error",
    *,
    code: str | None = None,
    headers: dict[str, str] | None = None,
) -> None:
    payload = {"error": {"message": message, "type": "server_error", "code": code or "error"}}
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    for key, value in (headers or {}).items():
        handler.send_header(key, value)
    handler.end_headers()
    handler.wfile.write(body)
    handler.wfile.flush()


def completion(content: str = "Hello", *, finish_reason: str = "stop") -> dict[str, Any]:
    return {
        "id": "chatcmpl-http",
        "object": "chat.completion",
        "created": 1,
        "model": "demo",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish_reason,
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def start_sse(handler: BaseHTTPRequestHandler) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.end_headers()
    handler.wfile.flush()


def write_raw(handler: BaseHTTPRequestHandler, data: bytes) -> None:
    handler.wfile.write(data)
    handler.wfile.flush()


def make_client(
    base_url: str,
    *,
    policy: dict[str, Any] | None = None,
    max_retries: int | None = None,
    stream: bool | None = None,
) -> RoutedLLMClient:
    provider: dict[str, Any] = {
        "kind": "openai-compatible",
        "base_url": base_url,
    }
    if max_retries is not None:
        provider["max_retries"] = max_retries
    if stream is not None:
        provider["stream"] = stream
    raw: dict[str, Any] = {
        "providers": {"local": provider},
        "models": {"local/demo": {}},
        "routes": routes_for("local/demo"),
    }
    if policy is not None:
        raw["request_policy"] = policy
    return RoutedLLMClient(LLMConfig.model_validate(raw), credentials={"local": SECRET})


def collect_events(client: RoutedLLMClient) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    def sink(event: str, **data: Any) -> None:
        events.append({"event": event, **data})

    client.set_event_sink(sink)
    return events


def wait_for_trace(events: list[dict[str, Any]]) -> dict[str, Any]:
    trace = next(row for row in events if row["event"] == "llm_request_trace")
    assert SECRET not in json.dumps(trace, ensure_ascii=False)
    return trace
