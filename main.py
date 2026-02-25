import argparse
import errno
import os
import threading
import time
import urllib.error
import urllib.request
import webbrowser

from agent.adapters import (
    WhatsAppCloudAdapter,
    WhatsAppSimulator,
    run_bridge_server,
    run_whatsapp_webhook_server,
)
from agent.config import Settings
from agent.core import CognitiveAgent
from agent.quickstart import run_quickstart_server


def run_cli(agent: CognitiveAgent) -> None:
    print("Assistente cognitivo (simulador WhatsApp). Digite 'sair' para encerrar.")
    user_id = "user-demo"
    bot = WhatsAppSimulator(agent=agent)

    while True:
        text = input("Você: ").strip()
        if not text:
            continue
        if text.lower() in {"sair", "exit", "quit"}:
            print("Encerrado.")
            break

        response = bot.receive(user_id=user_id, text=text)
        print(f"Agente: {response}")


def run_whatsapp(agent: CognitiveAgent, settings: Settings) -> None:
    if not settings.whatsapp_verify_token:
        raise RuntimeError("WHATSAPP_VERIFY_TOKEN não configurado.")
    adapter = WhatsAppCloudAdapter(agent=agent, settings=settings)
    run_whatsapp_webhook_server(
        adapter=adapter,
        host=settings.whatsapp_webhook_host,
        port=settings.whatsapp_webhook_port,
    )


def run_bridge(agent: CognitiveAgent, settings: Settings) -> None:
    run_bridge_server(
        agent=agent,
        host=settings.bridge_host,
        port=settings.bridge_port,
        bridge_token=settings.bridge_token,
    )


def run() -> None:
    parser = argparse.ArgumentParser(description="Assistente cognitivo autônomo")
    parser.add_argument("--mode", choices=["cli", "whatsapp", "quickstart", "wa-bridge"], default=None)
    args = parser.parse_args()

    settings = Settings.from_env()
    mode = args.mode or settings.app_mode

    if mode == "quickstart":
        url = f"http://{settings.quickstart_host}:{settings.quickstart_port}/"
        ping_url = f"http://{settings.quickstart_host}:{settings.quickstart_port}/api/runtime"

        def _runtime_reachable() -> bool:
            try:
                urllib.request.urlopen(ping_url, timeout=0.5).close()
                return True
            except Exception:
                return False

        if _runtime_reachable():
            if os.getenv("JARVIS_SKIP_BROWSER_AUTOOPEN", "").strip() != "1":
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
            print(f"Quickstart já está em execução em {url}")
            return

        if os.getenv("JARVIS_SKIP_BROWSER_AUTOOPEN", "").strip() != "1":
            def _open_browser() -> None:
                for _ in range(30):
                    time.sleep(0.08)
                    try:
                        urllib.request.urlopen(ping_url, timeout=0.2).close()
                        break
                    except Exception:
                        continue
                try:
                    webbrowser.open(url)
                except Exception:
                    pass

            threading.Thread(target=_open_browser, daemon=True).start()
        try:
            run_quickstart_server(settings.quickstart_host, settings.quickstart_port)
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                if _runtime_reachable():
                    print(f"Quickstart já está em execução em {url}")
                    return
                raise RuntimeError(
                    f"Porta {settings.quickstart_port} já está em uso e o Quickstart não está respondendo em {ping_url}."
                ) from exc
            raise
        return

    agent = CognitiveAgent(settings=settings)

    if mode == "whatsapp":
        run_whatsapp(agent, settings)
        return
    if mode == "wa-bridge":
        run_bridge(agent, settings)
        return
    run_cli(agent)


if __name__ == "__main__":
    run()
