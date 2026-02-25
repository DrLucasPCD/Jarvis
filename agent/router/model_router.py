from __future__ import annotations

from dataclasses import dataclass

from agent.config import Settings
from agent.ollama import list_ollama_models, pick_llama_model
from agent.router.providers import LocalOllamaProvider, ModelProvider, OpenAIResponsesProvider
from agent.types import Intent, IntentType, RiskLevel


@dataclass(slots=True)
class ModelRouter:
    local: ModelProvider
    cloud: ModelProvider

    def pick(self, intent: Intent, risk: RiskLevel, text: str) -> ModelProvider:
        complex_signal = len(text) > 280 or "estratég" in text.lower() or "complex" in text.lower()
        if risk == RiskLevel.HIGH:
            return self.cloud
        if intent.type in {IntentType.CHAT, IntentType.QUERY} and not complex_signal:
            return self.local
        if intent.type in {IntentType.AUTOMATION, IntentType.TASK} and not complex_signal:
            return self.local
        return self.cloud


def default_router(settings: Settings) -> ModelRouter:
    installed = list_ollama_models(settings.local_model_endpoint, timeout_sec=min(settings.local_model_timeout_sec, 5))
    local_model = pick_llama_model(installed, settings.local_model_name)

    return ModelRouter(
        local=LocalOllamaProvider(
            endpoint=settings.local_model_endpoint,
            model_name=local_model,
            timeout_sec=settings.local_model_timeout_sec,
        ),
        cloud=OpenAIResponsesProvider(
            api_key=settings.openai_api_key,
            model_name=settings.openai_model,
            base_url=settings.openai_base_url,
        ),
    )
