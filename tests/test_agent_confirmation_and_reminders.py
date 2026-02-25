from __future__ import annotations

from datetime import datetime, timedelta, timezone

from agent.config import Settings
from agent.core import CognitiveAgent
from agent.types import Message


def _build_agent(tmp_path) -> CognitiveAgent:  # type: ignore[no-untyped-def]
    settings = Settings(database_url=f"sqlite:///{tmp_path}/test_agent_flow.db", openai_api_key="")
    return CognitiveAgent(settings=settings)


def test_pending_confirmation_can_be_cancelled(tmp_path) -> None:
    agent = _build_agent(tmp_path)

    first = agent.handle_message(Message(user_id="u1", text="quero transferir 100 reais"))
    assert "Confirma execução" in first

    snapshot = agent.memory.get_snapshot("u1")
    pending = snapshot.mid_term.get("pending_confirmation")
    assert isinstance(pending, dict)
    assert pending.get("text") == "quero transferir 100 reais"

    second = agent.handle_message(Message(user_id="u1", text="não"))
    assert "cancelada" in second.lower()

    snapshot_after = agent.memory.get_snapshot("u1")
    assert "pending_confirmation" not in snapshot_after.mid_term


def test_pending_confirmation_can_be_confirmed(tmp_path) -> None:
    agent = _build_agent(tmp_path)

    first = agent.handle_message(Message(user_id="u2", text="delete esse dado agora"))
    assert "Confirma execução" in first

    second = agent.handle_message(Message(user_id="u2", text="sim"))
    assert "Confirmação recebida" in second

    snapshot_after = agent.memory.get_snapshot("u2")
    assert "pending_confirmation" not in snapshot_after.mid_term


def test_reminders_schedule_list_and_cancel(tmp_path) -> None:
    agent = _build_agent(tmp_path)

    created = agent.handle_message(Message(user_id="u3", text="me lembre de beber água em 2 minutos"))
    assert "Lembrete #1 salvo" in created

    listed = agent.handle_message(Message(user_id="u3", text="listar lembretes"))
    assert "Lembretes:" in listed
    assert "1)" in listed

    cancelled = agent.handle_message(Message(user_id="u3", text="cancelar lembrete 1"))
    assert "cancelado" in cancelled.lower()


def test_due_reminder_is_injected_in_next_reply(tmp_path) -> None:
    agent = _build_agent(tmp_path)
    user_id = "u4"

    _ = agent.handle_message(Message(user_id=user_id, text="me lembre de tomar água em 2 minutos"))

    snapshot = agent.memory.get_snapshot(user_id)
    reminders = snapshot.mid_term.get("scheduled_reminders", [])
    assert isinstance(reminders, list)
    assert reminders
    reminders[0]["due_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    reminders[0]["delivered"] = False
    agent.memory.upsert_mid_term(user_id, "scheduled_reminders", reminders)

    reply = agent.handle_message(Message(user_id=user_id, text="oi"))
    assert "Lembrete: me lembre de tomar água" in reply
