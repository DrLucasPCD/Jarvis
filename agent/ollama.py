from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, urlunparse
from urllib.request import Request, urlopen


@dataclass(slots=True)
class InstallResult:
    ok: bool
    message: str


def _tags_url_from_generate_endpoint(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    path = parsed.path or ""
    if path.endswith("/generate"):
        path = path[: -len("/generate")] + "/tags"
    elif path.endswith("/api"):
        path = path + "/tags"
    elif "/api/" in path:
        head = path.split("/api/", 1)[0]
        path = head + "/api/tags"
    else:
        path = "/api/tags"
    return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))


def list_ollama_models(endpoint: str, timeout_sec: int = 5) -> list[str]:
    url = _tags_url_from_generate_endpoint(endpoint)
    req = Request(url, method="GET")
    try:
        with urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return []

    models = []
    for item in data.get("models", []):
        name = str(item.get("name", "")).strip()
        if name:
            models.append(name)
    return models


def pick_llama_model(installed_models: list[str], configured: str) -> str:
    if not installed_models:
        return configured

    normalized = {m.lower(): m for m in installed_models}
    if configured and configured.lower() in normalized:
        return normalized[configured.lower()]

    llama = [m for m in installed_models if "llama" in m.lower()]
    if llama:
        return llama[0]

    return installed_models[0]


def install_ollama_model(model_name: str, timeout_sec: int = 1800) -> InstallResult:
    model_name = model_name.strip()
    if not model_name:
        return InstallResult(ok=False, message="Nome de modelo vazio.")

    try:
        run = subprocess.run(
            ["ollama", "pull", model_name],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
    except FileNotFoundError:
        return InstallResult(ok=False, message="Comando 'ollama' não encontrado no sistema.")
    except subprocess.TimeoutExpired:
        return InstallResult(ok=False, message="Download excedeu o tempo limite.")

    if run.returncode == 0:
        return InstallResult(ok=True, message=f"Modelo {model_name} instalado com sucesso.")

    err = (run.stderr or run.stdout or "falha desconhecida").strip()
    return InstallResult(ok=False, message=f"Falha ao instalar {model_name}: {err}")
