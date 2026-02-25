from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass

from agent.types import ActionResult


@dataclass(slots=True)
class DesktopControlSkill:
    name: str = "desktop_control"
    description: str = "Abre apps e abas no macOS para execução local assistida."
    enabled: bool = True

    def execute(self, user_id: str, payload: dict) -> ActionResult:
        if not self.enabled:
            return ActionResult(
                ok=False,
                data={},
                message="Controle local está desativado no momento.",
            )

        if sys.platform != "darwin":
            return ActionResult(
                ok=False,
                data={},
                message="Esta skill só funciona no macOS.",
            )

        text = str(payload.get("text", "")).strip()
        if not text:
            return ActionResult(ok=False, data={}, message="Comando vazio.")

        lowered = text.lower()
        if self._contains_blocked_terms(lowered):
            return ActionResult(
                ok=False,
                data={},
                message="Esse tipo de comando não é permitido por segurança.",
            )

        url = self._extract_url(text)
        if self._wants_safari_tab(lowered):
            ok, detail = self._open_safari_tab(url)
            return ActionResult(ok=ok, data={"action": "open_safari_tab", "url": url}, message=detail)

        if self._wants_open_safari(lowered):
            ok, detail = self._open_app("Safari")
            return ActionResult(ok=ok, data={"action": "open_app", "app": "Safari"}, message=detail)

        app = self._extract_app_name(text)
        if app:
            ok, detail = self._open_app(app)
            return ActionResult(ok=ok, data={"action": "open_app", "app": app}, message=detail)

        if url:
            ok, detail = self._open_safari_tab(url)
            return ActionResult(ok=ok, data={"action": "open_safari_tab", "url": url}, message=detail)

        return ActionResult(
            ok=False,
            data={},
            message=(
                "Não entendi o comando local. Exemplos: "
                "'abra o Safari', 'abra uma aba no Safari', "
                "'abra uma aba no Safari com https://openai.com'."
            ),
        )

    def _contains_blocked_terms(self, text: str) -> bool:
        blocked = (
            "apagar",
            "deletar",
            "delete",
            "formatar",
            "rm -rf",
            "shutdown",
            "reiniciar",
            "terminal",
        )
        return any(term in text for term in blocked)

    def _wants_safari_tab(self, text: str) -> bool:
        safari_tokens = ("safari",)
        tab_tokens = ("aba", "tab", "nova aba", "novo tab")
        open_tokens = ("abra", "abre", "abrir", "open")
        return any(s in text for s in safari_tokens) and any(t in text for t in tab_tokens) and any(
            o in text for o in open_tokens
        )

    def _wants_open_safari(self, text: str) -> bool:
        return "safari" in text and any(t in text for t in ("abra", "abre", "abrir", "open"))

    def _extract_app_name(self, text: str) -> str | None:
        patterns = [
            r"(?:abra|abre|abrir|open)\s+(?:o|a)?\s*aplicativo\s+([a-zA-Z0-9 ._-]+)",
            r"(?:abra|abre|abrir|open)\s+(?:o|a)?\s*app\s+([a-zA-Z0-9 ._-]+)",
        ]
        for pat in patterns:
            match = re.search(pat, text, re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                if name:
                    return name
        return None

    def _extract_url(self, text: str) -> str | None:
        direct = re.search(r"(https?://[^\s]+)", text, re.IGNORECASE)
        if direct:
            return direct.group(1)

        domain = re.search(r"\b([a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+)\b", text)
        if not domain:
            return None
        value = domain.group(1).lower()
        if value.endswith(".json") or value.endswith(".py"):
            return None
        return f"https://{value}"

    def _open_app(self, app_name: str) -> tuple[bool, str]:
        ok, err = self._run(["open", "-a", app_name])
        if ok:
            return True, f"Abrindo {app_name}."
        return False, self._format_os_error(f"Não foi possível abrir {app_name}.", err)

    def _open_safari_tab(self, url: str | None) -> tuple[bool, str]:
        target = url or "about:blank"
        script = (
            'on run argv\n'
            '  set targetUrl to item 1 of argv\n'
            '  tell application "Safari"\n'
            "    activate\n"
            "    if (count of windows) is 0 then make new document\n"
            "    tell window 1\n"
            "      set current tab to (make new tab with properties {URL:targetUrl})\n"
            "    end tell\n"
            "  end tell\n"
            "end run"
        )
        ok, err = self._run(["osascript", "-e", script, target])
        if ok:
            return True, f"Aba aberta no Safari: {target}"
        return False, self._format_os_error("Falha ao abrir aba no Safari.", err)

    def _run(self, cmd: list[str]) -> tuple[bool, str]:
        try:
            subprocess.run(
                cmd,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=15,
            )
            return True, ""
        except subprocess.TimeoutExpired:
            return False, "Tempo limite excedido ao executar comando local."
        except FileNotFoundError as exc:
            return False, str(exc)
        except subprocess.CalledProcessError as exc:
            return False, (exc.stderr or exc.stdout or str(exc)).strip()

    def _format_os_error(self, prefix: str, err: str) -> str:
        lowered = err.lower()
        if "not authorized" in lowered or "not permitted" in lowered:
            return (
                f"{prefix} Permita automação do app em Ajustes > Privacidade e Segurança > Automação. "
                f"Detalhe: {err}"
            )
        return f"{prefix} Detalhe: {err}" if err else prefix
