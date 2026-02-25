from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ModelProvider(Protocol):
    name: str

    def generate(self, prompt: str) -> str:
        ...


@dataclass(slots=True)
class StubProvider:
    name: str
    prefix: str

    def generate(self, prompt: str) -> str:
        return f"{self.prefix} {prompt[:220]}"


@dataclass(slots=True)
class LocalOllamaProvider:
    endpoint: str
    model_name: str
    timeout_sec: int = 20
    name: str = "local-ollama"

    def _fallback(self) -> str:
        return "Estou sem acesso ao modelo local neste momento. Tente novamente em instantes."

    def generate(self, prompt: str) -> str:
        payload = {
            "model": self.model_name,
            "prompt": prompt,
            "stream": False,
        }
        req = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=self.timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data.get("response", "").strip()
            if not text:
                return "[LOCAL] Modelo local não retornou conteúdo."
            return text
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
            return self._fallback()


@dataclass(slots=True)
class OpenAIResponsesProvider:
    api_key: str
    model_name: str
    base_url: str = "https://api.openai.com/v1/responses"
    timeout_sec: int = 30
    name: str = "openai-cloud"

    def _fallback(self) -> str:
        return "Estou sem acesso ao provedor cloud agora. Posso continuar com respostas locais."

    def generate(self, prompt: str) -> str:
        if not self.api_key:
            return self._fallback()

        payload = {
            "model": self.model_name,
            "input": prompt,
        }
        req = Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )

        try:
            with urlopen(req, timeout=self.timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
            return self._fallback()

        output_text = data.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text.strip()

        for item in data.get("output", []):
            if item.get("type") == "message":
                for content in item.get("content", []):
                    if content.get("type") == "output_text":
                        text = content.get("text", "").strip()
                        if text:
                            return text

        return "[CLOUD] Resposta vazia do provedor cloud."
