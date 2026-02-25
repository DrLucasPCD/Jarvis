from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from agent.config import Settings
from agent.memory import create_memory_store
from agent.policy import PolicyEngine
from agent.router.model_router import ModelRouter, default_router
from agent.skills import DesktopControlSkill, ReminderSkill, SkillRegistry
from agent.types import AuditRecord, DecisionType, Intent, IntentType, Message


@dataclass(slots=True)
class CognitiveAgent:
    settings: Settings = field(default_factory=Settings.from_env)
    memory: object | None = None
    policy: PolicyEngine = field(default_factory=PolicyEngine)
    skills: SkillRegistry = field(default_factory=SkillRegistry)
    router: ModelRouter = field(init=False)
    audit_log: list[AuditRecord] = field(default_factory=list)
    pending_confirmation_ttl_minutes: int = 30

    def __post_init__(self) -> None:
        if self.memory is None:
            self.memory = create_memory_store(self.settings)
        self.router = default_router(self.settings)
        self.skills.register(ReminderSkill(memory=self.memory))
        self.skills.register(DesktopControlSkill(enabled=self.settings.desktop_actions_enabled.lower() == "true"))

    def infer_intent(self, text: str) -> Intent:
        lowered = text.lower()
        if any(k in lowered for k in ("pagar", "transferir", "payment", "delete")):
            return Intent(type=IntentType.HIGH_RISK, confidence=0.9)
        if self._is_desktop_action_command(lowered):
            return Intent(type=IntentType.TASK, confidence=0.86, required_skill="desktop_control")
        if any(k in lowered for k in ("lembrete", "remind", "agenda")):
            return Intent(type=IntentType.TASK, confidence=0.8, required_skill="reminders")
        if "automat" in lowered:
            return Intent(type=IntentType.AUTOMATION, confidence=0.75)
        if "?" in lowered:
            return Intent(type=IntentType.QUERY, confidence=0.7)
        return Intent(type=IntentType.CHAT, confidence=0.65)

    def _is_desktop_action_command(self, lowered: str) -> bool:
        # Avoid executing on capability questions like "você consegue abrir...?"
        if ("consegue" in lowered or "pode" in lowered) and "?" in lowered:
            return False
        verbs = ("abra", "abre", "abrir", "open", "inicie", "iniciar", "lance", "launch")
        targets = ("safari", "app", "aplicativo", "aba", "tab", "site", "url", "chrome", "firefox")
        return any(v in lowered for v in verbs) and any(t in lowered for t in targets)

    def _capabilities_response(self) -> str:
        return (
            "Consigo executar ações locais no seu Mac (com segurança), por exemplo:\n"
            "- abrir o Safari\n"
            "- abrir uma aba no Safari\n"
            "- abrir uma aba com URL específica\n"
            "- abrir um aplicativo pelo nome\n\n"
            "Exemplos de comando: 'abra o Safari' ou 'abra uma aba no Safari com https://openai.com'."
        )

    def _maybe_canned_response(self, text: str) -> str | None:
        lowered = text.lower()
        if any(
            phrase in lowered
            for phrase in (
                "o que você consegue fazer",
                "o que voce consegue fazer",
                "o que você faz",
                "quais comandos",
                "quais ações",
            )
        ):
            return self._capabilities_response()
        if ("consegue abrir" in lowered or "pode abrir" in lowered) and "safari" in lowered:
            return "Sim. Se quiser executar agora, envie: 'abra uma aba no Safari'."
        return None

    def _build_prompt(self, msg: Message) -> str:
        mem = self.memory.get_snapshot(msg.user_id)
        prefs = mem.mid_term.get("preferences", {})
        goals = mem.long_term.get("goals", [])
        short_recent = [item.get("text", "") for item in mem.short_term[-6:] if isinstance(item, dict)]
        return (
            f"Usuário: {msg.user_id}\n"
            f"Mensagem: {msg.text}\n"
            f"Histórico recente: {short_recent}\n"
            f"Preferências: {prefs}\n"
            f"Objetivos: {goals}\n"
            "Responda de forma direta e útil."
        )

    def _classify_confirmation_reply(self, text: str) -> str | None:
        lowered = text.lower().strip()
        compact = lowered.replace("!", "").replace(".", "").strip()
        cancel_terms = {
            "não",
            "nao",
            "cancelar",
            "cancela",
            "cancelado",
            "pare",
            "parar",
            "stop",
            "deixa",
            "deixa pra la",
        }
        confirm_terms = {
            "sim",
            "s",
            "ok",
            "confirmo",
            "confirmar",
            "confirma",
            "pode executar",
            "prosseguir",
            "continue",
        }
        if compact in cancel_terms or any(term in compact for term in ("cancel", "não ", "nao ")):
            return "cancel"
        if compact in confirm_terms or any(term in compact for term in ("confirm", "pode executar", "prosseguir")):
            return "confirm"
        return None

    def _clear_pending_confirmation(self, user_id: str) -> None:
        if hasattr(self.memory, "delete_mid_term"):
            self.memory.delete_mid_term(user_id, "pending_confirmation")
            return
        self.memory.upsert_mid_term(user_id, "pending_confirmation", None)

    def _set_pending_confirmation(self, user_id: str, text: str, intent: Intent, decision_reason: str) -> None:
        payload = {
            "text": text,
            "required_skill": intent.required_skill,
            "intent_type": intent.type.value,
            "created_at": datetime.utcnow().isoformat(),
            "reason": decision_reason,
        }
        self.memory.upsert_mid_term(user_id, "pending_confirmation", payload)

    def _get_pending_confirmation(self, user_id: str) -> dict | None:
        snapshot = self.memory.get_snapshot(user_id)
        pending = snapshot.mid_term.get("pending_confirmation")
        if not isinstance(pending, dict):
            return None
        text = str(pending.get("text", "")).strip()
        created_at_raw = str(pending.get("created_at", "")).strip()
        if not text or not created_at_raw:
            return None
        try:
            created_at = datetime.fromisoformat(created_at_raw)
        except ValueError:
            self._clear_pending_confirmation(user_id)
            return None
        if datetime.utcnow() - created_at > timedelta(minutes=self.pending_confirmation_ttl_minutes):
            self._clear_pending_confirmation(user_id)
            return None
        return pending

    def _execute_confirmed_pending(self, user_id: str, pending: dict, metadata: dict | None) -> str:
        skill_name = str(pending.get("required_skill") or "").strip()
        original_text = str(pending.get("text") or "").strip()
        if skill_name:
            skill = self.skills.get(skill_name)
            if not skill:
                return f"Confirmação recebida, mas a skill '{skill_name}' não está disponível."
            op = self._pick_skill_operation(original_text)
            result = skill.execute(user_id, {"op": op, "text": original_text, "metadata": metadata or {}})
            self.memory.upsert_mid_term(user_id, "last_skill", skill_name)
            return result.message

        return (
            "Confirmação recebida. Esta versão ainda não executa automaticamente esse tipo de ação sensível. "
            "Posso ajudar com um passo a passo seguro."
        )

    def _finalize_turn(
        self,
        msg: Message,
        intent: Intent,
        decision_type: DecisionType,
        risk,
        model_used: str,
        response: str,
        reason: str,
    ) -> str:
        self.memory.add_short_term(
            msg.user_id,
            {"type": "agent_response", "text": response, "model": model_used},
        )

        self.audit_log.append(
            AuditRecord(
                user_id=msg.user_id,
                message=msg.text,
                intent=intent.type,
                decision=decision_type,
                risk=risk,
                model=model_used,
                details={
                    "reason": reason,
                    "skill": intent.required_skill,
                    "confidence": intent.confidence,
                },
            )
        )
        self.memory.append_audit(self.audit_log[-1])
        return response

    def _pick_skill_operation(self, text: str) -> str:
        lowered = text.lower()
        if any(k in lowered for k in ("cancelar", "cancela", "remover", "remove", "apagar")):
            return "cancel"
        if any(k in lowered for k in ("listar", "list", "ver", "mostrar")):
            return "list"
        return "add"

    def _consume_due_reminders(self, user_id: str) -> list[str]:
        reminder_skill = self.skills.get("reminders")
        if reminder_skill is None or not hasattr(reminder_skill, "collect_due_notifications"):
            return []
        notifications = reminder_skill.collect_due_notifications(user_id)
        if not isinstance(notifications, list):
            return []
        return [str(item).strip() for item in notifications if str(item).strip()]

    def handle_message(self, msg: Message) -> str:
        pending = self._get_pending_confirmation(msg.user_id)
        confirmation_reply = self._classify_confirmation_reply(msg.text) if pending else None

        intent = self.infer_intent(msg.text)
        decision = self.policy.decide(msg.text, intent)
        provider = self.router.pick(intent, decision.risk_level, msg.text)
        model_used = provider.name

        self.memory.add_short_term(
            msg.user_id,
            {"type": "user_message", "text": msg.text, "intent": intent.type.value},
        )

        if pending and confirmation_reply == "cancel":
            self._clear_pending_confirmation(msg.user_id)
            response = "Entendido. A ação pendente foi cancelada."
            due_notifications = self._consume_due_reminders(msg.user_id)
            if due_notifications:
                response = "\n".join(due_notifications + [response])
            return self._finalize_turn(
                msg=msg,
                intent=intent,
                decision_type=DecisionType.RESPOND,
                risk=decision.risk_level,
                model_used="agent-core",
                response=response,
                reason="Ação pendente cancelada pelo usuário",
            )

        if pending and confirmation_reply == "confirm":
            response = self._execute_confirmed_pending(msg.user_id, pending, msg.metadata)
            self._clear_pending_confirmation(msg.user_id)
            due_notifications = self._consume_due_reminders(msg.user_id)
            if due_notifications:
                response = "\n".join(due_notifications + [response])
            return self._finalize_turn(
                msg=msg,
                intent=intent,
                decision_type=DecisionType.EXECUTE_SKILL,
                risk=decision.risk_level,
                model_used="agent-core",
                response=response,
                reason="Ação pendente confirmada pelo usuário",
            )

        if decision.type == DecisionType.ASK_CONFIRMATION:
            self._set_pending_confirmation(msg.user_id, msg.text, intent, decision.reason)
            response = "Ação sensível detectada. Confirma execução?"
        elif decision.type == DecisionType.EXECUTE_SKILL and intent.required_skill:
            skill = self.skills.get(intent.required_skill)
            if not skill:
                response = f"Skill '{intent.required_skill}' não está disponível."
            else:
                op = self._pick_skill_operation(msg.text)
                result = skill.execute(msg.user_id, {"op": op, "text": msg.text, "metadata": msg.metadata})
                response = result.message
                self.memory.upsert_mid_term(msg.user_id, "last_skill", intent.required_skill)
                model_used = "agent-core"
        else:
            canned = self._maybe_canned_response(msg.text)
            if canned is not None:
                response = canned
                model_used = "agent-core"
            else:
                prompt = self._build_prompt(msg)
                response = provider.generate(prompt)

        due_notifications = self._consume_due_reminders(msg.user_id)
        if due_notifications:
            response = "\n".join(due_notifications + [response])

        return self._finalize_turn(
            msg=msg,
            intent=intent,
            decision_type=decision.type,
            risk=decision.risk_level,
            model_used=model_used,
            response=response,
            reason=decision.reason,
        )
