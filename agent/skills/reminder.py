from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
from typing import Any

from agent.types import ActionResult


@dataclass(slots=True)
class ReminderSkill:
    name: str = "reminders"
    description: str = "Cria e lista lembretes simples"
    memory: object | None = None
    _store: dict[str, list[str]] = field(default_factory=dict)
    _memory_key: str = "scheduled_reminders"

    def _load_persistent(self, user_id: str) -> list[dict[str, Any]]:
        if self.memory is None:
            return []
        snapshot = self.memory.get_snapshot(user_id)
        raw = snapshot.mid_term.get(self._memory_key, [])
        if not isinstance(raw, list):
            return []
        out: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict):
                out.append(dict(item))
        return out

    def _save_persistent(self, user_id: str, reminders: list[dict[str, Any]]) -> None:
        if self.memory is None:
            return
        self.memory.upsert_mid_term(user_id, self._memory_key, reminders)

    def _load(self, user_id: str) -> list[dict[str, Any]]:
        if self.memory is None:
            simple = self._store.get(user_id, [])
            now = datetime.now(timezone.utc).isoformat()
            return [
                {
                    "id": idx + 1,
                    "text": text,
                    "created_at": now,
                    "due_at": None,
                    "delivered": False,
                }
                for idx, text in enumerate(simple)
            ]
        return self._load_persistent(user_id)

    def _save(self, user_id: str, reminders: list[dict[str, Any]]) -> None:
        if self.memory is None:
            self._store[user_id] = [str(item.get("text", "")) for item in reminders]
            return
        self._save_persistent(user_id, reminders)

    def _next_id(self, reminders: list[dict[str, Any]]) -> int:
        max_id = 0
        for item in reminders:
            value = item.get("id", 0)
            try:
                max_id = max(max_id, int(value))
            except (TypeError, ValueError):
                continue
        return max_id + 1

    def _parse_relative_due(self, text: str) -> datetime | None:
        lowered = text.lower()
        patterns = [
            r"(?:daqui a|em)\s+(\d+)\s*(minuto|minutos|min|hora|horas|h|dia|dias|d)",
            r"in\s+(\d+)\s*(minute|minutes|min|hour|hours|day|days)",
        ]
        for pattern in patterns:
            match = re.search(pattern, lowered, re.IGNORECASE)
            if not match:
                continue
            qty = int(match.group(1))
            unit = match.group(2).lower()
            if unit.startswith(("min",)):
                delta = timedelta(minutes=qty)
            elif unit.startswith(("hora", "h", "hour")):
                delta = timedelta(hours=qty)
            else:
                delta = timedelta(days=qty)
            return datetime.now(timezone.utc) + delta
        return None

    def _extract_text(self, text: str) -> str:
        cleaned = re.sub(
            r"(?:daqui a|em)\s+\d+\s*(?:minuto|minutos|min|hora|horas|h|dia|dias|d)",
            "",
            text,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            r"in\s+\d+\s*(?:minute|minutes|min|hour|hours|day|days)",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,:;-")
        return cleaned or text.strip()

    def collect_due_notifications(self, user_id: str) -> list[str]:
        reminders = self._load(user_id)
        if not reminders:
            return []
        now = datetime.now(timezone.utc)
        due_texts: list[str] = []
        changed = False

        for item in reminders:
            if item.get("delivered"):
                continue
            due_raw = str(item.get("due_at") or "").strip()
            if not due_raw:
                continue
            try:
                due_at = datetime.fromisoformat(due_raw)
            except ValueError:
                continue
            if due_at <= now:
                due_texts.append(str(item.get("text", "")).strip())
                item["delivered"] = True
                changed = True

        if changed:
            self._save(user_id, reminders)

        return [f"Lembrete: {text}" for text in due_texts if text]

    def execute(self, user_id: str, payload: dict) -> ActionResult:
        op = str(payload.get("op", "add")).strip().lower()
        text = str(payload.get("text", "")).strip()
        reminders = self._load(user_id)

        if op == "cancel":
            match = re.search(r"\b(\d+)\b", text)
            if not match:
                return ActionResult(ok=False, data={}, message="Informe o ID do lembrete para cancelar.")
            target_id = int(match.group(1))
            before = len(reminders)
            reminders = [item for item in reminders if int(item.get("id", 0) or 0) != target_id]
            if len(reminders) == before:
                return ActionResult(ok=False, data={}, message=f"Lembrete {target_id} não encontrado.")
            self._save(user_id, reminders)
            return ActionResult(ok=True, data={"id": target_id}, message=f"Lembrete {target_id} cancelado.")

        if op == "list":
            lines: list[str] = []
            for item in reminders:
                rid = int(item.get("id", 0) or 0)
                rtext = str(item.get("text", "")).strip()
                due_raw = str(item.get("due_at") or "").strip()
                if due_raw:
                    lines.append(f"{rid}) {rtext} (em {due_raw})")
                else:
                    lines.append(f"{rid}) {rtext} (sem horário)")
            return ActionResult(
                ok=True,
                data={"reminders": reminders},
                message="Sem lembretes." if not reminders else "Lembretes:\n" + "\n".join(lines),
            )

        if not text:
            return ActionResult(
                ok=False,
                data={},
                message="Informe o texto do lembrete.",
            )

        due_at = self._parse_relative_due(text)
        reminder = {
            "id": self._next_id(reminders),
            "text": self._extract_text(text),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "due_at": due_at.isoformat() if due_at else None,
            "delivered": False,
        }
        reminders.append(reminder)
        self._save(user_id, reminders)
        when = f" para {reminder['due_at']}" if reminder["due_at"] else ""
        return ActionResult(
            ok=True,
            data={"count": len(reminders), "id": reminder["id"], "due_at": reminder["due_at"]},
            message=f"Lembrete #{reminder['id']} salvo{when}: {reminder['text']}",
        )
