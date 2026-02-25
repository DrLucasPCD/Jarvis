from __future__ import annotations

from dataclasses import dataclass

from agent.core import CognitiveAgent
from agent.types import Message


@dataclass(slots=True)
class WhatsAppSimulator:
    agent: CognitiveAgent

    def receive(self, user_id: str, text: str) -> str:
        msg = Message(user_id=user_id, text=text, channel="whatsapp")
        return self.agent.handle_message(msg)
