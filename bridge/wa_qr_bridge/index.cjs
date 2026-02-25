#!/usr/bin/env node
"use strict";

const fs = require("fs");
const path = require("path");
const qrcode = require("qrcode-terminal");
const { Client, LocalAuth } = require("whatsapp-web.js");
require("dotenv").config({ path: path.resolve(process.cwd(), ".env") });

const BRIDGE_URL = (process.env.BRIDGE_URL || "http://127.0.0.1:8899/bridge/message").trim();
const BRIDGE_TOKEN = (process.env.BRIDGE_TOKEN || "").trim();
const WA_GROUP_NAME = (process.env.WA_GROUP_NAME || "Jarvis").trim();
const WA_HEADLESS = ((process.env.WA_HEADLESS || "false").trim().toLowerCase() === "true");
const WA_FORCE_HEADLESS = ((process.env.WA_FORCE_HEADLESS || "false").trim().toLowerCase() === "true");
const WA_CHAT_QUERY_TIMEOUT_MS = parseInt(process.env.WA_CHAT_QUERY_TIMEOUT_MS || "120000", 10);
const WA_PROTOCOL_TIMEOUT_MS = parseInt(process.env.WA_PROTOCOL_TIMEOUT_MS || "180000", 10);
const WA_INIT_TIMEOUT_MS = parseInt(process.env.WA_INIT_TIMEOUT_MS || "180000", 10);
const WA_AUTO_BIND_FIRST_GROUP = ((process.env.WA_AUTO_BIND_FIRST_GROUP || "false").trim().toLowerCase() === "true");
const WA_STARTUP_TARGET = (process.env.WA_STARTUP_TARGET || "").trim();
const WA_STARTUP_MESSAGE = (process.env.WA_STARTUP_MESSAGE || "Agente conectado via QR.").trim();

const bridgeDir = __dirname;
const statusPath = path.join(bridgeDir, "runtime_status.json");

let targetGroupId = "";
let startupSent = false;
let scanRetryRunning = false;
let didReady = false;

function log(msg) {
  console.log(`[bridge-node] ${msg}`);
}

function nowIso() {
  return new Date().toISOString();
}

function readStatus() {
  try {
    if (!fs.existsSync(statusPath)) return {};
    return JSON.parse(fs.readFileSync(statusPath, "utf8"));
  } catch (_err) {
    return {};
  }
}

function writeStatus(patch) {
  const curr = readStatus();
  const next = Object.assign({}, curr, patch, { ts: nowIso() });
  fs.writeFileSync(statusPath, JSON.stringify(next, null, 2));
}

function parseBool(value, fallback) {
  if (typeof value !== "string") return fallback;
  const v = value.trim().toLowerCase();
  if (v === "true") return true;
  if (v === "false") return false;
  return fallback;
}

function normalizeName(name) {
  return String(name || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function withTimeout(promise, timeoutMs, label) {
  let timeoutId;
  const timeoutPromise = new Promise((_, reject) => {
    timeoutId = setTimeout(() => {
      reject(new Error(`Timeout em ${label} (${timeoutMs}ms)`));
    }, timeoutMs);
  });
  return Promise.race([promise, timeoutPromise]).finally(() => clearTimeout(timeoutId));
}

function resolveSessionPath() {
  const raw = (process.env.WA_SESSION_DIR || ".wwebjs_auth").trim() || ".wwebjs_auth";
  if (path.isAbsolute(raw)) return raw;
  return path.resolve(bridgeDir, raw);
}

function buildClient() {
  const sessionPath = resolveSessionPath();
  fs.mkdirSync(sessionPath, { recursive: true });

  const chromeEnv = (process.env.WA_CHROME_EXECUTABLE || process.env.PUPPETEER_EXECUTABLE_PATH || "").trim();
  const chromeFromSystem = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"
  ].find((p) => fs.existsSync(p));
  const chromePath = chromeEnv || chromeFromSystem || undefined;
  const configuredHeadless = parseBool(process.env.WA_HEADLESS, WA_HEADLESS);
  const useHeadless = WA_FORCE_HEADLESS ? true : configuredHeadless;

  writeStatus({
    state: "starting",
    error: "",
    warning: "",
    groupId: "",
    sessionPath,
    headless: useHeadless,
    chrome: chromePath || ""
  });
  log(`Sessao: ${sessionPath}`);
  if (WA_FORCE_HEADLESS && !configuredHeadless) {
    log("WA_HEADLESS=false ignorado (WA_FORCE_HEADLESS=true). Usando headless no Quickstart.");
  }
  log(`Headless: ${useHeadless ? "true" : "false"}`);
  if (chromePath) log(`Chrome: ${chromePath}`);

  return new Client({
    authStrategy: new LocalAuth({ dataPath: sessionPath }),
    puppeteer: {
      headless: useHeadless,
      executablePath: chromePath,
      args: [
        "--no-sandbox",
        "--disable-setuid-sandbox",
        "--disable-dev-shm-usage",
        "--disable-features=site-per-process"
      ]
    },
    webVersionCache: { type: "local" },
    takeoverOnConflict: true,
    takeoverTimeoutMs: 0,
    qrMaxRetries: 0
  });
}

async function postToBridge(payload, timeoutMs = 65000) {
  const body = JSON.stringify(payload);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const resp = await fetch(BRIDGE_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      signal: ctrl.signal
    });
    const text = await resp.text();
    if (!resp.ok) {
      throw new Error(`Bridge HTTP ${resp.status}: ${text.slice(0, 200)}`);
    }
    let data;
    try {
      data = JSON.parse(text);
    } catch (_err) {
      throw new Error(`Bridge retornou JSON invalido: ${text.slice(0, 200)}`);
    }
    return data;
  } finally {
    clearTimeout(timer);
  }
}

