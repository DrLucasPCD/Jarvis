from __future__ import annotations

import html
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote
from urllib.parse import parse_qs

from agent.config import Settings
from agent.launcher import RUNTIME
from agent.ollama import install_ollama_model, list_ollama_models


ENV_FIELDS: list[tuple[str, str]] = [
    ("APP_MODE", "Modo padrão (cli|whatsapp|wa-bridge|quickstart)"),
    ("DATABASE_URL", "Banco de dados (sqlite:///agent.db ou postgresql://...)"),
    ("WHATSAPP_VERIFY_TOKEN", "Token de verificação do webhook"),
    ("WHATSAPP_ACCESS_TOKEN", "Access token WhatsApp Cloud API"),
    ("WHATSAPP_PHONE_NUMBER_ID", "Phone Number ID do WhatsApp"),
    ("WHATSAPP_API_VERSION", "Versão da Graph API"),
    ("WHATSAPP_APP_SECRET", "App secret para validar assinatura"),
    ("WHATSAPP_WEBHOOK_HOST", "Host webhook"),
    ("WHATSAPP_WEBHOOK_PORT", "Porta webhook"),
    ("OPENAI_API_KEY", "Chave OpenAI"),
    ("OPENAI_MODEL", "Modelo OpenAI"),
    ("OPENAI_BASE_URL", "Endpoint OpenAI Responses API"),
    ("LOCAL_MODEL_ENDPOINT", "Endpoint do Ollama local"),
    ("LOCAL_MODEL_NAME", "Modelo local preferido"),
    ("LOCAL_MODEL_TIMEOUT_SEC", "Timeout do modelo local (s)"),
    ("QUICKSTART_HOST", "Host da GUI quickstart"),
    ("QUICKSTART_PORT", "Porta da GUI quickstart"),
    ("BRIDGE_HOST", "Host do bridge server Python"),
    ("BRIDGE_PORT", "Porta do bridge server Python"),
    ("BRIDGE_TOKEN", "Token compartilhado bridge"),
    ("BRIDGE_URL", "URL do bridge consumida pelo Node"),
    ("WA_GROUP_NAME", "Nome do grupo WhatsApp para o agente"),
    ("WA_STARTUP_TARGET", "Destino de mensagem inicial (numero valido)"),
    ("WA_STARTUP_MESSAGE", "Texto da mensagem inicial"),
    ("WA_SESSION_DIR", "Diretorio de sessao WhatsApp Web"),
    ("WA_HEADLESS", "true para sem janela, false para abrir janela do WhatsApp Web"),
    ("WA_PROTOCOL_TIMEOUT_MS", "Timeout do protocolo WhatsApp Web (ms). Ex: 180000"),
    ("WA_CHAT_QUERY_TIMEOUT_MS", "Timeout para buscar grupos/chat (ms). Ex: 12000"),
    ("WA_INIT_TIMEOUT_MS", "Timeout maximo para inicializacao completa (ms). Ex: 180000"),
    ("WA_AUTO_BIND_FIRST_GROUP", "true para usar o primeiro grupo quando WA_GROUP_NAME nao for encontrado"),
    ("WA_NODE_INSTALL_TIMEOUT_SEC", "Timeout da instalação Node no quickstart (segundos). Ex: 420"),
    ("DESKTOP_ACTIONS_ENABLED", "true para permitir ações locais no Mac (abrir Safari/apps)"),
]

RECOMMENDED_LLAMA_MODELS = ["llama3.2:3b", "llama3.1:8b", "llama3.3:70b", "llama3.1"]
QUICKSTART_BUILD = "2026-02-23-opt1"
LLAMA_STATUS_REFRESH_MIN_SEC = 5.0


