from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

from agent.core import CognitiveAgent
from agent.types import Message


class _BridgeHandler(BaseHTTPRequestHandler):
    agent: CognitiveAgent
    bridge_token: str

    def _send_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/bridge/message":
            self._send_json(404, {"error": "not_found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json(400, {"error": "invalid_json"})
            return

        if self.bridge_token and payload.get("token") != self.bridge_token:
            self._send_json(401, {"error": "invalid_token"})
            return

        user_id = str(payload.get("user_id", "")).strip()
        text = str(payload.get("text", "")).strip()
        if not user_id or not text:
            self._send_json(400, {"error": "missing_user_or_text"})
            return

        msg = Message(
            user_id=user_id,
            text=text,
            channel="whatsapp_qr",
            metadata=payload.get("metadata", {}),
        )
        response = self.agent.handle_message(msg)
        self._send_json(200, {"response": response})

    def log_message(self, format: str, *args) -> None:
        return


def run_bridge_server(agent: CognitiveAgent, host: str, port: int, bridge_token: str) -> None:
    handler = type("BridgeHandler", (_BridgeHandler,), {})
    handler.agent = agent
    handler.bridge_token = bridge_token

    server = HTTPServer((host, port), handler)
    print(f"Bridge server em http://{host}:{port} (POST /bridge/message)")
    server.serve_forever()
