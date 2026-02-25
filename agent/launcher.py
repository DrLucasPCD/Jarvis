from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from agent.config import Settings


@dataclass(slots=True)
class RuntimeManager:
    project_root: Path = field(default_factory=lambda: Path(__file__).resolve().parents[1])
    bridge_proc: subprocess.Popen[str] | None = None
    node_proc: subprocess.Popen[str] | None = None
    logs: deque[str] = field(default_factory=lambda: deque(maxlen=400))
    _lock: threading.RLock = field(default_factory=threading.RLock)
    _deps_lock: threading.RLock = field(default_factory=threading.RLock)
    npm_exec: str | None = None
    node_exec: str | None = None
    chrome_exec: str | None = None
    _deps_verified_at: float = 0.0

    def __post_init__(self) -> None:
        self.npm_exec = self._resolve_exec(
            "npm",
            [
                "/Users/drlucas/.nvm/versions/node/v22.22.0/bin/npm",
                "/opt/homebrew/bin/npm",
                "/usr/local/bin/npm",
                "/usr/bin/npm",
            ],
        )
        self.node_exec = self._resolve_exec(
            "node",
            [
                "/Users/drlucas/.nvm/versions/node/v22.22.0/bin/node",
                "/opt/homebrew/bin/node",
                "/usr/local/bin/node",
                "/usr/bin/node",
            ],
        )
        self.chrome_exec = self._resolve_existing_path(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            ]
        )

    def _resolve_exec(self, name: str, fallbacks: list[str]) -> str | None:
        for p in fallbacks:
            if Path(p).exists():
                return p
        found = shutil.which(name)
        if found:
            return found
        return None

    def _resolve_existing_path(self, candidates: list[str]) -> str | None:
        for p in candidates:
            if Path(p).exists():
                return p
        return None

    def _append_log(self, line: str) -> None:
        with self._lock:
            self.logs.append(line.rstrip())

    def add_log(self, line: str) -> None:
        self._append_log(line)

    def _pump_logs(self, proc: subprocess.Popen[str], name: str) -> None:
        if proc.stdout is None:
            return
        for line in proc.stdout:
            self._append_log(f"[{name}] {line.rstrip()}")

    def _spawn(self, name: str, cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen[str]:
        self._append_log(f"Iniciando {name}: {' '.join(cmd)}")
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        t = threading.Thread(target=self._pump_logs, args=(proc, name), daemon=True)
        t.start()
        return proc

    def install_node_deps(self) -> tuple[bool, str]:
        bridge_dir = self.project_root / "bridge" / "wa_qr_bridge"
        if not self.npm_exec:
            return False, "npm não encontrado (nem no PATH nem em /opt/homebrew/bin)."
        with self._deps_lock:
            node_modules_dir = bridge_dir / "node_modules"
            cleaned_duplicates = 0
            if node_modules_dir.exists():
                for candidate in node_modules_dir.glob("* 2"):
                    if candidate.is_dir():
                        try:
                            shutil.rmtree(candidate)
                            cleaned_duplicates += 1
                        except Exception:
                            pass
            if cleaned_duplicates:
                self._append_log(
                    f"[npm] Limpeza preventiva: removidas {cleaned_duplicates} pasta(s) duplicada(s) com sufixo ' 2'."
                )

            if self._node_modules_is_incomplete(node_modules_dir):
                try:
                    shutil.rmtree(node_modules_dir)
                    self._append_log("[npm] node_modules incompleto detectado; removendo para reinstalar corretamente.")
                except Exception as exc:
                    self._append_log(f"[npm] Aviso: falha ao limpar node_modules incompleto: {exc}")

            has_lockfile = (bridge_dir / "package-lock.json").exists()
            strict_ci = (os.environ.get("WA_NODE_STRICT_CI", "false") or "false").strip().lower() == "true"
            use_ci = bool(has_lockfile and strict_ci and not node_modules_dir.exists())
            cmd = (
                [self.npm_exec, "ci", "--prefer-offline", "--no-fund", "--no-audit", "--progress=false"]
                if use_ci
                else [self.npm_exec, "install", "--prefer-offline", "--no-fund", "--no-audit", "--progress=false"]
            )
            install_timeout_sec = int(os.environ.get("WA_NODE_INSTALL_TIMEOUT_SEC", "900") or "900")
            self._append_log(
                "[npm] " + ("Modo estrito npm ci habilitado." if use_ci else "Usando npm install incremental para tolerar rede lenta.")
            )

            try:
                env = os.environ.copy()
                node_dir = str(Path(self.node_exec).parent) if self.node_exec else ""
                if node_dir:
                    env["PATH"] = node_dir + os.pathsep + env.get("PATH", "")
                env["NPM_CONFIG_CACHE"] = str(bridge_dir / ".npm-cache")
                env["NPM_CONFIG_PREFER_OFFLINE"] = "true"
                env["NPM_CONFIG_PROGRESS"] = "false"
                env["NPM_CONFIG_FETCH_RETRIES"] = os.environ.get("WA_NPM_FETCH_RETRIES", "1")
                env["NPM_CONFIG_FETCH_RETRY_MINTIMEOUT"] = os.environ.get("WA_NPM_FETCH_RETRY_MINTIMEOUT_MS", "3000")
                env["NPM_CONFIG_FETCH_RETRY_MAXTIMEOUT"] = os.environ.get("WA_NPM_FETCH_RETRY_MAXTIMEOUT_MS", "15000")
                env["NPM_CONFIG_FETCH_TIMEOUT"] = os.environ.get("WA_NPM_FETCH_TIMEOUT_MS", "30000")
                if self.chrome_exec:
                    env["PUPPETEER_SKIP_DOWNLOAD"] = "true"
                    env["PUPPETEER_EXECUTABLE_PATH"] = self.chrome_exec
                    env["WA_CHROME_EXECUTABLE"] = self.chrome_exec
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(bridge_dir),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )
            except FileNotFoundError:
                return False, "npm não encontrado no sistema. Instale Node.js."

            def _pump() -> None:
                if proc.stdout is None:
                    return
                for line in proc.stdout:
                    self._append_log(f"[npm] {line.rstrip()}")

            threading.Thread(target=_pump, daemon=True).start()

            timed_out = False
            started_at = time.monotonic()
            next_heartbeat = started_at + 15
            while True:
                code = proc.poll()
                if code is not None:
                    break
                now = time.monotonic()
                if now >= next_heartbeat:
                    elapsed = int(now - started_at)
                    self._append_log(f"[npm] Ainda instalando dependências... ({elapsed}s)")
                    next_heartbeat = now + 15
                if now - started_at >= install_timeout_sec:
                    timed_out = True
                    self._append_log(
                        f"[npm] Timeout após {install_timeout_sec}s na instalação. Abortando npm para evitar travamento."
                    )
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
                    code = proc.returncode if proc.returncode is not None else 1
                    break
                time.sleep(1)

            if code == 0:
                self._deps_verified_at = time.monotonic()
                return True, "Dependências Node instaladas com sucesso." + (" (npm ci)" if use_ci else " (npm install)")
            self._deps_verified_at = 0.0
            if timed_out:
                return False, (
                    f"Instalação Node excedeu o tempo limite ({install_timeout_sec}s). "
                    "Verifique internet/firewall e tente novamente."
                )
            return False, "Falha ao instalar dependências Node. Veja os logs."

    def _node_modules_is_incomplete(self, node_modules_dir: Path) -> bool:
        if not node_modules_dir.exists():
            return False
        marker = node_modules_dir / "whatsapp-web.js" / "package.json"
        if marker.exists():
            return False
        dirs = 0
        files = 0
        try:
            for path in node_modules_dir.rglob("*"):
                if path.is_dir():
                    dirs += 1
                    continue
                if path.is_file():
                    files += 1
                    if files >= 3:
                        return False
        except Exception:
            return False
        return dirs > 20 and files == 0

    def _cleanup_stale_session_artifacts(self, session_path: Path) -> None:
        session_root = session_path / "session"
        if not session_root.exists():
            return
        stale_entries = [
            "SingletonCookie",
            "SingletonLock",
            "SingletonSocket",
            "DevToolsActivePort",
        ]
        removed: list[str] = []
        for name in stale_entries:
            target = session_root / name
            try:
                if target.is_symlink() or target.is_file():
                    target.unlink(missing_ok=True)
                    removed.append(name)
            except Exception as exc:
                self._append_log(f"[bridge-node] Aviso ao limpar lock de sessão {name}: {exc}")
        if removed:
            self._append_log(
                "[bridge-node] Limpando artefatos de sessão anteriores: " + ", ".join(removed)
            )

    def ensure_node_deps(self, *, force_verify: bool = False) -> tuple[bool, str]:
        bridge_dir = self.project_root / "bridge" / "wa_qr_bridge"
        deps_dir = bridge_dir / "node_modules" / "whatsapp-web.js"
        with self._deps_lock:
            if not deps_dir.exists():
                self._append_log("[bridge-node] Dependência whatsapp-web.js ausente. Instalando...")
                ok, msg = self.install_node_deps()
                self._append_log(f"[bridge-node] {msg if ok else 'Erro: ' + msg}")
                return ok, msg

            now = time.monotonic()
            if not force_verify and self._deps_verified_at and (now - self._deps_verified_at) < 45:
                return True, "Dependências Node já verificadas recentemente."

            valid, msg = self.verify_node_bridge_deps()
            if valid:
                self._deps_verified_at = now
                return True, msg

            self._append_log(f"[bridge-node] {msg}")
            self._append_log("[bridge-node] Reinstalando dependências para reparar node_modules...")
            ok, install_msg = self.install_node_deps()
            self._append_log(f"[bridge-node] {install_msg if ok else 'Erro: ' + install_msg}")
            return ok, install_msg

    def _write_node_runtime_status(self, patch: dict[str, str]) -> None:
        bridge_dir = self.project_root / "bridge" / "wa_qr_bridge"
        status_file = bridge_dir / "runtime_status.json"
        current: dict[str, str] = {}
        if status_file.exists():
            try:
                current = json.loads(status_file.read_text(encoding="utf-8"))
            except Exception:
                current = {}
        current.update({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ"), **patch})
        status_file.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")

    def verify_node_bridge_deps(self) -> tuple[bool, str]:
        bridge_dir = self.project_root / "bridge" / "wa_qr_bridge"
        if not self.node_exec:
            return False, "node não encontrado para validar dependências."
        cmd = [
            self.node_exec,
            "-e",
            (
                "const w=require('whatsapp-web.js');"
                "if(!w||!w.Client||!w.LocalAuth){throw new Error('whatsapp-web.js inválido');}"
                "console.log('ok')"
            ),
        ]
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(bridge_dir),
                capture_output=True,
                text=True,
                timeout=8,
            )
        except Exception as exc:
            return False, f"Falha ao validar dependências Node: {exc}"
        if proc.returncode == 0:
            return True, "Dependências Node validadas."
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        compact = " ".join(output.split())
        if len(compact) > 240:
            compact = compact[:240] + "..."
        return False, f"Validação falhou: {compact}"

    def start_bridge(self, settings: Settings) -> None:
        with self._lock:
            if self.bridge_proc and self.bridge_proc.poll() is None:
                return
            env = os.environ.copy()
            env.update(settings.as_env())
            self.bridge_proc = self._spawn(
                "bridge-python",
                [sys.executable, "main.py", "--mode", "wa-bridge"],
                self.project_root,
                env,
            )

    def start_node(self, settings: Settings, *, deps_ready: bool = False) -> None:
        with self._lock:
            if self.node_proc and self.node_proc.poll() is None:
                return
        if not self.node_exec:
            self._append_log("[bridge-node] node não encontrado. Não foi possível iniciar.")
            return

        env = os.environ.copy()
        env.update(settings.as_env())
        if self.chrome_exec:
            env["PUPPETEER_EXECUTABLE_PATH"] = self.chrome_exec
            env["WA_CHROME_EXECUTABLE"] = self.chrome_exec
        bridge_dir = self.project_root / "bridge" / "wa_qr_bridge"
        session_dir_raw = (env.get("WA_SESSION_DIR") or "").strip()
        if session_dir_raw in {"", "baileys_auth"}:
            session_dir_raw = ".wwebjs_auth"
        session_path = Path(session_dir_raw)
        if not session_path.is_absolute():
            session_path = (bridge_dir / session_path).resolve()
        env["WA_SESSION_DIR"] = str(session_path)
        self._append_log(f"[bridge-node] Sessão LocalAuth: {env['WA_SESSION_DIR']}")
        self._cleanup_stale_session_artifacts(session_path)

        status_file = bridge_dir / "runtime_status.json"
        status_file.write_text(
            json.dumps({"state": "launching", "error": "", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ")}),
            encoding="utf-8",
        )

        if not deps_ready:
            ok, msg = self.ensure_node_deps()
            if not ok:
                self._write_node_runtime_status({"state": "error", "error": msg})
                return

        with self._lock:
            if self.node_proc and self.node_proc.poll() is None:
                return
            self.node_proc = self._spawn("bridge-node", [self.node_exec, "index.cjs"], bridge_dir, env)
            proc = self.node_proc

            def _crash_watch() -> None:
                time.sleep(2)
                if proc is None:
                    return
                code = proc.poll()
                if code is None:
                    return
                msg = f"Bridge Node encerrou cedo (exit {code}). Clique em 'Instalar dependências' e inicie novamente."
                self._append_log(f"[bridge-node] {msg}")
                status = self.read_node_runtime_status()
                if status.get("state") in {"launching", "starting", "loading_lib", "installing_deps", "missing"}:
                    self._write_node_runtime_status({"state": "error", "error": msg})

            def _watch() -> None:
                time.sleep(25)
                if proc is None or proc.poll() is not None:
                    return
                self._append_log(
                    "[bridge-node] Ainda aguardando QR/ready. Se necessário, use 'Resetar sessão QR'."
                )
                status = self.read_node_runtime_status()
                st = str(status.get("state", ""))
                if st in {"launching", "starting", "loading_lib"}:
                    self._append_log(
                        "[bridge-node] Inicialização lenta detectada; mantendo processo ativo para concluir autenticação."
                    )

        threading.Thread(target=_crash_watch, daemon=True).start()
        threading.Thread(target=_watch, daemon=True).start()

    def start_all(self, settings: Settings, *, deps_ready: bool = False) -> None:
        self.start_bridge(settings)
        self.start_node(settings, deps_ready=deps_ready)

    def restart_all(self, settings: Settings, *, deps_ready: bool = False) -> None:
        self.stop_all()
        self.start_all(settings, deps_ready=deps_ready)

    def _stop_proc(self, proc: subprocess.Popen[str] | None, name: str) -> None:
        if proc is None or proc.poll() is not None:
            return
        self._append_log(f"Parando {name}...")
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        self._append_log(f"{name} parado.")

    def stop_all(self) -> None:
        with self._lock:
            self._stop_proc(self.node_proc, "bridge-node")
            self._stop_proc(self.bridge_proc, "bridge-python")

    def status(self) -> dict[str, str]:
        def _st(proc: subprocess.Popen[str] | None) -> str:
            if proc is None:
                return "stopped"
            return "running" if proc.poll() is None else "stopped"

        return {
            "bridge_python": _st(self.bridge_proc),
            "bridge_node": _st(self.node_proc),
        }

    def tail_logs(self, n: int = 120) -> list[str]:
        with self._lock:
            return list(self.logs)[-n:]

    def diagnostics(self) -> dict[str, str]:
        return {
            "python": sys.executable,
            "npm": self.npm_exec or "not_found",
            "node": self.node_exec or "not_found",
            "chrome": self.chrome_exec or "not_found",
            "project_root": str(self.project_root),
            "node_status_file": str(self.project_root / "bridge" / "wa_qr_bridge" / "runtime_status.json"),
        }

    def read_node_runtime_status(self) -> dict[str, str]:
        p = self.project_root / "bridge" / "wa_qr_bridge" / "runtime_status.json"
        if not p.exists():
            return {"state": "missing"}
        try:
            import json

            return json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:
            return {"state": "invalid", "error": str(exc)}

    def reset_wa_session(self, settings: Settings) -> tuple[bool, str]:
        self.stop_all()
        bridge_dir = self.project_root / "bridge" / "wa_qr_bridge"
        session_dir = settings.wa_session_dir.strip() or ".wwebjs_auth"
        session_path = Path(session_dir)
        if not session_path.is_absolute():
            session_path = bridge_dir / session_dir

        if not session_path.exists():
            # Also clear legacy dirs even when selected path is absent.
            for extra in [".wwebjs_auth", "baileys_auth"]:
                ep = bridge_dir / extra
                if ep.exists():
                    shutil.rmtree(ep)
            status_path = bridge_dir / "runtime_status.json"
            if status_path.exists():
                status_path.unlink()
            return True, f"Sessão limpa: {session_path}"

        try:
            shutil.rmtree(session_path)
            for extra in [".wwebjs_auth", "baileys_auth"]:
                ep = bridge_dir / extra
                if ep.exists() and ep != session_path:
                    shutil.rmtree(ep)
            status_path = bridge_dir / "runtime_status.json"
            if status_path.exists():
                status_path.unlink()
            return True, f"Sessão removida: {session_path}"
        except Exception as exc:
            return False, f"Falha ao remover sessão ({session_path}): {exc}"


RUNTIME = RuntimeManager()
