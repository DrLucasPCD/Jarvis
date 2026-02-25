from __future__ import annotations

import subprocess

from agent.config import Settings
from agent.core import CognitiveAgent
from agent.types import Message


def test_agent_executes_desktop_skill_for_open_safari(tmp_path, monkeypatch) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path}/test_agent.db")
    agent = CognitiveAgent(settings=settings)

    def _fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr("agent.skills.desktop_control.sys.platform", "darwin")
    monkeypatch.setattr("agent.skills.desktop_control.subprocess.run", _fake_run)

    reply = agent.handle_message(Message(user_id="u1", text="abra uma aba no safari"))
    assert "Aba aberta no Safari" in reply


def test_agent_returns_capabilities_for_capability_question(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path}/test_agent2.db")
    agent = CognitiveAgent(settings=settings)
    reply = agent.handle_message(Message(user_id="u1", text="O que você consegue fazer por mim?"))
    assert "Consigo executar ações locais" in reply