class _QuickstartHandler(BaseHTTPRequestHandler):
    message: str = ""
    _llama_cache_lock = threading.Lock()
    _llama_cache: dict[str, object] = {
        "endpoint": "",
        "timeout": 0,
        "preferred": "",
        "models": [],
        "status": "Verificando modelos Ollama em background...",
        "updated_at": 0.0,
        "last_query_at": 0.0,
        "refreshing": False,
    }

    def _current_values(self) -> dict[str, str]:
        return Settings.from_env().as_env()

    def _save_env(self, data: dict[str, str]) -> None:
        lines = [f"{k}={v}" for k, v in data.items()]
        with open(".env", "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        for key, value in data.items():
            os.environ[key] = value

    def _normalize_qr_env(self, values: dict[str, str]) -> tuple[dict[str, str], list[str]]:
        patched = dict(values)
        notes: list[str] = []
        session_raw = (patched.get("WA_SESSION_DIR") or "").strip()
        if session_raw in {"", "baileys_auth"}:
            session_raw = ".wwebjs_auth"
        session_path = os.path.abspath(os.path.join(RUNTIME.project_root, "bridge", "wa_qr_bridge", session_raw))
        if patched.get("WA_SESSION_DIR") != session_path:
            patched["WA_SESSION_DIR"] = session_path
            notes.append("WA_SESSION_DIR ajustado para caminho persistente absoluto")
        headless_raw = (patched.get("WA_HEADLESS") or "").strip().lower()
        if headless_raw not in {"true", "false"}:
            patched["WA_HEADLESS"] = "false"
            notes.append("WA_HEADLESS ajustado para false (mais compatível para autenticação QR)")
        return patched, notes

    def _refresh_llama_status(self, endpoint: str, timeout: int, preferred: str) -> None:
        models = list_ollama_models(endpoint, timeout_sec=min(timeout, 1))
        if not models:
            status = "Nenhum modelo detectado no Ollama. Escolha um modelo abaixo para baixar."
        elif preferred and preferred in models:
            status = f"Modelo ativo: {preferred}"
        else:
            status = f"Modelos detectados: {', '.join(models)}"
        with self._llama_cache_lock:
            self._llama_cache.update(
                {
                    "endpoint": endpoint,
                    "timeout": timeout,
                    "preferred": preferred,
                    "models": models,
                    "status": status,
                    "updated_at": time.monotonic(),
                    "refreshing": False,
                }
            )

    def _llama_status(self, values: dict[str, str]) -> tuple[list[str], str]:
        endpoint = values.get("LOCAL_MODEL_ENDPOINT", "http://localhost:11434/api/generate")
        timeout = int(values.get("LOCAL_MODEL_TIMEOUT_SEC", "20") or "20")
        preferred = values.get("LOCAL_MODEL_NAME", "")
        now = time.monotonic()
        with self._llama_cache_lock:
            target_changed = not (
                self._llama_cache.get("endpoint") == endpoint
                and self._llama_cache.get("timeout") == timeout
                and self._llama_cache.get("preferred") == preferred
            )
            models = list(self._llama_cache.get("models", []))
            status = str(self._llama_cache.get("status", "Verificando modelos Ollama em background..."))
            refreshing = bool(self._llama_cache.get("refreshing", False))
            last_query_at = float(self._llama_cache.get("last_query_at", 0.0))
            should_refresh = target_changed or ((now - last_query_at) >= LLAMA_STATUS_REFRESH_MIN_SEC)
            if should_refresh and not refreshing:
                self._llama_cache["refreshing"] = True
                self._llama_cache["last_query_at"] = now
                threading.Thread(
                    target=self._refresh_llama_status,
                    args=(endpoint, timeout, preferred),
                    daemon=True,
                ).start()
                if not models:
                    status = "Verificando modelos Ollama em background..."
                elif "atualizando" not in status.lower():
                    status = f"{status} (atualizando...)"
        return models, status

    def _build_page(self) -> str:
        values = self._current_values()
        rows: list[str] = []
        for key, label in ENV_FIELDS:
            val = html.escape(values.get(key, ""), quote=True)
            rows.append(
                f"<label><b>{html.escape(key)}</b><br>{html.escape(label)}<br>"
                f"<input name='{html.escape(key)}' value='{val}' style='width:100%;padding:8px'></label><br><br>"
            )

        checks = self._check_status(values)
        checks_html = "".join(f"<li>{html.escape(item)}</li>" for item in checks)
        message_html = f"<p><b>{html.escape(self.message)}</b></p>" if self.message else ""

        installed_models, llama_status = self._llama_status(values)
        options = installed_models if installed_models else RECOMMENDED_LLAMA_MODELS
        options_html = "".join(
            f"<option value='{html.escape(m, quote=True)}'>{html.escape(m)}</option>" for m in options
        )

        status = RUNTIME.status()
        logs = "\n".join(html.escape(x) for x in RUNTIME.tail_logs())
        node_runtime = RUNTIME.read_node_runtime_status()
        qr_data_url = node_runtime.get("qrDataUrl", "")
        qr_raw = node_runtime.get("qr", "")
        qr_fallback_url = (
            f"https://api.qrserver.com/v1/create-qr-code/?size=700x700&data={quote(qr_raw)}"
            if qr_raw
            else ""
        )
        qr_src = qr_data_url or qr_fallback_url
        qr_hint = ""
        if node_runtime.get("state") == "qr":
            qr_hint = "QR gerado no bridge-node. Escaneie no terminal/janela do WhatsApp Web."
        elif node_runtime.get("state") == "ready":
            if node_runtime.get("groupId"):
                qr_hint = "Conectado e grupo alvo encontrado."
            else:
                qr_hint = "Conectado, mas grupo ainda não mapeado. Verifique WA_GROUP_NAME."
        elif node_runtime.get("state") == "ready_no_group":
            qr_hint = "Conectado, mas o grupo alvo não foi encontrado. Crie/renomeie para WA_GROUP_NAME."
        elif node_runtime.get("state") == "logged_out":
            qr_hint = "Sessão deslogada. Clique em Resetar sessão QR e inicie novamente."
        elif node_runtime.get("state") in {"error", "auth_failure", "disconnected"}:
            qr_hint = "Falha no cliente WhatsApp. Veja detalhes no status do node abaixo."
        elif node_runtime.get("state") == "waiting_qr_or_ready":
            qr_hint = "Aguardando QR/ready. Tente Resetar sessão QR e iniciar novamente."
        elif node_runtime.get("state") == "init_timeout":
            qr_hint = "Timeout de inicialização. Use Resetar sessão QR e inicie novamente."
        elif node_runtime.get("state") == "starting":
            qr_hint = "Inicializando cliente WhatsApp..."
        elif node_runtime.get("state") == "installing_deps":
            qr_hint = "Instalando dependências do bridge Node..."
        elif node_runtime.get("state") == "loading_lib":
            qr_hint = "Carregando biblioteca whatsapp-web.js..."
        elif node_runtime.get("state") == "loading":
            qr_hint = "Carregando WhatsApp Web..."
        elif node_runtime.get("state") == "authenticated":
            qr_hint = "Autenticado. Finalizando conexão..."
        elif node_runtime.get("state") == "reconnecting":
            qr_hint = "Reconectando ao WhatsApp. Veja 'disconnectCode' e 'error' no status abaixo."

        return (
            "<html><head><meta charset='utf-8'><title>Jarvis Quickstart</title></head>"
            "<body style='max-width:980px;margin:24px auto;font-family:Helvetica,Arial,sans-serif;'>"
            "<h1>Jarvis Quickstart</h1>"
            f"<p><b>Build:</b> {html.escape(QUICKSTART_BUILD)}</p>"
            "<p>Painel completo para instalar, configurar e iniciar sem terminal.</p>"
            "<p><b>Modo QR:</b> não precisa WhatsApp Cloud API. Só iniciar e escanear o QR.</p>"
            f"{message_html}"
            "<h2>Painel de Controle</h2>"
            f"<p>bridge-python: <b id='st_bridge_python'>{status['bridge_python']}</b> | bridge-node: <b id='st_bridge_node'>{status['bridge_node']}</b></p>"
            "<p><b>Fluxo recomendado:</b> 1) Instalar dependências -> 2) Iniciar Jarvis -> 3) Escanear QR -> 4) Conversar no grupo Jarvis.</p>"
            "<form method='POST' action='/action/install-and-start' style='display:inline-block;margin-right:8px'>"
            "<button type='submit' style='padding:10px 14px;font-weight:bold'>Instalar + Iniciar (Recomendado)</button></form>"
            "<form method='POST' action='/action/set-qr-mode' style='display:inline-block;margin-right:8px'>"
            "<button type='submit' style='padding:10px 14px'>Configurar Modo QR</button></form>"
            "<form method='POST' action='/action/install-node' style='display:inline-block;margin-right:8px'>"
            "<button type='submit' style='padding:10px 14px'>1) Instalar dependências</button></form>"
            "<form method='POST' action='/action/start-all' style='display:inline-block;margin-right:8px'>"
            "<button type='submit' style='padding:10px 14px'>2) Iniciar Jarvis</button></form>"
            "<form method='POST' action='/action/reset-qr' style='display:inline-block;margin-right:8px'>"
            "<button type='submit' style='padding:10px 14px'>Resetar sessão QR</button></form>"
            "<form method='POST' action='/action/stop-all' style='display:inline-block'>"
            "<button type='submit' style='padding:10px 14px'>Parar Jarvis</button></form>"
            "<h3>Logs</h3>"
            "<h3>QR Code</h3>"
            "<div style='background:#fff;border:1px solid #ddd;padding:12px;border-radius:8px;display:inline-block'>"
            f"<img id='qr_image' alt='QR WhatsApp' src='{html.escape(qr_src, quote=True)}' style='width:min(92vw,760px);height:auto;image-rendering:pixelated;display:{'block' if qr_src else 'none'}'>"
            f"<p id='qr_placeholder' style='margin:0;display:{'none' if qr_src else 'block'}'>QR ainda não disponível. Aguarde o status mudar para <b>qr</b>.</p>"
            "</div>"
            f"<pre id='runtime_logs' style='background:#111;color:#eee;padding:12px;border-radius:8px;max-height:320px;overflow:auto'>{logs}</pre>"
            "<h3>Status do WhatsApp Node</h3>"
            f"<p id='qr_hint'><b>{html.escape(qr_hint)}</b></p>"
            f"<pre id='node_runtime' style='background:#f7f7f7;padding:12px;border-radius:8px;max-height:220px;overflow:auto'>{html.escape(json.dumps(node_runtime, ensure_ascii=True, indent=2))}</pre>"
            "<h3>Diagnóstico</h3>"
            f"<pre id='runtime_diag' style='background:#f4f4f4;padding:12px;border-radius:8px'>{html.escape(str(RUNTIME.diagnostics()))}</pre>"
            "<h2>Status rápido</h2>"
            f"<ul>{checks_html}</ul>"
            "<h2>Modelo LLaMA local</h2>"
            f"<p id='llama_status'>{html.escape(llama_status)}</p>"
            "<form method='POST' action='/install-llama' style='border:1px solid #ddd;padding:12px;border-radius:8px'>"
            "<label><b>Modelo para usar/baixar</b><br>"
            "<select name='llama_model' style='width:100%;padding:8px'>"
            f"{options_html}"
            "</select></label><br><br>"
            "<button type='submit' style='padding:10px 16px'>Baixar no Ollama e definir como ativo</button>"
            "</form>"
            "<h2>Configuração</h2>"
            "<form method='POST' action='/save'>"
            f"{''.join(rows)}"
            "<button type='submit' style='padding:10px 16px'>Salvar .env</button>"
            "</form>"
            "<h2>Uso para usuário final</h2>"
            "<ol><li>Abra este painel.</li><li>Clique em 'Instalar dependências'.</li><li>Clique em 'Iniciar Jarvis'.</li>"
            "<li>Escaneie o QR do WhatsApp.</li><li>Converse no grupo configurado (padrão: Jarvis).</li></ol>"
            "<script>"
            "async function refreshRuntime(){"
            "try{"
            "const r=await fetch('/api/runtime',{cache:'no-store'});"
            "if(!r.ok){return;}"
            "const d=await r.json();"
            "const s1=document.getElementById('st_bridge_python');"
            "const s2=document.getElementById('st_bridge_node');"
            "const lg=document.getElementById('runtime_logs');"
            "const dg=document.getElementById('runtime_diag');"
            "const nr=document.getElementById('node_runtime');"
            "const qh=document.getElementById('qr_hint');"
            "const qi=document.getElementById('qr_image');"
            "const qp=document.getElementById('qr_placeholder');"
            "const ls=document.getElementById('llama_status');"
            "if(s1){s1.textContent=d.status.bridge_python;}"
            "if(s2){s2.textContent=d.status.bridge_node;}"
            "if(lg){lg.textContent=(d.logs||[]).join('\\n'); lg.scrollTop=lg.scrollHeight;}"
            "if(dg){dg.textContent=JSON.stringify(d.diag||{},null,2);}"
            "if(nr){nr.textContent=JSON.stringify(d.node_runtime||{},null,2);}"
            "if(ls && d.llama_status){ls.textContent=d.llama_status;}"
            "let qurl=(d.node_runtime&&d.node_runtime.qrDataUrl)||'';"
            "if(!qurl){"
            "const qraw=(d.node_runtime&&d.node_runtime.qr)||'';"
            "if(qraw){qurl='https://api.qrserver.com/v1/create-qr-code/?size=700x700&data='+encodeURIComponent(qraw);}"
            "}"
            "if(qi){if(qurl){qi.src=qurl; qi.style.display='block';}else{qi.style.display='none';}}"
            "if(qp){qp.style.display=qurl?'none':'block';}"
            "if(qh){"
            "const st=(d.node_runtime&&d.node_runtime.state)||'';"
            "let t='';"
            "if(st==='qr') t='QR gerado. Escaneie no WhatsApp.';"
            "else if(st==='ready') t='Conectado: sessão já autenticada (sem QR).';"
            "else if(st==='ready_no_group') t='Conectado, mas grupo alvo não encontrado.';"
            "else if(st==='logged_out') t='Sessão deslogada. Use Resetar sessão QR.';"
            "else if(st==='waiting_qr_or_ready') t='Aguardando QR/ready. Tente Resetar sessão QR.';"
            "else if(st==='init_timeout') t='Timeout de inicialização. Use Resetar sessão QR e inicie novamente.';"
            "else if(st==='starting') t='Inicializando cliente WhatsApp...';"
            "else if(st==='installing_deps') t='Instalando dependências do bridge Node...';"
            "else if(st==='loading_lib') t='Carregando biblioteca whatsapp-web.js...';"
            "else if(st==='loading') t='Carregando WhatsApp Web...';"
            "else if(st==='authenticated') t='Autenticado. Finalizando conexão...';"
            "else if(st==='error' || st==='auth_failure' || st==='disconnected') t='Falha no cliente WhatsApp. Veja status abaixo.';"
            "qh.textContent=t;"
            "}"
            "}catch(e){}"
            "}"
            "setInterval(refreshRuntime,1000);"
            "refreshRuntime();"
            "</script>"
            "</body></html>"
        )

    def _check_status(self, values: dict[str, str]) -> list[str]:
        checks: list[str] = []
        mode = values.get("APP_MODE", "cli")
        checks.append(f"Modo atual: {mode}")
        checks.append("DATABASE_URL configurada" if values.get("DATABASE_URL") else "DATABASE_URL faltando")
        checks.append("Grupo alvo: " + (values.get("WA_GROUP_NAME") or "(não definido)"))
        if mode == "wa-bridge":
            checks.append("WhatsApp Cloud API: não necessário no modo QR")
        checks.append("OpenAI API key definida" if values.get("OPENAI_API_KEY") else "OpenAI API key não definida")
        return checks

    def do_GET(self) -> None:
        if self.path == "/api/runtime":
            data = {
                "build": QUICKSTART_BUILD,
                "status": RUNTIME.status(),
                "logs": RUNTIME.tail_logs(),
                "diag": RUNTIME.diagnostics(),
                "node_runtime": RUNTIME.read_node_runtime_status(),
            }
            values = self._current_values()
            llama_models, llama_status = self._llama_status(values)
            data["llama_models"] = llama_models
            data["llama_status"] = llama_status
            raw = json.dumps(data).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if self.path not in {"/", "/index.html"}:
            self.send_response(404)
            self.end_headers()
            return
        page = self._build_page().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def do_POST(self) -> None:
        if self.path not in {
            "/save",
            "/install-llama",
            "/action/install-node",
            "/action/start-all",
            "/action/stop-all",
            "/action/install-and-start",
            "/action/set-qr-mode",
            "/action/reset-qr",
        }:
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8")
        form = parse_qs(raw)

        current = Settings.from_env().as_env()

        if self.path == "/action/install-node":
            def _job() -> None:
                try:
                    # Evita exibir status antigo enquanto a reinstalação roda.
                    bridge_dir = RUNTIME.project_root / "bridge" / "wa_qr_bridge"
                    status_file = bridge_dir / "runtime_status.json"
                    status_file.write_text(
                        json.dumps({"state": "installing_deps", "error": "", "ts": ""}),
                        encoding="utf-8",
                    )
                    RUNTIME.add_log("[quickstart] Instalando dependências Node...")
                    ok, msg = RUNTIME.install_node_deps()
                    RUNTIME.add_log(f"[quickstart] {msg if ok else 'Erro: ' + msg}")
                except Exception as exc:
                    RUNTIME.add_log(f"[quickstart] Exceção em install-node: {exc}")

            threading.Thread(target=_job, daemon=True).start()
            self.message = "Instalação iniciada em background. Acompanhe os logs."
            self._redirect_home()
            return

        if self.path == "/action/start-all":
            def _job() -> None:
                try:
                    RUNTIME.add_log("[quickstart] Iniciando Jarvis...")
                    current = Settings.from_env().as_env()
                    current, notes = self._normalize_qr_env(current)
                    if notes:
                        self._save_env(current)
                        RUNTIME.add_log("[quickstart] " + " | ".join(notes))
                    settings = Settings.from_env()
                    RUNTIME.start_all(settings)
                    RUNTIME.add_log("[quickstart] Jarvis iniciado (sem reinicialização forçada).")
                except Exception as exc:
                    RUNTIME.add_log(f"[quickstart] Exceção em start-all: {exc}")

            threading.Thread(target=_job, daemon=True).start()
            self.message = "Inicialização iniciada em background. Acompanhe os logs."
            self._redirect_home()
            return

        if self.path == "/action/install-and-start":
            def _job() -> None:
                try:
                    RUNTIME.add_log("[quickstart] Validação de dependências + inicialização iniciadas...")
                    ok, msg = RUNTIME.ensure_node_deps()
                    RUNTIME.add_log(f"[quickstart] {msg if ok else 'Erro: ' + msg}")
                    if not ok:
                        RUNTIME.add_log("[quickstart] Inicialização abortada porque as dependências Node falharam.")
                        return
                    current = Settings.from_env().as_env()
                    current, notes = self._normalize_qr_env(current)
                    if notes:
                        self._save_env(current)
                        RUNTIME.add_log("[quickstart] " + " | ".join(notes))
                    settings = Settings.from_env()
                    RUNTIME.start_all(settings, deps_ready=True)
                    RUNTIME.add_log("[quickstart] Jarvis iniciado (preservando sessão ativa).")
                except Exception as exc:
                    RUNTIME.add_log(f"[quickstart] Exceção em install-and-start: {exc}")

            threading.Thread(target=_job, daemon=True).start()
            self.message = "Processo iniciado em background. Acompanhe os logs em tempo real."
            self._redirect_home()
            return

        if self.path == "/action/set-qr-mode":
            current["APP_MODE"] = "wa-bridge"
            current["WA_GROUP_NAME"] = current.get("WA_GROUP_NAME", "Jarvis") or "Jarvis"
            current["WA_SESSION_DIR"] = os.path.abspath(
                os.path.join(RUNTIME.project_root, "bridge", "wa_qr_bridge", ".wwebjs_auth")
            )
            current["WA_HEADLESS"] = "false"
            current["WA_PROTOCOL_TIMEOUT_MS"] = current.get("WA_PROTOCOL_TIMEOUT_MS", "180000") or "180000"
            current["WA_CHAT_QUERY_TIMEOUT_MS"] = current.get("WA_CHAT_QUERY_TIMEOUT_MS", "180000") or "180000"
            current["WA_INIT_TIMEOUT_MS"] = current.get("WA_INIT_TIMEOUT_MS", "180000") or "180000"
            current["WA_AUTO_BIND_FIRST_GROUP"] = current.get("WA_AUTO_BIND_FIRST_GROUP", "true") or "true"
            current["BRIDGE_HOST"] = current.get("BRIDGE_HOST", "127.0.0.1") or "127.0.0.1"
            current["BRIDGE_PORT"] = current.get("BRIDGE_PORT", "8899") or "8899"
            current["BRIDGE_URL"] = current.get("BRIDGE_URL", "http://127.0.0.1:8899/bridge/message") or "http://127.0.0.1:8899/bridge/message"
            self._save_env(current)
            self.message = "Modo QR configurado com sessão persistente (.wwebjs_auth) e WA_HEADLESS=false."
            self._redirect_home()
            return

        if self.path == "/action/stop-all":
            def _job() -> None:
                try:
                    RUNTIME.add_log("[quickstart] Parando Jarvis...")
                    RUNTIME.stop_all()
                    RUNTIME.add_log("[quickstart] Jarvis parado.")
                except Exception as exc:
                    RUNTIME.add_log(f"[quickstart] Exceção em stop-all: {exc}")

            threading.Thread(target=_job, daemon=True).start()
            self.message = "Parada iniciada em background."
            self._redirect_home()
            return

        if self.path == "/action/reset-qr":
            settings = Settings.from_env()
            ok, msg = RUNTIME.reset_wa_session(settings)
            self.message = msg if ok else f"Erro: {msg}"
            self._redirect_home()
            return

        if self.path == "/install-llama":
            model = form.get("llama_model", [""])[0].strip()
            if not model:
                self.message = "Escolha um modelo para instalar."
            else:
                result = install_ollama_model(model)
                current["LOCAL_MODEL_NAME"] = model
                self._save_env(current)
                self.message = result.message
            self._redirect_home()
            return

        for key, _label in ENV_FIELDS:
            if key in form:
                current[key] = form[key][0].strip()

        self._save_env(current)
        self.message = ".env salvo com sucesso."
        self._redirect_home()

    def _redirect_home(self) -> None:
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


def run_quickstart_server(host: str, port: int) -> None:
    server = ThreadingHTTPServer((host, port), _QuickstartHandler)
    print(f"Quickstart GUI em http://{host}:{port}/")
    server.serve_forever()
