"""A JSON-RPC proxy that misbehaves on request.

The watcher talks to it over real HTTP, so timeouts, dropped connections and
status codes go through the same client code as in production.
"""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

KINDS = (
    "http_429",  # rate limited
    "http_500",  # node error
    "rpc_error",  # HTTP 200 carrying a JSON-RPC error
    "disconnect",  # connection dropped without a response
    "timeout",  # no answer before the client gives up
    "garbage",  # HTTP 200 that is not JSON
    "stale_head",  # eth_blockNumber answers from the past
    "null_block",  # eth_getBlockByNumber says the block does not exist
)

# Bypass any system proxy: the upstream node is always on this machine.
_upstream = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@dataclass
class Fault:
    kind: str
    method: str | None
    remaining: int | None


class FaultProxy:
    def __init__(self, upstream_url: str, *, delay: float = 1.5, stale_by: int = 5) -> None:
        self.upstream_url = upstream_url
        self.delay = delay
        self.stale_by = stale_by
        self.triggered: list[tuple[str, str]] = []
        """Every fault that actually fired, as `(kind, method)`."""
        self._faults: list[Fault] = []
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for(self))
        self._server.daemon_threads = True
        self._server.block_on_close = False
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"

    def inject(self, kind: str, method: str | None = None, times: int | None = 1) -> None:
        """Fail the next `times` calls to `method`. `None` means any method, or forever."""
        if kind not in KINDS:
            raise ValueError(f"unknown fault {kind!r}")
        with self._lock:
            self._faults.append(Fault(kind, method, times))

    def clear(self) -> None:
        with self._lock:
            self._faults.clear()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def take(self, method: str) -> str | None:
        with self._lock:
            for fault in self._faults:
                if fault.method not in (None, method) or fault.remaining == 0:
                    continue
                if fault.remaining is not None:
                    fault.remaining -= 1
                self.triggered.append((fault.kind, method))
                return fault.kind
        return None

    def forward(self, body: bytes) -> bytes:
        request = urllib.request.Request(
            self.upstream_url, data=body, headers={"Content-Type": "application/json"}
        )
        with _upstream.open(request, timeout=30) as response:
            return bytes(response.read())


def _handler_for(proxy: FaultProxy) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            request: dict[str, Any] = json.loads(body)
            kind = proxy.take(request["method"])

            match kind:
                case "http_429" | "http_500":
                    self._reply(int(kind.removeprefix("http_")), b"{}")
                case "rpc_error":
                    self._reply_json(request, error={"code": -32000, "message": "injected"})
                case "disconnect":
                    self._drop()
                case "timeout":
                    time.sleep(proxy.delay)
                    self._drop()
                case "garbage":
                    self._reply(200, b"<html>502 Bad Gateway</html>")
                case "null_block":
                    self._reply_json(request, result=None)
                case "stale_head":
                    answer = json.loads(proxy.forward(body))
                    head = max(int(answer["result"], 16) - proxy.stale_by, 0)
                    self._reply_json(request, result=hex(head))
                case _:
                    self._reply(200, proxy.forward(body))

        def _reply_json(self, request: dict[str, Any], **payload: Any) -> None:
            answer = {"jsonrpc": "2.0", "id": request["id"], **payload}
            self._reply(200, json.dumps(answer).encode())

        def _reply(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _drop(self) -> None:
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)

        def log_message(self, format: str, *args: Any) -> None:
            pass  # keep test output clean

    return Handler