function pickGroupByName(groups, wantedName) {
  const wanted = normalizeName(wantedName);
  if (!wanted) return null;
  const exact = groups.find((g) => normalizeName(g.name) === wanted);
  if (exact) return exact;
  return groups.find((g) => {
    const name = normalizeName(g.name);
    return name.includes(wanted) || wanted.includes(name);
  }) || null;
}

function bindTargetGroup(chatId, chatName, source) {
  const groupId = String(chatId || "").trim();
  if (!groupId) return;
  if (targetGroupId && targetGroupId === groupId) return;
  targetGroupId = groupId;
  writeStatus({
    state: "ready",
    error: "",
    warning: "",
    groupId: targetGroupId,
    groupName: String(chatName || WA_GROUP_NAME || ""),
    bindSource: String(source || "")
  });
  log(`Grupo alvo definido (${source}): ${chatName || "(sem nome)"} (${targetGroupId})`);
}

async function discoverTargetGroup(client) {
  const wanted = WA_GROUP_NAME;
  const timeoutMs = Number.isFinite(WA_CHAT_QUERY_TIMEOUT_MS) ? WA_CHAT_QUERY_TIMEOUT_MS : 120000;
  writeStatus({ state: "searching_group", error: "", warning: "", groupId: targetGroupId || "" });
  const chats = await withTimeout(client.getChats(), timeoutMs, "buscar grupos");
  const groups = chats.filter((c) => c && c.isGroup);

  if (groups.length === 0) {
    targetGroupId = "";
    writeStatus({
      state: "ready_no_group",
      warning: "Nenhum grupo encontrado na conta WhatsApp.",
      groupId: ""
    });
    return false;
  }

  let target = pickGroupByName(groups, wanted);
  if (!target && WA_AUTO_BIND_FIRST_GROUP) {
    target = groups[0];
    log(`WA_AUTO_BIND_FIRST_GROUP=true: usando grupo ${target.name}`);
  }

  if (!target) {
    targetGroupId = "";
    writeStatus({
      state: "ready_no_group",
      warning: `Grupo '${wanted}' nao encontrado entre ${groups.length} grupos.`,
      groupId: ""
    });
    return false;
  }

  bindTargetGroup(target.id && target.id._serialized ? String(target.id._serialized) : "", target.name || wanted, "scan");
  writeStatus({ groupsCount: groups.length });
  return true;
}

async function ensureTargetGroupWithRetry(client) {
  if (scanRetryRunning) return;
  scanRetryRunning = true;
  try {
    while (true) {
      try {
        const found = await discoverTargetGroup(client);
        if (found) return;
      } catch (err) {
        const msg = err && err.message ? err.message : String(err);
        log(`Erro ao buscar grupos: ${msg}`);
        writeStatus({
          state: "ready_pending_group",
          error: "",
          warning: msg,
          groupId: targetGroupId || ""
        });
      }
      await new Promise((resolve) => setTimeout(resolve, 15000));
    }
  } finally {
    scanRetryRunning = false;
  }
}

async function sendStartupMessage(client) {
  if (startupSent) return;
  if (!WA_STARTUP_TARGET || !WA_STARTUP_MESSAGE) return;
  try {
    const chatId = WA_STARTUP_TARGET.includes("@")
      ? WA_STARTUP_TARGET
      : `${WA_STARTUP_TARGET.replace(/\D/g, "")}@c.us`;
    await client.sendMessage(chatId, WA_STARTUP_MESSAGE);
    startupSent = true;
    log(`Mensagem inicial enviada para ${chatId}`);
  } catch (err) {
    log(`Falha ao enviar mensagem inicial: ${err && err.message ? err.message : String(err)}`);
  }
}

