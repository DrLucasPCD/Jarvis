# Jarvis - Arquitetura (MVP)

## Camadas
- Interface do usuário: Quickstart GUI (`agent/quickstart.py`)
- Interface WhatsApp QR: bridge Node (`bridge/wa_qr_bridge/index.js`)
- Bridge de integração: HTTP local (`agent/adapters/bridge_server.py`)
- Orquestrador cognitivo: (`agent/core/agent.py`)
- Router de modelos: local/cloud (`agent/router/model_router.py`)
- Memória e auditoria: SQLite/Postgres (`agent/memory/`)
- Skills: extensíveis (`agent/skills/`)

## Fluxo operacional sem terminal
1. Usuário abre `Jarvis.command`.
2. Quickstart abre no navegador.
3. Usuário configura e inicia pelo painel.
4. Bridge Python + bridge Node sobem via botão.
5. QR é exibido no terminal pelo bridge Node (Baileys).
6. Usuário escaneia QR e conversa no grupo `WA_GROUP_NAME`.

## Modelo local automático
- O sistema detecta modelos Ollama instalados.
- Prioriza automaticamente um modelo com `llama` no nome.
- Se não houver, Quickstart oferece download guiado do modelo.

## Segurança
- Token de bridge local opcional (`BRIDGE_TOKEN`)
- Modo WhatsApp Cloud com validação de assinatura (`X-Hub-Signature-256`) quando `WHATSAPP_APP_SECRET` está definido.
