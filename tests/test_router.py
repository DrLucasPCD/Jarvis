from agent.config import Settings
from agent.router.model_router import default_router
from agent.types import Intent, IntentType, RiskLevel


def test_router_prefers_local_for_simple_chat() -> None:
    router = default_router(Settings())
    provider = router.pick(Intent(type=IntentType.CHAT, confidence=0.7), RiskLevel.LOW, "oi")
    assert provider.name == "local-ollama"


def test_router_prefers_cloud_for_high_risk() -> None:
    router = default_router(Settings())
    provider = router.pick(Intent(type=IntentType.QUERY, confidence=0.7), RiskLevel.HIGH, "quero pagar")
    assert provider.name == "openai-cloud"