const client = buildClient();

client.on("qr", (qr) => {
  writeStatus({ state: "qr", qr, error: "", warning: "", groupId: targetGroupId || "" });
  log("QR recebido. Escaneie com o WhatsApp.");
  qrcode.generate(qr, { small: true });
});

client.on("loading_screen", (percent, message) => {
  writeStatus({
    state: "loading",
    progress: String(percent ?? ""),
    loadingMessage: String(message ?? ""),
    error: ""
  });
});

client.on("authenticated", () => {
  writeStatus({ state: "authenticated", error: "" });
  log("Autenticado no WhatsApp.");
});

client.on("ready", async () => {
  didReady = true;
  writeStatus({ state: "ready_pending_group", error: "", warning: "" });
  log("WhatsApp QR bridge pronto.");
  ensureTargetGroupWithRetry(client).catch((err) => {
    const msg = err && err.message ? err.message : String(err);
    log(`Loop de busca de grupo encerrou: ${msg}`);
    writeStatus({ state: "ready_pending_group", error: "", warning: msg });
  });
  await sendStartupMessage(client);
});

client.on("auth_failure", (message) => {
  const msg = String(message || "auth_failure");
  writeStatus({ state: "auth_failure", error: msg });
  log(`Falha de autenticacao: ${msg}`);
});

client.on("disconnected", (reason) => {
  const msg = String(reason || "disconnected");
  writeStatus({ state: "disconnected", error: msg, warning: msg });
  log(`Desconectado: ${msg}`);
});

client.on("message", async (msg) => {
  try {
    if (!msg || msg.fromMe) return;
    const chat = await msg.getChat();
    if (!chat || !chat.isGroup) return;
    const fromId = String(chat.id && chat.id._serialized ? chat.id._serialized : "");
    const chatNameNorm = normalizeName(chat.name);
    const wantedNorm = normalizeName(WA_GROUP_NAME);

    if (targetGroupId && fromId !== targetGroupId) return;
    if (!targetGroupId) {
      if (wantedNorm && chatNameNorm === wantedNorm) {
        bindTargetGroup(fromId, chat.name || WA_GROUP_NAME, "incoming_message_name_match");
      } else if (WA_AUTO_BIND_FIRST_GROUP) {
        bindTargetGroup(fromId, chat.name || "", "incoming_message_first_group");
      } else {
        return;
      }
    }

    const text = String(msg.body || "").trim();
    if (!text) return;

    const payload = {
      token: BRIDGE_TOKEN,
      user_id: String(msg.author || msg.from || "unknown"),
      text,
      metadata: {
        chat_id: fromId,
        chat_name: chat.name || "",
        message_id: msg.id && msg.id.id ? msg.id.id : "",
        timestamp: msg.timestamp || 0
      }
    };

    const result = await postToBridge(payload);
    const responseText = String((result && result.response) || "").trim();
    if (responseText) {
      await msg.reply(responseText);
    }
  } catch (err) {
    const msg = err && err.message ? err.message : String(err);
    log(`Erro ao processar mensagem: ${msg}`);
    writeStatus({ state: "error", error: msg, warning: msg, groupId: targetGroupId || "" });
  }
});

const initTimer = setTimeout(() => {
  if (!didReady) {
    const msg = `Timeout de inicializacao (${WA_INIT_TIMEOUT_MS}ms)`;
    writeStatus({ state: "init_timeout", error: msg });
    log(msg);
  }
}, WA_INIT_TIMEOUT_MS);

async function shutdown() {
  clearTimeout(initTimer);
  try {
    await client.destroy();
  } catch (_err) {
    // noop
  }
  process.exit(0);
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
process.on("uncaughtException", (err) => {
  const msg = err && err.message ? err.message : String(err);
  log(`uncaughtException: ${msg}`);
  writeStatus({ state: "error", error: msg, warning: msg, groupId: targetGroupId || "" });
});
process.on("unhandledRejection", (reason) => {
  const msg = reason && reason.message ? reason.message : String(reason);
  log(`unhandledRejection: ${msg}`);
  writeStatus({ state: "error", error: msg, warning: msg, groupId: targetGroupId || "" });
});

(async () => {
  try {
    writeStatus({ state: "loading_lib", error: "", warning: "", groupId: "" });
    log("Carregando biblioteca whatsapp-web.js...");
    await withTimeout(client.initialize(), WA_PROTOCOL_TIMEOUT_MS, "inicializar WhatsApp");
  } catch (err) {
    const msg = err && err.message ? err.message : String(err);
    writeStatus({ state: "error", error: msg, warning: msg, groupId: targetGroupId || "" });
    log(`Erro fatal: ${msg}`);
    process.exit(1);
  }
})();
