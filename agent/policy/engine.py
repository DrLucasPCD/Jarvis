from __future__ import annotations

from dataclasses import dataclass

from agent.types import Decision, DecisionType, Intent, IntentType, RiskLevel


@dataclass(slots=True)
class PolicyEngine:
    """Applies hard rules for autonomy and confirmation."""

    confirmation_keywords: tuple[str, ...] = (
        "pagar",
        "transferir",
        "bank",
        "payment",
        "delete",
        "apagar",
    )

    def classify_risk(self, text: str, intent: Intent) -> RiskLevel:
        lowered = text.lower()
        if intent.type == IntentType.HIGH_RISK:
            return RiskLevel.HIGH
        if any(word in lowered for word in self.confirmation_keywords):
            return RiskLevel.HIGH
        if intent.type in {IntentType.AUTOMATION, IntentType.TASK}:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    def decide(self, text: str, intent: Intent) -> Decision:
        risk = self.classify_risk(text, intent)

        if risk == RiskLevel.HIGH:
            return Decision(
                type=DecisionType.ASK_CONFIRMATION,
                reason="Ação sensível detectada",
                risk_level=risk,
                requires_confirmation=True,
            )

        if intent.required_skill:
            return Decision(
                type=DecisionType.EXECUTE_SKILL,
                reason=f"Skill {intent.required_skill} selecionada",
                risk_level=risk,
                requires_confirmation=False,
            )

        return Decision(
            type=DecisionType.RESPOND,
            reason="Resposta direta suficiente",
            risk_level=risk,
            requires_confirmation=False,
        )
