from __future__ import annotations

import hmac
import json
from hashlib import sha256
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from agent.config import Settings
from agent.core import CognitiveAgent
from agent.types import Message


@dataclass(slots=True)
class WhatsAppCloudAdapter:
    agent: CognitiveAgent
    settings: Settings

    def verify_token(self, token: str) -> bool:
        return bool(token) and token == self.settings.whatsapp_verify_token

    def verify_signature(self, raw_body: bytes, signature_header: str | None) -> bool:
        secret = self.settings.whatsapp_app_secret.strip()
        if not secret:
            return True
        if not signature_header:
            return False
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, sha256).hexdigest()
        return hmac.compare_digest(expected, signature_header.strip())

    def handle_webhook_payload(self, payload: dict) -> list[str]:
        responses: list[str] = []

        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                messages = value.get("messages", [])
                contacts = value.get("contacts", [])

                contact_name = ""
                if contacts:
                    contact_name = contacts[0].get("profile", {}).get("name", "")

                for msg in messages:
                    from_phone = msg.get("from")
                    msg_type = msg.get("type")
                    if msg_type != "text" or not from_phone:
                        continue

                    text = msg.get("text", {}).get("body", "").strip()
                    if not text:
                        continue

                    user_msg = Message(
                        user_id=from_phone,
                        text=text,
                        channel="whatsapp",
                        metadata={"contact_name": contact_name, "wa_message_id": msg.get("id")},
                    )
                    response = self.agent.handle_message(user_msg)
                    self.send_text_message(to_phone=from_phone, text=response)
                    responses.append(response)

        return responses

    def send_text_message(self, to_phone: str, text: str) -> bool:
        if not self.settings.whatsapp_access_token or not self.settings.whatsapp_phone_number_id:
            return False

        url = (
            f"https://graph.facebook.com/{self.settings.whatsapp_api_version}/"
            f"{self.settings.whatsapp_phone_number_id}/messages"
        )
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone,
            "type": "text",
            "text": {"body": text[:4096]},
        }

        req = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.settings.whatsapp_access_token}",
            },
            method="POST",
        )
        try:
            with urlopen(req, timeout=20):
                return True
        except (HTTPError, URLError, TimeoutError):
            return False
