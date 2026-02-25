from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from agent.types import ActionResult


class Skill(Protocol):
    name: str
    description: str

    def execute(self, user_id: str, payload: dict) -> ActionResult:
        ...


@dataclass(slots=True)
class SkillRegistry:
    _skills: dict[str, Skill] = field(default_factory=dict)

    def register(self, skill: Skill) -> None:
        self._skills[skill.name] = skill

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def list_skills(self) -> list[str]:
        return sorted(self._skills.keys())
