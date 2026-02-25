import hmac
from hashlib import sha256

from agent.adapters.whatsapp_cloud import WhatsAppCloudAdapter
from agent.config import Settings
from agent.core import CognitiveAgent


def _build_adapter(secret: str = "") -> WhatsAppCloudAdapter:
    settings = Settings.from_env()
    settings.whatsapp_app_secret = secret
    settings.whatsapp_access_token = ""
    settings.whatsapp_phone_number_id = ""
    return WhatsAppCloudAdapter(agent=CognitiveAgent(settings=settings), settings=settings)


def test_signature_valid_when_secret_configured() -> None:
    adapter = _build_adapter(secret="super-secret")
    raw = b'{"entry":[]}'
    signature = "sha256=" + hmac.new(b"super-secret", raw, sha256).hexdigest()
    assert adapter.verify_signature(raw, signature) is True


def test_signature_invalid_when_secret_configured() -> None:
    adapter = _build_adapter(secret="super-secret")
    raw = b'{"entry":[]}'
    assert adapter.verify_signature(raw, "sha256=deadbeef") is False


def test_signature_not_required_without_secret() -> None:
    adapter = _build_adapter(secret="")
    raw = b'{"entry":[]}'
    assert adapter.verify_signature(raw, None) is True


def test_webhook_payload_processes_text_messages() -> None:
    adapter = _build_adapter(secret="")
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "5511999999999",
                                    "id": "wamid.test",
                                    "type": "text",
                                    "text": {"body": "Oi"},
                                }
                            ],
                            "contacts": [{"profile": {"name": "Lucas"}}],
                        }
                    }
                ]
            }
        ]
    }

    responses = adapter.handle_webhook_payload(payload)
    assert len(responses) == 1
    assert responses[0]
