# Jarvis - Instalação simples (sem terminal)

## Para qualquer usuário (duplo clique)
1. No Finder, abra a pasta:
`/Users/drlucas/Documents/New project`
2. Dê duplo clique em:
`Jarvis.app`
3. O navegador abrirá o painel Quickstart automaticamente.
   - Se não abrir, verifique o log em:
   `~/Library/Logs/Jarvis/quickstart.log`
4. No painel:
- Clique em `1) Instalar dependências`
- Clique em `2) Iniciar Jarvis`
- Escaneie o QR do WhatsApp
- Converse no grupo `Jarvis`

### Alternativa técnica
- Se preferir script direto, continue usando `Jarvis.command`.

## Painel Quickstart
O painel permite:
- Configurar tudo no `.env`
- Detectar modelos LLaMA já instalados via Ollama
- Baixar modelo LLaMA sem terminal
- Iniciar/parar serviços com um clique
- Ver logs de status
- Ativar/desativar ações locais do Mac via `DESKTOP_ACTIONS_ENABLED`

## Requisitos
- Python 3 instalado
- Node.js instalado
- Ollama instalado (para modelo local)
- WhatsApp em um celular para escanear QR

## Grupo WhatsApp
- O bot responde apenas no grupo definido em `WA_GROUP_NAME`.
- Padrão: `Jarvis`.

## Ações locais no Mac (novo)
Com `DESKTOP_ACTIONS_ENABLED=true`, o Jarvis executa comandos locais simples:
- `abra o Safari`
- `abra uma aba no Safari`
- `abra uma aba no Safari com https://openai.com`
- `abra o app Notes`

Se o macOS bloquear automação, permita em:
`Ajustes do Sistema > Privacidade e Segurança > Automação`

## Modo técnico (opcional)
```bash
cd "/Users/drlucas/Documents/New project"
python3 main.py --mode quickstart
```
# Jarvis
