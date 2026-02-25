from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class Settings:
    app_mode: str = "cli"
    database_url: str = "sqlite:///agent.db"

    whatsapp_verify_token: str = ""
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_api_version: str = "v21.0"
    whatsapp_app_secret: str = ""
    whatsapp_webhook_host: str = "0.0.0.0"
    whatsapp_webhook_port: int = 8000

    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    openai_base_url: str = "https://api.openai.com/v1/responses"

    local_model_endpoint: str = "http://localhost:11434/api/generate"
    local_model_name: str = "llama3.1"
    local_model_timeout_sec: int = 20
    quickstart_host: str = "127.0.0.1"
    quickstart_port: int = 8787
    bridge_host: str = "127.0.0.1"
    bridge_port: int = 8899
    bridge_token: str = ""
    bridge_url: str = "http://127.0.0.1:8899/bridge/message"
    wa_startup_target: str = ""
    wa_startup_message: str = "Agente conectado via QR."
    wa_session_dir: str = ".wwebjs_auth"
    wa_group_name: str = "Jarvis"
    wa_headless: str = "false"
    wa_protocol_timeout_ms: str = "180000"
    wa_chat_query_timeout_ms: str = "120000"
    wa_init_timeout_ms: str = "180000"
    wa_auto_bind_first_group: str = "false"
    wa_pairing_phone: str = ""
    desktop_actions_enabled: str = "true"

    @staticmethod
    def load_dotenv(path: str = ".env") -> None:
        env_path = Path(path)
        if not env_path.exists():
            return
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ[key] = value

    @classmethod
    def from_env(cls) -> "Settings":
        cls.load_dotenv(".env")
        return cls(
            app_mode=os.getenv("APP_MODE", "cli"),
            database_url=os.getenv("DATABASE_URL", "sqlite:///agent.db"),
            whatsapp_verify_token=os.getenv("WHATSAPP_VERIFY_TOKEN", ""),
            whatsapp_access_token=os.getenv("WHATSAPP_ACCESS_TOKEN", ""),
            whatsapp_phone_number_id=os.getenv("WHATSAPP_PHONE_NUMBER_ID", ""),
            whatsapp_api_version=os.getenv("WHATSAPP_API_VERSION", "v21.0"),
            whatsapp_app_secret=os.getenv("WHATSAPP_APP_SECRET", ""),
            whatsapp_webhook_host=os.getenv("WHATSAPP_WEBHOOK_HOST", "0.0.0.0"),
            whatsapp_webhook_port=int(os.getenv("WHATSAPP_WEBHOOK_PORT", "8000")),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1/responses"),
            local_model_endpoint=os.getenv("LOCAL_MODEL_ENDPOINT", "http://localhost:11434/api/generate"),
            local_model_name=os.getenv("LOCAL_MODEL_NAME", "llama3.1"),
            local_model_timeout_sec=int(os.getenv("LOCAL_MODEL_TIMEOUT_SEC", "20")),
            quickstart_host=os.getenv("QUICKSTART_HOST", "127.0.0.1"),
            quickstart_port=int(os.getenv("QUICKSTART_PORT", "8787")),
            bridge_host=os.getenv("BRIDGE_HOST", "127.0.0.1"),
            bridge_port=int(os.getenv("BRIDGE_PORT", "8899")),
            bridge_token=os.getenv("BRIDGE_TOKEN", ""),
            bridge_url=os.getenv("BRIDGE_URL", "http://127.0.0.1:8899/bridge/message"),
            wa_startup_target=os.getenv("WA_STARTUP_TARGET", ""),
            wa_startup_message=os.getenv("WA_STARTUP_MESSAGE", "Agente conectado via QR."),
            wa_session_dir=os.getenv("WA_SESSION_DIR", ".wwebjs_auth"),
            wa_group_name=os.getenv("WA_GROUP_NAME", "Jarvis"),
            wa_headless=os.getenv("WA_HEADLESS", "false"),
            wa_protocol_timeout_ms=os.getenv("WA_PROTOCOL_TIMEOUT_MS", "180000"),
            wa_chat_query_timeout_ms=os.getenv("WA_CHAT_QUERY_TIMEOUT_MS", "120000"),
            wa_init_timeout_ms=os.getenv("WA_INIT_TIMEOUT_MS", "180000"),
            wa_auto_bind_first_group=os.getenv("WA_AUTO_BIND_FIRST_GROUP", "false"),
            wa_pairing_phone=os.getenv("WA_PAIRING_PHONE", ""),
            desktop_actions_enabled=os.getenv("DESKTOP_ACTIONS_ENABLED", "true"),
        )

    def sqlite_path(self) -> str:
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            raise ValueError("DATABASE_URL inválida. Use formato sqlite:///caminho.db")
        return self.database_url[len(prefix) :]

    def as_env(self) -> dict[str, str]:
        return {
            "APP_MODE": self.app_mode,
            "DATABASE_URL": self.database_url,
            "WHATSAPP_VERIFY_TOKEN": self.whatsapp_verify_token,
            "WHATSAPP_ACCESS_TOKEN": self.whatsapp_access_token,
            "WHATSAPP_PHONE_NUMBER_ID": self.whatsapp_phone_number_id,
            "WHATSAPP_API_VERSION": self.whatsapp_api_version,
            "WHATSAPP_APP_SECRET": self.whatsapp_app_secret,
            "WHATSAPP_WEBHOOK_HOST": self.whatsapp_webhook_host,
            "WHATSAPP_WEBHOOK_PORT": str(self.whatsapp_webhook_port),
            "OPENAI_API_KEY": self.openai_api_key,
            "OPENAI_MODEL": self.openai_model,
            "OPENAI_BASE_URL": self.openai_base_url,
            "LOCAL_MODEL_ENDPOINT": self.local_model_endpoint,
            "LOCAL_MODEL_NAME": self.local_model_name,
            "LOCAL_MODEL_TIMEOUT_SEC": str(self.local_model_timeout_sec),
            "QUICKSTART_HOST": self.quickstart_host,
            "QUICKSTART_PORT": str(self.quickstart_port),
            "BRIDGE_HOST": self.bridge_host,
            "BRIDGE_PORT": str(self.bridge_port),
            "BRIDGE_TOKEN": self.bridge_token,
            "BRIDGE_URL": self.bridge_url,
            "WA_STARTUP_TARGET": self.wa_startup_target,
            "WA_STARTUP_MESSAGE": self.wa_startup_message,
            "WA_SESSION_DIR": self.wa_session_dir,
            "WA_GROUP_NAME": self.wa_group_name,
            "WA_HEADLESS": self.wa_headless,
            "WA_PROTOCOL_TIMEOUT_MS": self.wa_protocol_timeout_ms,
            "WA_CHAT_QUERY_TIMEOUT_MS": self.wa_chat_query_timeout_ms,
            "WA_INIT_TIMEOUT_MS": self.wa_init_timeout_ms,
            "WA_AUTO_BIND_FIRST_GROUP": self.wa_auto_bind_first_group,
            "WA_PAIRING_PHONE": self.wa_pairing_phone,
            "DESKTOP_ACTIONS_ENABLED": self.desktop_actions_enabled,
        }
