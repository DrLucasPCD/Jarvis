from __future__ import annotations

import subprocess

from agent.skills.desktop_control import DesktopControlSkill


def test_desktop_skill_opens_safari_tab(monkeypatch) -> None:
    calls: list[list[str]] = []

    def _fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr("agent.skills.desktop_control.sys.platform", "darwin")
    monkeypatch.setattr("agent.skills.desktop_control.subprocess.run", _fake_run)

    skill = DesktopControlSkill(enabled=True)
    result = skill.execute("u1", {"text": "abra uma aba no Safari com https://openai.com"})

    assert result.ok is True
    assert "Aba aberta no Safari" in result.message
    assert calls
    assert calls[0][0] == "osascript"


def test_desktop_skill_blocks_unsafe_text(monkeypatch) -> None:
    monkeypatch.setattr("agent.skills.desktop_control.sys.platform", "darwin")
    skill = DesktopControlSkill(enabled=True)
    result = skill.execute("u1", {"text": "abra o terminal e delete tudo"})
    assert result.ok is False
    assert "não é permitido" in result.message.lower()
