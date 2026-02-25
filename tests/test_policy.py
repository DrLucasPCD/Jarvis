from agent.policy import PolicyEngine
from agent.types import DecisionType, Intent, IntentType, RiskLevel


def test_high_risk_requires_confirmation() -> None:
    policy = PolicyEngine()
    intent = Intent(type=IntentType.HIGH_RISK, confidence=0.9)
    decision = policy.decide("quero transferir 10 reais", intent)
    assert decision.type == DecisionType.ASK_CONFIRMATION
    assert decision.risk_level == RiskLevel.HIGH
    assert decision.requires_confirmation is True


def test_task_with_skill_executes() -> None:
    policy = PolicyEngine()
    intent = Intent(type=IntentType.TASK, confidence=0.8, required_skill="reminders")
    decision = policy.decide("crie um lembrete", intent)
    assert decision.type == DecisionType.EXECUTE_SKILL
    assert decision.risk_level == RiskLevel.MEDIUM
