from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from agent.adapters.whatsapp_cloud import WhatsAppCloudAdapter


class _WebhookHandler(BaseHTTPRequestHandler):
    adapter: WhatsAppCloudAdapter

    def _send_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/webhook":
            self._send_json(404, {"error": "not_found"})
            return

        query = parse_qs(parsed.query)
        mode = query.get("hub.mode", [""])[0]
        verify_token = query.get("hub.verify_token", [""])[0]
        challenge = query.get("hub.challenge", [""])[0]

        if mode == "subscribe" and self.adapter.verify_token(verify_token):
            raw = challenge.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        self._send_json(403, {"error": "verification_failed"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/webhook":
            self._send_json(404, {"error": "not_found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        signature = self.headers.get("X-Hub-Signature-256")
        if not self.adapter.verify_signature(raw, signature):
            self._send_json(401, {"error": "invalid_signature"})
            return

        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json(400, {"error": "invalid_json"})
            return

        self.adapter.handle_webhook_payload(payload)
        self._send_json(200, {"status": "ok"})

    def log_message(self, format: str, *args) -> None:
        return


def run_whatsapp_webhook_server(adapter: WhatsAppCloudAdapter, host: str, port: int) -> None:
    handler = type("WebhookHandler", (_WebhookHandler,), {})
    handler.adapter = adapter

    server = HTTPServer((host, port), handler)
    print(f"WhatsApp webhook escutando em http://{host}:{port}/webhook")
    server.serve_forever()
