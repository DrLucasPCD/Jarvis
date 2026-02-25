from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class IntentType(str, Enum):
    CHAT = "chat"
    TASK = "task"
    QUERY = "query"
    AUTOMATION = "automation"
    HIGH_RISK = "high_risk"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class DecisionType(str, Enum):
    RESPOND = "respond"
    EXECUTE_SKILL = "execute_skill"
    ASK_CONFIRMATION = "ask_confirmation"


@dataclass(slots=True)
class Message:
    user_id: str
    text: str
    channel: str = "whatsapp"
    metadata: dict[str, Any] = field(default_factory=dict)
    ts: datetime = field(default_factory=datetime.utcnow)


@dataclass(slots=True)
class Intent:
    type: IntentType
    confidence: float
    required_skill: str | None = None


@dataclass(slots=True)
class Decision:
    type: DecisionType
    reason: str
    risk_level: RiskLevel
    requires_confirmation: bool = False


@dataclass(slots=True)
class ActionRequest:
    skill_name: str
    payload: dict[str, Any]


@dataclass(slots=True)
class ActionResult:
    ok: bool
    data: dict[str, Any]
    message: str


@dataclass(slots=True)
class AuditRecord:
    user_id: str
    message: str
    intent: IntentType
    decision: DecisionType
    risk: RiskLevel
    model: str
    details: dict[str, Any] = field(default_factory=dict)
    ts: datetime = field(default_factory=datetime.utcnow)
