// Agent Chat Room client.
// Nothing about the room is shown until the server accepts the token.
// The token only ever travels in an Authorization header, never in a URL.
"use strict";

const PAGE = 50;          // newest messages loaded when a channel opens
const MAX_DOM = 200;      // most messages kept on screen per channel
const ACTIVE_JOB = new Set(["queued", "running", "accepted"]);
// A job only moves forward. The live stream can beat the Send response,
// so an older copy of a job must never overwrite a newer one.
const JOB_STEP = { queued: 0, running: 1, accepted: 2 };

// Robot avatars, one per crew member, drawn on a 64x64 grid.
// They use classes only (no style attributes) because the page CSP blocks inline styles.
// Colors come from the agent's --who color in app.css. Shared parts:
//   b-shell = tinted body with outline, b-ink = solid agent color, b-screen = dark visor,
//   b-eye / b-eye-line = lit eyes, blink = eyes that blink, beacon = light that pulses.
const ROBOTS = {
  // Chief of staff: headset with a mic boom, a beacon antenna and a collar.
  ari: `<path class="b-line" d="M32 16V9"/><circle class="b-ink beacon" cx="32" cy="7" r="3.5"/>
    <rect class="b-shell" x="28" y="46" width="8" height="7"/>
    <rect class="b-shell" x="13" y="16" width="38" height="32" rx="12"/>
    <rect class="b-screen" x="18" y="24" width="28" height="14" rx="7"/>
    <g class="blink"><circle class="b-eye" cx="26" cy="31" r="3"/><circle class="b-eye" cx="38" cy="31" r="3"/></g>
    <rect class="b-ink" x="8" y="24" width="6" height="14" rx="3"/>
    <path class="b-line" d="M11 38q1 7 11 6"/><circle class="b-ink" cx="23" cy="44" r="2.2"/>
    <path class="b-shell" d="M14 64v-5q0-7 9-7h18q9 0 9 7v5z"/><path class="b-line" d="M27 52l5 6 5-6"/>`,
  // Lead dev: round head, headphones with a status light, square glasses.
  claude: `<rect class="b-shell" x="28" y="46" width="8" height="7"/>
    <circle class="b-shell" cx="32" cy="31" r="18"/>
    <path class="b-line b-band" d="M12 31a20 20 0 0 1 40 0"/>
    <rect class="b-ink" x="7" y="25" width="7" height="14" rx="3.5"/><rect class="b-ink" x="50" y="25" width="7" height="14" rx="3.5"/>
    <circle class="b-eye beacon" cx="53.5" cy="32" r="1.7"/>
    <rect class="b-lens" x="18" y="24" width="12" height="11" rx="3"/><rect class="b-lens" x="34" y="24" width="12" height="11" rx="3"/>
    <path class="b-line" d="M30 28h4"/>
    <g class="blink"><circle class="b-eye" cx="24" cy="29.5" r="2.6"/><circle class="b-eye" cx="40" cy="29.5" r="2.6"/></g>
    <path class="b-line" d="M27 41q5 4 10 0"/>
    <path class="b-shell" d="M14 64v-5q0-6 9-6h18q9 0 9 6v5z"/>`,
  // Builder: wide square head, hard hat with a lamp, speaker mouth, rivets, broad shoulders.
  codex: `<rect class="b-shell" x="27" y="48" width="10" height="6"/>
    <rect class="b-shell" x="11" y="21" width="42" height="29" rx="5"/>
    <path class="b-ink" d="M13 21q0-14 19-14t19 14z"/><rect class="b-ink" x="7" y="18" width="50" height="5" rx="2.5"/>
    <path class="b-cut" d="M22 11v7M42 11v7"/><circle class="b-eye beacon" cx="32" cy="13" r="2.8"/>
    <g class="blink"><rect class="b-eye" x="18" y="29" width="9" height="7" rx="1.5"/><rect class="b-eye" x="37" y="29" width="9" height="7" rx="1.5"/></g>
    <rect class="b-ink" x="23" y="41" width="18" height="4.5" rx="2.25"/>
    <circle class="b-ink" cx="15.5" cy="45.5" r="1.5"/><circle class="b-ink" cx="48.5" cy="45.5" r="1.5"/>
    <path class="b-shell" d="M9 64v-6q0-5 6-5h34q6 0 6 5v6z"/>`,
  // Coder: a monitor for a head; its face is a prompt with a blinking cursor.
  cursor: `<rect class="b-shell" x="27" y="45" width="10" height="9"/>
    <rect class="b-shell" x="8" y="12" width="48" height="35" rx="6"/>
    <rect class="b-screen" x="13" y="17" width="38" height="25" rx="3"/>
    <path class="b-eye-line" d="M20 24l6 5-6 5"/><rect class="b-eye b-caret" x="30" y="32" width="11" height="3.5" rx="1"/>
    <circle class="b-ink beacon" cx="50" cy="44.5" r="1.4"/>
    <path class="b-shell" d="M14 64v-5q0-6 9-6h18q9 0 9 6v5z"/>`,
  // Creative: round head, tilted beret, happy eyes, blush and a sparkle.
  muse: `<rect class="b-shell" x="28" y="47" width="8" height="6"/>
    <circle class="b-shell" cx="32" cy="33" r="17"/>
    <ellipse class="b-ink" cx="29" cy="18" rx="18" ry="6" transform="rotate(-10 29 18)"/><circle class="b-ink" cx="28" cy="11" r="2.4"/>
    <path class="b-ink beacon" d="M53 4l1.6 4.4 4.4 1.6-4.4 1.6-1.6 4.4-1.6-4.4-4.4-1.6 4.4-1.6z"/>
    <g class="blink"><path class="b-eye-line" d="M22 33q4-5 8 0"/><path class="b-eye-line" d="M34 33q4-5 8 0"/></g>
    <circle class="b-blush" cx="21" cy="39" r="2.6"/><circle class="b-blush" cx="43" cy="39" r="2.6"/>
    <circle class="b-eye" cx="32" cy="42" r="2"/>
    <path class="b-shell" d="M15 64v-4q0-7 9-7h16q9 0 9 7v4z"/>`,
  // Standby: winged messenger helmet, sleepy eyes and a "z" that pulses.
  hermes: `<rect class="b-shell" x="28" y="47" width="8" height="6"/>
    <path class="b-ink" d="M15 30L3 22l3 7-5 1 6 4-3 3 11 1z"/><path class="b-ink" d="M49 30l12-8-3 7 5 1-6 4 3 3-11 1z"/>
    <rect class="b-shell" x="14" y="16" width="36" height="33" rx="16"/>
    <path class="b-ink" d="M14.5 29a17.5 13 0 0 1 35 0z"/>
    <g class="blink"><path class="b-eye-line" d="M21 36h8"/><path class="b-eye-line" d="M35 36h8"/></g>
    <path class="b-line" d="M29 43h6"/>
    <path class="b-line beacon" d="M51 7h6l-6 7h6"/>
    <path class="b-shell" d="M15 64v-4q0-7 9-7h16q9 0 9 7v4z"/>`,
  // Any other agent (echo, cli, new ones): a plain robot.
  default: `<path class="b-line" d="M32 17v-6"/><circle class="b-ink beacon" cx="32" cy="9" r="2.6"/>
    <rect class="b-shell" x="28" y="46" width="8" height="7"/>
    <rect class="b-shell" x="15" y="17" width="34" height="30" rx="7"/>
    <g class="blink"><circle class="b-eye" cx="25" cy="31" r="3.2"/><circle class="b-eye" cx="39" cy="31" r="3.2"/></g>
    <path class="b-line" d="M27 40h10"/>
    <path class="b-shell" d="M15 64v-4q0-7 9-7h16q9 0 9 7v4z"/>`,
  // The @all roll call: three small robots together.
  all: `<rect class="b-shell" x="2" y="27" width="20" height="18" rx="5"/><circle class="b-eye" cx="8.5" cy="36" r="2"/><circle class="b-eye" cx="15.5" cy="36" r="2"/>
    <rect class="b-shell" x="42" y="27" width="20" height="18" rx="5"/><circle class="b-eye" cx="48.5" cy="36" r="2"/><circle class="b-eye" cx="55.5" cy="36" r="2"/>
    <path class="b-line" d="M32 14V9"/><circle class="b-ink beacon" cx="32" cy="7" r="2.6"/>
    <rect class="b-shell" x="19" y="14" width="26" height="25" rx="7"/>
    <g class="blink"><circle class="b-eye" cx="27" cy="26" r="2.6"/><circle class="b-eye" cx="37" cy="26" r="2.6"/></g>
    <path class="b-shell" d="M7 64v-6q0-8 10-8h30q10 0 10 8v6z"/>`,
};
// end ROBOTS

const COLORED = new Set(["ari", "cursor", "claude", "codex", "muse", "hermes"]);

// Banner order for the crew lineup on the login screen. The gate has no room data,
// so these robots show no online or offline status until the token is accepted.
const GATE_CREW = ["ari", "cursor", "claude", "codex", "muse", "hermes"];

const state = {
  token: sessionStorage.getItem("roomToken") || "",
  room: roomFromHash(),
  rooms: [],
  stores: new Map(),     // room id -> { messages, ids, hasMore, loaded }
  unread: new Map(),     // room id -> count
  agents: [],
  jobs: new Map(),       // job id -> job (active only, every channel)
  partials: new Map(),   // job id -> streamed text so far
  finishedJobs: new Set(),
  approvals: [],         // pending, every channel, oldest first
  pinRequired: false,    // set from /api/health on entry
  stream: null,
  live: false,
  retryMs: 1000,
  newWhileAway: 0,
};

const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- helpers

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function agentClass(name) {
  const key = String(name || "").toLowerCase();
  return COLORED.has(key) ? `a-${key}` : "";
}

// mode: "lit" (online, glows and idles; crew cards and typing only),
// "glow" (online, glows but holds still; beside messages, approvals and commands, so a long chat stays cheap),
// "off" (offline, grey and still), or "still" (colored, no glow, status unknown).
function robotSvg(name, mode) {
  const key = String(name || "").toLowerCase();
  const shape = Object.hasOwn(ROBOTS, key) ? key : "default";
  return `<svg class="bot bot-${shape} ${mode}" viewBox="0 0 64 64" aria-hidden="true" focusable="false">${ROBOTS[shape]}</svg>`;
}

// Online means the agent's last probe said ready and it is switched on.
// Before the agent list loads we do not know, so callers treat it as online.
function isOnline(name) {
  const a = state.agents.find((x) => x.name === String(name || "").toLowerCase());
  if (!a) return state.agents.length === 0 || name === "all";
  return a.status === "ready" && a.enabled !== false;
}

// The robot for a still place (message, approval, command): glows when online, dims when not.
const presenceBot = (name) => robotSvg(name, isOnline(name) ? "glow" : "off");

// Small line icons for commands that are not about one agent.
const GLYPHS = {
  channel: `<path d="M9 4L7 20M17 4l-2 16M4 9h16M3 15h16"/>`,
  jump: `<path d="M12 4v15M6 13l6 6 6-6"/>`,
  approvals: `<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8.5 12.5l2.5 2.5 4.5-5"/>`,
  lock: `<rect x="5" y="11" width="14" height="9" rx="2.5"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>`,
};
const glyph = (key) => `<svg class="glyph" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${GLYPHS[key] || ""}</svg>`;

function renderGateCrew() {
  $("gate-crew").innerHTML = GATE_CREW.map((name) =>
    `<div class="crew-member a-${name}">${robotSvg(name, "lit")}<span>${name.toUpperCase()}</span></div>`).join("");
}

function parseTime(iso) {
  if (!iso) return NaN;
  return new Date(iso.endsWith("Z") ? iso : iso + "Z").getTime();
}

function timeLabel(iso) {
  const t = parseTime(iso);
  if (!Number.isFinite(t)) return "";
  const d = new Date(t);
  const today = new Date().toDateString() === d.toDateString();
  return today
    ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
    : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function clock(sinceIso) {
  const t = parseTime(sinceIso);
  const secs = Number.isFinite(t) ? Math.max(0, Math.round((Date.now() - t) / 1000)) : 0;
  return `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
}

function roomFromHash() {
  const m = location.hash.match(/^#\/([a-z0-9_-]+)$/i);
  return m ? m[1].toLowerCase() : "main";
}

function store(room) {
  if (!state.stores.has(room)) {
    state.stores.set(room, { messages: [], ids: new Set(), hasMore: false, loaded: false });
  }
  return state.stores.get(room);
}

let toastTimer = null;
function toast(text, ms = 2600) {
  const el = $("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, ms);
}

// ---------------------------------------------------------------- markdown
// Safe by construction: the whole text is HTML-escaped first, and only a small
// set of patterns is turned back into tags. Links must be http(s).

function renderMarkdown(src) {
  const slots = [];
  const keep = (html) => `\u0000${slots.push(html) - 1}\u0000`;
  // Put kept pieces back into a piece that is about to be kept (a link label with code in it).
  const unslot = (s) => s.replace(/\u0000(\d+)\u0000/g, (_, i) => slots[Number(i)]);
  // \u0000 marks a kept piece, so the source may never contain one of its own.
  let text = escapeHtml(src).replace(/\u0000/g, "");

  // Fenced code blocks: ```lang\n ... ```
  text = text.replace(/```([\w+.-]*)[ \t]*\n([\s\S]*?)```/g, (_, lang, code) => keep(
    `<div class="code"><div class="code-bar"><span>${lang || "code"}</span>` +
    `<button class="btn btn-ghost copy" type="button">Copy</button></div>` +
    `<pre><code>${code.replace(/\n$/, "")}</code></pre></div>`
  ));
  // Inline code
  text = text.replace(/`([^`\n]+)`/g, (_, code) => keep(`<code>${code}</code>`));

  const inline = (line) => line
    // URLs may not hold a \u0000 marker, or a kept link could land inside another href.
    .replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)\u0000]+)\)/g,
      (_, label, url) => keep(`<a href="${url}" target="_blank" rel="noopener noreferrer">${unslot(label)}</a>`))
    .replace(/(^|[\s(])(https?:\/\/[^\s<)\u0000]+)/g,
      (_, pre, url) => pre + keep(`<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`))
    .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*\w])\*([^*\n]+)\*(?!\w)/g, "$1<em>$2</em>")
    .replace(/(^|[^_\w])_([^_\n]+)_(?!\w)/g, "$1<em>$2</em>");

  const out = [];
  let list = null;      // "ul" | "ol" | null
  let para = [];
  const flushPara = () => { if (para.length) { out.push(`<p>${para.join("<br>")}</p>`); para = []; } };
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };

  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    let m;
    if (/^\u0000\d+\u0000$/.test(line.trim())) { flushPara(); closeList(); out.push(line.trim()); continue; }
    if (!line.trim()) { flushPara(); closeList(); continue; }
    if ((m = line.match(/^(#{1,3})\s+(.*)$/))) {
      flushPara(); closeList();
      const level = m[1].length + 2;   // # -> h3, so chat headings stay small
      out.push(`<h${level}>${inline(m[2])}</h${level}>`);
      continue;
    }
    if ((m = line.match(/^&gt;\s?(.*)$/))) { flushPara(); closeList(); out.push(`<blockquote>${inline(m[1])}</blockquote>`); continue; }
    if ((m = line.match(/^\s*[-*]\s+(.*)$/))) {
      flushPara();
      if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; }
      out.push(`<li>${inline(m[1])}</li>`);
      continue;
    }
    if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
      flushPara();
      if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; }
      out.push(`<li>${inline(m[1])}</li>`);
      continue;
    }
    closeList();
    para.push(inline(line));
  }
  flushPara(); closeList();
  let html = out.join("");
  // Put the kept pieces back in one pass. A marker inside a restored piece is not
  // expanded again, so one piece can never be pasted inside another's attribute.
  return unslot(html);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Plain http has no clipboard API on some browsers. Fall back to a hidden textarea.
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.className = "sr-only";
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch {}
    area.remove();
    return ok;
  }
}

// ---------------------------------------------------------------- api + auth

class AuthError extends Error {}

async function api(path, options = {}) {
  const headers = Object.assign({ Authorization: "Bearer " + state.token }, options.headers || {});
  if (options.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  const res = await fetch(path, Object.assign({}, options, { headers, cache: "no-store" }));
  if (res.status === 401) {
    lockOut("That token was not accepted. Enter the current room token.");
    throw new AuthError("unauthorized");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try { const data = await res.json(); detail = data.detail || detail; } catch {}
    throw new Error(detail);
  }
  return res.json();
}

// Forget the token and wipe everything the room rendered.
function lockOut(reason) {
  if (state.stream) state.stream.abort();
  state.stream = null;
  state.token = "";
  state.stores = new Map();
  state.unread = new Map();
  state.jobs = new Map();
  state.partials = new Map();
  state.approvals = [];
  state.agents = [];
  sessionStorage.removeItem("roomToken");
  for (const id of ["messages", "typing", "crew", "tabs", "approvals", "audit"]) $(id).innerHTML = "";
  $("app").hidden = true;
  $("gate").hidden = false;
  $("gate-error").textContent = reason || "";
  $("token-input").focus();
}

// ---------------------------------------------------------------- channels

function renderTabs() {
  $("tabs").innerHTML = state.rooms.map((r) => {
    const n = state.unread.get(r.id) || 0;
    const selected = r.id === state.room;
    return `<button class="tab" role="tab" type="button" data-room="${escapeHtml(r.id)}" aria-selected="${selected}">
      <span class="hash">#</span>${escapeHtml(r.id)}${n ? ` <span class="badge" aria-label="${n} unread">${n > 99 ? "99+" : n}</span>` : ""}</button>`;
  }).join("");
}

async function switchRoom(room) {
  if (!state.rooms.some((r) => r.id === room)) room = "main";
  state.room = room;
  state.unread.set(room, 0);
  state.newWhileAway = 0;
  if (location.hash !== `#/${room}`) history.replaceState(null, "", `#/${room}`);
  // On phones Enter makes a new line, so the hint only shows on keyboards.
  $("draft").placeholder = `Message #${room}`;
  renderTabs();
  const s = store(room);
  renderMessages(true);
  renderTyping();
  if (!s.loaded) await catchUp(room);
  loadAudit().catch(() => {});
}

// ---------------------------------------------------------------- messages

// An @all roll call reply is exactly "name · role · online|offline" (see roles.py).
const ROLL_CALL = /^([a-z0-9_-]+) · ([^·\n]{1,40}) · (online|offline)$/i;

// A roll call reply is drawn as one compact row: robot, name, role and a status pill.
// The robot shows the status from the moment of the roll call: glowing if it answered online, dim if not.
function rollCallHtml(m, match) {
  const online = match[3].toLowerCase() === "online";
  const mode = online ? "glow" : "off";
  return `<article class="msg agent roll ${agentClass(m.author)}" data-id="${escapeHtml(m.id)}" data-author="${escapeHtml(m.author)}" data-roll="${online ? "lit" : "off"}">
    <span class="avatar">${robotSvg(m.author, mode)}</span>
    <div class="roll-line"><b>${escapeHtml(m.author)}</b><span class="role">${escapeHtml(match[2])}</span>
      <span class="pill ${online ? "on" : "off"}">${online ? "online" : "offline"}</span>
      <time datetime="${escapeHtml(m.created_at)}">${escapeHtml(timeLabel(m.created_at))}</time></div>
  </article>`;
}

// "claude suggested @codex": an agent cannot start claude or codex by itself.
// The operator taps Run, which posts an operator message that starts it.
function suggestionHtml(sg) {
  if (!sg) return "";
  if (sg.status !== "pending") return `<p class="suggest-done">Started @${escapeHtml(sg.agent_name)}</p>`;
  return `<div class="actions suggest"><button class="btn btn-approve btn-run" type="button" data-run="${escapeHtml(sg.id)}">Run @${escapeHtml(sg.agent_name)}</button></div>`;
}

// Mark a suggestion as run on its stored note and redraw that one message.
function applySuggestion(sg) {
  if (!sg) return;
  const s = store(sg.room_id || "main");
  const m = s.messages.find((x) => x.id === sg.note_message_id);
  if (!m) return;
  m.suggestion = sg;
  const el = sg.room_id === state.room ? $("messages").querySelector(`[data-id="${CSS.escape(m.id)}"]`) : null;
  if (el) el.outerHTML = messageHtml(m, false);
}

async function runSuggestion(id) {
  const data = await api(`/api/suggestions/${encodeURIComponent(id)}/run`, { method: "POST", body: "{}" });
  applySuggestion(data.suggestion);
  toast(`Started @${data.suggestion.agent_name}.`);
}

function messageHtml(m, reveal) {
  const kind = m.author_kind || "human";
  if (kind === "agent") {
    const roll = String(m.body || "").match(ROLL_CALL);
    if (roll && roll[1].toLowerCase() === String(m.author).toLowerCase()) return rollCallHtml(m, roll);
  }
  const color = kind === "agent" ? agentClass(m.author) : "";
  const body = kind === "system" ? `<p>${escapeHtml(m.body)}</p>${suggestionHtml(m.suggestion)}` : renderMarkdown(m.body);
  // Agent messages carry the agent's robot: it glows while the agent is online and dims when it is not.
  // It never animates, so 200 messages cost nothing.
  const avatar = kind === "agent" ? `<span class="avatar">${robotSvg(m.author, isOnline(m.author) ? "glow" : "off")}</span>` : "";
  return `<article class="msg ${escapeHtml(kind)} ${color}${reveal ? " revealing" : ""}" data-id="${escapeHtml(m.id)}"${kind === "agent" ? ` data-author="${escapeHtml(m.author)}"` : ""}>${avatar}
    <div class="meta"><b>${escapeHtml(m.author)}</b><time datetime="${escapeHtml(m.created_at)}">${escapeHtml(timeLabel(m.created_at))}</time></div>
    <div class="body">${body}</div>
  </article>`;
}

// When the crew's status changes, relight or dim the robots already on screen.
// Roll call rows keep the status they answered with.
function refreshPresence() {
  document.querySelectorAll(".msg[data-author]:not(.roll) .avatar .bot").forEach((svg) => {
    const on = isOnline(svg.closest(".msg").dataset.author);
    svg.classList.toggle("glow", on);
    svg.classList.toggle("off", !on);
  });
}

function nearBottom() {
  const root = $("messages");
  return root.scrollHeight - root.scrollTop - root.clientHeight < 140;
}

function scrollToLatest() {
  const root = $("messages");
  root.scrollTop = root.scrollHeight;
  state.newWhileAway = 0;
  updateJump();
}

function updateJump() {
  const jump = $("jump");
  const away = !nearBottom();
  jump.hidden = !away;
  jump.textContent = state.newWhileAway ? `Jump to latest (${state.newWhileAway} new)` : "Jump to latest";
}

function renderMessages(stickToBottom) {
  const s = store(state.room);
  const root = $("messages");
  const older = s.hasMore ? `<button class="btn btn-ghost older" id="older" type="button">Load older messages</button>` : "";
  const empty = s.loaded && !s.messages.length ? `<div class="empty empty-room">${robotSvg("all", "still")}
    <p class="empty-title">Nothing in #${escapeHtml(state.room)} yet</p>
    <p>Mention an agent with @name, or open the command bar with Ctrl K.</p></div>` : "";
  root.innerHTML = older + empty + s.messages.map((m) => messageHtml(m, false)).join("");
  if (stickToBottom) scrollToLatest();
  updateJump();
}

// Keep at most MAX_DOM messages per channel. Older ones come back with "Load older".
function trimStore(s, room) {
  if (s.messages.length <= MAX_DOM) return;
  const drop = s.messages.splice(0, s.messages.length - MAX_DOM);
  drop.forEach((m) => s.ids.delete(m.id));
  s.hasMore = true;
  if (room === state.room) {
    drop.forEach((m) => $("messages").querySelector(`[data-id="${CSS.escape(m.id)}"]`)?.remove());
    if (!$("older")) $("messages").insertAdjacentHTML("afterbegin",
      `<button class="btn btn-ghost older" id="older" type="button">Load older messages</button>`);
  }
}

function addMessage(m, live) {
  if (!m) return;
  const room = m.room_id || "main";
  const s = store(room);
  if (s.ids.has(m.id)) return;
  s.ids.add(m.id);
  s.messages.push(m);

  // A finished reply replaces its typing bubble at once, before the job-done event lands.
  if (m.author_kind === "agent") {
    for (const j of state.jobs.values()) {
      if (j.agent_name === m.author && j.trigger_message_id === m.reply_to) {
        j.replied = true;
        state.partials.delete(j.id);
      }
    }
  }

  if (room !== state.room) {
    if (live && m.author_kind !== "human") state.unread.set(room, (state.unread.get(room) || 0) + 1);
    renderTabs();
    trimStore(s, room);
    return;
  }
  const stick = nearBottom();
  $("messages").querySelector(".empty")?.remove();
  const reveal = live && m.author_kind === "agent";
  $("messages").insertAdjacentHTML("beforeend", messageHtml(m, reveal));
  trimStore(s, room);
  if (stick) scrollToLatest();
  else if (live) { state.newWhileAway += 1; updateJump(); }
  renderTyping();
}

// Pull the newest page and merge it in. Runs on open and after every reconnect,
// so a reply that landed while the connection was down still shows up.
async function catchUp(room) {
  const s = store(room);
  const data = await api(`/api/rooms/${encodeURIComponent(room)}/messages?limit=${PAGE}`);
  const latest = data.messages || [];
  const firstKnown = latest.findIndex((m) => s.ids.has(m.id));
  let kept = [];
  if (firstKnown >= 0) {
    const anchor = s.messages.findIndex((m) => m.id === latest[firstKnown].id);
    kept = s.messages.slice(0, anchor);
    s.hasMore = s.hasMore || data.has_more;
  } else {
    s.hasMore = data.has_more;
  }
  const merged = kept.concat(latest);
  const changed = !s.loaded || merged.length !== s.messages.length || merged.some((m, i) => s.messages[i]?.id !== m.id);
  s.loaded = true;
  if (!changed) return;
  s.messages = merged;
  s.ids = new Set(merged.map((m) => m.id));
  if (room === state.room) renderMessages(nearBottom() || kept.length === 0);
}

async function loadOlder() {
  const s = store(state.room);
  if (!s.messages.length) return;
  const root = $("messages");
  const before = root.scrollHeight;
  const data = await api(`/api/rooms/${encodeURIComponent(state.room)}/messages?limit=${PAGE}&before=${encodeURIComponent(s.messages[0].id)}`);
  const older = (data.messages || []).filter((m) => !s.ids.has(m.id));
  older.forEach((m) => s.ids.add(m.id));
  s.messages = older.concat(s.messages);
  s.hasMore = data.has_more;
  renderMessages(false);
  root.scrollTop = root.scrollHeight - before;   // keep the reader's place
}

// ---------------------------------------------------------------- crew cards

function activeJobFor(agent) {
  let best = null;
  for (const j of state.jobs.values()) {
    if (j.agent_name === agent && (!best || j.status !== "queued")) best = j;
  }
  return best;
}

// Fixed left-to-right crew order; any other agents follow by name.
const CREW_ORDER = ["ari", "cursor", "claude", "codex", "muse", "hermes"];

function crewOrder(agents) {
  const rank = (name) => { const i = CREW_ORDER.indexOf(name); return i === -1 ? CREW_ORDER.length : i; };
  return [...agents].sort((x, y) => rank(x.name) - rank(y.name) || x.name.localeCompare(y.name));
}

function renderCrew() {
  const cards = [`<article class="card card-all a-all online">
      <button class="card-main" type="button" data-mention="all" title="Roll call: every agent reports name, role and status">
        <div class="face">${robotSvg("all", "lit")}</div>
        <div class="name"><span class="status-dot"></span>@ALL</div>
        <div class="role">roll call</div>
        <div class="doing">status check</div>
      </button></article>`];
  for (const a of crewOrder(state.agents)) {
    const online = a.status === "ready" && a.enabled !== false;
    const job = activeJobFor(a.name);
    let doing = online ? "idle" : (a.enabled === false ? "off" : "offline");
    if (a.display_only) doing = "display only";
    if (job) {
      const where = job.room_id !== state.room ? ` in #${escapeHtml(job.room_id)}` : "";
      doing = job.status === "queued"
        ? `<b>queued</b>${where}`
        : `<b>working</b>${where} <span class="timer" data-since="${escapeHtml(job.started_at || job.created_at)}">${clock(job.started_at || job.created_at)}</span>`;
    }
    cards.push(`<article class="card ${agentClass(a.name)} ${online ? "online" : "offline"}${job ? " busy" : ""}">
      <button class="card-main" type="button" ${a.display_only ? `title="${escapeHtml(a.name)} works outside this room"` : `data-mention="${escapeHtml(a.name)}" title="Mention @${escapeHtml(a.name)}${a.status_reason ? " (" + escapeHtml(a.status_reason) + ")" : ""}"`}>
        <div class="face">${robotSvg(a.name, online ? "lit" : "off")}</div>
        <div class="name"><span class="status-dot" aria-hidden="true"></span>${escapeHtml(a.name.toUpperCase())}<span class="sr-only">${online ? "online" : "offline"}</span></div>
        <div class="role">${escapeHtml(a.role || a.kind)}</div>
        <div class="doing">${doing}</div>
      </button>
      ${job ? `<button class="btn stop" type="button" data-stop="${escapeHtml(job.id)}" aria-label="Stop @${escapeHtml(a.name)}">Stop</button>` : ""}
    </article>`);
  }
  $("crew").innerHTML = cards.join("");
  updateCrewFades();
}

// Show a soft fade on whichever side of the crew strip has more cards.
function updateCrewFades() {
  const el = $("crew");
  const max = el.scrollWidth - el.clientWidth;
  el.classList.toggle("more-left", el.scrollLeft > 2);
  el.classList.toggle("more-right", max - el.scrollLeft > 2);
}

// A normal mouse wheel only scrolls up and down, so on the crew strip turn that
// into sideways scrolling. At either end the wheel goes back to the page.
function crewWheel(ev) {
  const el = ev.currentTarget;
  if (ev.ctrlKey || Math.abs(ev.deltaX) >= Math.abs(ev.deltaY)) return;
  const max = el.scrollWidth - el.clientWidth;
  if (max <= 0) return;
  const step = ev.deltaMode === 1 ? ev.deltaY * 32 : ev.deltaY;
  if ((step < 0 && el.scrollLeft <= 0) || (step > 0 && el.scrollLeft >= max - 1)) return;
  ev.preventDefault();
  el.scrollLeft += step;
}

// ---------------------------------------------------------------- typing + streamed drafts

function renderTyping() {
  const items = [...state.jobs.values()].filter((j) => j.room_id === state.room && !j.replied);
  $("typing").innerHTML = items.map((j) => {
    const draft = [...state.partials.values()].find((p) => p.job_id === j.id);
    const verb = j.status === "queued" ? "is queued" : "is typing";
    return `<div class="typing ${agentClass(j.agent_name)}" data-job="${escapeHtml(j.id)}">
      <div class="meta">${robotSvg(j.agent_name, "lit")}<b>${escapeHtml(j.agent_name)}</b><span>${verb}</span>
        ${j.status === "queued" ? "" : `<span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>`}
        <span class="timer" data-since="${escapeHtml(j.started_at || j.created_at)}">${clock(j.started_at || j.created_at)}</span></div>
      ${draft ? `<div class="draft body">${renderMarkdown(draft.text)}</div>` : ""}
    </div>`;
  }).join("");
}

function tickTimers() {
  document.querySelectorAll(".timer[data-since]").forEach((el) => { el.textContent = clock(el.dataset.since); });
}
setInterval(() => { if (state.jobs.size) tickTimers(); }, 1000);

function trackJob(job) {
  if (!job || state.finishedJobs.has(job.id)) return;
  if (ACTIVE_JOB.has(job.status)) {
    const known = state.jobs.get(job.id);
    if (known && JOB_STEP[known.status] > JOB_STEP[job.status]) return;   // stale copy
    state.jobs.set(job.id, job);
  } else {
    state.finishedJobs.add(job.id);
    state.jobs.delete(job.id);
    state.partials.delete(job.id);
  }
  renderCrew();
  renderTyping();
}

async function loadJobs() {
  const lists = await Promise.all(state.rooms.map((r) =>
    api(`/api/rooms/${encodeURIComponent(r.id)}/jobs`).then((d) => d.jobs || []).catch(() => [])));
  const all = lists.flat();
  all.filter((j) => !ACTIVE_JOB.has(j.status)).forEach((j) => state.finishedJobs.add(j.id));
  state.jobs = new Map(all.filter((j) => ACTIVE_JOB.has(j.status)).map((j) => [j.id, j]));
  renderCrew();
  renderTyping();
}

async function stopJob(jobId) {
  const job = state.jobs.get(jobId);
  await api(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST", body: JSON.stringify({ decided_by: "operator" }) });
  toast(`Stopping @${job ? job.agent_name : "agent"}`);
}

// ---------------------------------------------------------------- approvals + audit

function renderApprovals() {
  const items = state.approvals;
  const n = items.length;
  for (const id of ["approvals-count", "rail-count"]) {
    $(id).textContent = String(n);
    $(id).classList.toggle("hot", n > 0);
  }
  $("approvals").innerHTML = n ? items.map((a) => `
    <article class="approval ${agentClass(a.agent_name)}">
      <div class="approval-head">${presenceBot(a.agent_name)}
        <div><div class="what">${escapeHtml(a.summary)}</div>
        <div class="from"><b>${escapeHtml(a.agent_name || "agent")}</b> wants to ${escapeHtml(a.action_type)} in #${escapeHtml(a.room_id)}, <time>${escapeHtml(timeLabel(a.created_at))}</time></div></div>
      </div>
      ${state.pinRequired ? `<label class="pin-label" for="pin-${escapeHtml(a.id)}">Approver PIN</label>
      <input class="pin" id="pin-${escapeHtml(a.id)}" type="password" inputmode="numeric" autocomplete="off" maxlength="64" data-id="${escapeHtml(a.id)}" placeholder="Enter the PIN to approve">` : ""}
      <div class="actions">
        <button class="btn btn-approve" type="button" data-act="approve" data-id="${escapeHtml(a.id)}">Approve</button>
        <button class="btn btn-reject" type="button" data-act="reject" data-id="${escapeHtml(a.id)}">Reject</button>
      </div>
    </article>`).join("") : `<div class="empty empty-rail">${glyph("approvals")}<p class="empty-title">Nothing is waiting for you</p>
      <p>Agents ask here before any outbound action.</p></div>`;
}

async function loadApprovals() {
  const data = await api("/api/approvals?status=pending");
  state.approvals = data.approvals || [];
  renderApprovals();
}

// When the server requires it, approve needs the approver PIN, typed for each approval.
// Otherwise the room token is enough. Reject needs only the room token.
// The PIN is sent once and never stored in the browser.
async function decide(id, act, pin = "") {
  const body = act === "approve" ? JSON.stringify({ pin }) : "{}";
  await api(`/api/approvals/${encodeURIComponent(id)}/${act}`, { method: "POST", body });
  toast(act === "approve" ? "Approved. It was recorded only; nothing was sent." : "Rejected.");
  await loadApprovals();
}

// "Approve next" from the command bar opens the approvals and puts the cursor in that PIN box.
function focusPin(id) {
  openRail();
  $("approvals").querySelector(`input.pin[data-id="${CSS.escape(id)}"]`)?.focus();
}

function renderAudit(events) {
  $("audit").innerHTML = events.length ? events.map((e) =>
    `<div class="audit-item"><b>${escapeHtml(e.event_type)}</b> by ${escapeHtml(e.actor)}<br>${escapeHtml(timeLabel(e.created_at))}</div>`
  ).join("") : `<p class="empty">No events yet.</p>`;
}

const loadAudit = () => api(`/api/rooms/${encodeURIComponent(state.room)}/audit?limit=40`).then((d) => renderAudit(d.events || []));
const loadAgents = () => api("/api/rooms/main/agents").then((d) => {
  state.agents = d.agents || [];
  renderCrew();
  refreshPresence();
  renderApprovals();
});

let auditTimer = null;
function auditSoon() {
  if (auditTimer || !$("rail").offsetParent && !document.querySelector(".audit[open]")) return;
  auditTimer = setTimeout(() => { auditTimer = null; loadAudit().catch(() => {}); }, 1000);
}

// ---------------------------------------------------------------- live stream
// fetch() instead of EventSource so the token goes in a header, never in the URL.

function markLive(live) {
  state.live = live;
  $("live").classList.toggle("on", live);
  $("live-label").textContent = live ? "live" : "reconnecting";
}

function handleEvent(type, data) {
  if (type === "hello") {
    markLive(true);
    state.retryMs = 1000;
    // Fill anything missed while disconnected, in every channel already opened.
    for (const [room, s] of state.stores) if (s.loaded) catchUp(room).catch(() => {});
    loadJobs().catch(() => {});
    loadApprovals().catch(() => {});
    loadAgents().catch(() => {});
  } else if (type === "message") {
    addMessage(data.message, true);
    auditSoon();
  } else if (type === "job") {
    trackJob(data.job);
  } else if (type === "partial") {
    const p = data.partial;
    if (p && state.jobs.has(p.job_id)) { state.partials.set(p.job_id, p); renderTyping(); }
  } else if (type === "suggestion") {
    applySuggestion(data.suggestion);
  } else if (type === "approval") {
    loadApprovals().catch(() => {});
    auditSoon();
  }
}

async function connectStream() {
  if (state.stream) state.stream.abort();
  const ctrl = new AbortController();
  state.stream = ctrl;
  try {
    const res = await fetch("/api/events", {
      headers: { Authorization: "Bearer " + state.token, Accept: "text/event-stream" },
      cache: "no-store",
      signal: ctrl.signal,
    });
    if (res.status === 401) { lockOut("That token was not accepted. Enter the current room token."); return; }
    if (!res.ok || !res.body) throw new Error("stream " + res.status);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let cut;
      while ((cut = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, cut);
        buf = buf.slice(cut + 2);
        let type = "message", data = "";
        for (const line of chunk.split("\n")) {
          if (line.startsWith("event:")) type = line.slice(6).trim();
          else if (line.startsWith("data:")) data += line.slice(5).trim();
        }
        try { handleEvent(type, data ? JSON.parse(data) : {}); } catch {}
      }
    }
  } catch {
    if (ctrl.signal.aborted) return;
  }
  if (state.stream !== ctrl || !state.token) return;
  // The stream dropped. Retry with backoff; the hello handler fills any gap.
  markLive(false);
  const wait = state.retryMs;
  state.retryMs = Math.min(state.retryMs * 2, 10000);
  setTimeout(() => { if (state.stream === ctrl && state.token) connectStream(); }, wait);
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && state.token) {
    catchUp(state.room).catch(() => {});
    if (!state.live) connectStream();
  }
});
window.addEventListener("online", () => { if (state.token) connectStream(); });

// ---------------------------------------------------------------- sending

async function send(text) {
  const body = (text ?? $("draft").value).trim();
  if (!body) return;
  if (text === undefined) { $("draft").value = ""; autosize(); }
  try {
    // Returns as soon as the message is saved. Replies arrive on the live stream.
    const result = await api(`/api/rooms/${encodeURIComponent(state.room)}/messages`, {
      method: "POST",
      body: JSON.stringify({ author: "operator", body }),
    });
    addMessage(result.message, false);
    (result.replies || []).forEach((m) => addMessage(m, true));
    (result.jobs || []).forEach(trackJob);
    if (result.hint) toast(result.hint, 6000);
    scrollToLatest();
  } catch (err) {
    if (!(err instanceof AuthError)) {
      if (text === undefined) $("draft").value = body;
      toast(`Not sent: ${err.message}`);
    }
  }
}

function autosize() {
  const d = $("draft");
  d.style.height = "auto";
  d.style.height = Math.min(d.scrollHeight, 180) + "px";
}

function insertMention(name) {
  const draft = $("draft");
  const tag = "@" + name;
  if (!new RegExp(`(^|\\s)${tag}(\\s|$)`, "i").test(draft.value)) {
    draft.value = (draft.value ? draft.value.replace(/\s*$/, " ") : "") + tag + " ";
  }
  autosize();
  draft.focus();
}

// ---------------------------------------------------------------- command bar (Ctrl+K)

let paletteItems = [];
let paletteIndex = 0;

function commands() {
  // bot: the agent whose robot leads the row. icon: a line icon for rows about no one agent.
  const list = [{ label: "Roll call: @all", hint: "status of every agent", bot: "all", run: () => send("@all") }];
  for (const j of state.jobs.values()) {
    list.push({ label: `Stop @${j.agent_name}`, hint: `${j.status} in #${j.room_id} ${clock(j.started_at || j.created_at)}`, bot: j.agent_name, run: () => stopJob(j.id) });
  }
  const next = state.approvals[0];
  if (next) {
    list.push({ label: `Approve next: ${next.summary}`, hint: `${state.approvals.length} waiting${state.pinRequired ? ", needs PIN" : ""}`, bot: next.agent_name, run: () => (state.pinRequired ? focusPin(next.id) : decide(next.id, "approve").catch((err) => { if (!(err instanceof AuthError)) toast(err.message); })) });
    list.push({ label: `Reject next: ${next.summary}`, hint: next.agent_name || "", bot: next.agent_name, run: () => decide(next.id, "reject") });
  }
  for (const r of state.rooms) {
    if (r.id !== state.room) list.push({ label: `Go to #${r.id}`, hint: "channel", icon: "channel", run: () => switchRoom(r.id) });
  }
  for (const a of crewOrder(state.agents)) {
    if (a.enabled !== false && !a.display_only) list.push({ label: `Mention @${a.name}`, hint: a.role || "", bot: a.name, run: () => insertMention(a.name) });
  }
  list.push({ label: "Jump to latest", hint: "", icon: "jump", run: scrollToLatest });
  list.push({ label: "Show approvals", hint: "", icon: "approvals", run: openRail });
  list.push({ label: "Lock the room", hint: "forget the token here", icon: "lock", run: () => lockOut("") });
  return list;
}

function renderPalette() {
  const q = $("palette-input").value.trim().toLowerCase();
  paletteItems = commands().filter((c) => !q || (c.label + " " + c.hint).toLowerCase().includes(q));
  paletteIndex = Math.min(paletteIndex, Math.max(0, paletteItems.length - 1));
  $("palette-list").innerHTML = paletteItems.length ? paletteItems.map((c, i) => {
    const lead = c.bot ? presenceBot(c.bot) : glyph(c.icon);
    return `<li role="option" data-i="${i}" aria-selected="${i === paletteIndex}" class="${c.bot ? agentClass(c.bot) || (c.bot === "all" ? "a-all" : "") : ""}">
      <span class="cmd-icon">${lead}</span><span class="cmd-label">${escapeHtml(c.label)}</span><span class="hint">${escapeHtml(c.hint)}</span></li>`;
  }).join("") : `<li class="empty">No command matches. Try a channel name or an agent.</li>`;
  $("palette-list").querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
}

function openPalette() {
  if ($("app").hidden) return;
  paletteIndex = 0;
  $("palette-input").value = "";
  renderPalette();
  $("palette").showModal();
  $("palette-input").focus();
}

function runPalette(i) {
  const item = paletteItems[i];
  $("palette").close();
  if (item) Promise.resolve(item.run()).catch((err) => { if (!(err instanceof AuthError)) toast(err.message); });
}

// ---------------------------------------------------------------- rail sheet (phones)

function openRail() { $("rail").classList.add("open"); $("rail-close").focus(); }
function closeRail() { $("rail").classList.remove("open"); }

// ---------------------------------------------------------------- entry

async function enter() {
  // Nothing renders until the server accepts the token.
  const health = await api("/api/health");
  state.pinRequired = Boolean(health && health.approver_pin_required);
  const rooms = await api("/api/rooms");
  state.rooms = rooms.rooms || [];
  $("gate").hidden = true;
  $("app").hidden = false;
  $("gate-error").textContent = "";
  await Promise.all([loadAgents(), loadApprovals()]);
  await switchRoom(state.room);
  await loadJobs();
  connectStream();
}

function wire() {
  renderGateCrew();
  $("gate-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    state.token = $("token-input").value.trim();
    $("token-input").value = "";
    $("gate-error").textContent = "";
    try {
      await enter();
      sessionStorage.setItem("roomToken", state.token);
    } catch (err) {
      if (!(err instanceof AuthError)) lockOut(`Could not open the room: ${err.message}`);
    }
  });

  $("composer").addEventListener("submit", (ev) => { ev.preventDefault(); send(); });
  $("draft").addEventListener("input", autosize);
  $("draft").addEventListener("keydown", (ev) => {
    const touch = matchMedia("(pointer: coarse)").matches;
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey || (!ev.shiftKey && !touch && !ev.isComposing))) {
      ev.preventDefault();
      send();
    }
  });

  $("tabs").addEventListener("click", (ev) => {
    const tab = ev.target.closest("[data-room]");
    if (tab) switchRoom(tab.dataset.room).catch(() => {});
  });
  window.addEventListener("hashchange", () => { if (state.token) switchRoom(roomFromHash()).catch(() => {}); });

  $("crew").addEventListener("wheel", crewWheel, { passive: false });
  $("crew").addEventListener("scroll", updateCrewFades, { passive: true });
  window.addEventListener("resize", updateCrewFades);
  $("crew").addEventListener("click", (ev) => {
    const stop = ev.target.closest("[data-stop]");
    if (stop) {
      stop.disabled = true;
      stopJob(stop.dataset.stop).catch((err) => { stop.disabled = false; if (!(err instanceof AuthError)) toast(err.message); });
      return;
    }
    const card = ev.target.closest("[data-mention]");
    if (card) insertMention(card.dataset.mention);
  });

  $("messages").addEventListener("click", async (ev) => {
    if (ev.target.id === "older") {
      ev.target.disabled = true;
      loadOlder().catch(() => { ev.target.disabled = false; });
      return;
    }
    const run = ev.target.closest("button[data-run]");
    if (run) {
      run.disabled = true;
      runSuggestion(run.dataset.run).catch((err) => {
        run.disabled = false;
        if (!(err instanceof AuthError)) toast(err.message);
      });
      return;
    }
    const copy = ev.target.closest(".copy");
    if (copy) {
      const code = copy.closest(".code").querySelector("code").textContent;
      const ok = await copyText(code);
      copy.textContent = ok ? "Copied" : "Copy failed";
      setTimeout(() => { copy.textContent = "Copy"; }, 1500);
    }
  });
  $("messages").addEventListener("scroll", () => {
    if (nearBottom()) state.newWhileAway = 0;
    updateJump();
  }, { passive: true });
  $("jump").addEventListener("click", scrollToLatest);

  const decideFromCard = (btn) => {
    const card = btn.closest(".approval");
    const input = card.querySelector("input.pin");
    const pin = input ? input.value.trim() : "";
    if (btn.dataset.act === "approve" && state.pinRequired && !pin) {
      toast("Enter the approver PIN to approve.");
      input?.focus();
      return;
    }
    if (input) input.value = "";
    card.querySelectorAll(".actions button").forEach((b) => { b.disabled = true; });
    decide(btn.dataset.id, btn.dataset.act, pin).catch((err) => {
      card.querySelectorAll(".actions button").forEach((b) => { b.disabled = false; });
      if (!(err instanceof AuthError)) toast(err.message);
      if (btn.dataset.act === "approve") input?.focus();
    });
  };
  $("approvals").addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-act]");
    if (btn) decideFromCard(btn);
  });
  $("approvals").addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter" || !ev.target.matches("input.pin")) return;
    ev.preventDefault();
    decideFromCard(ev.target.closest(".approval").querySelector('button[data-act="approve"]'));
  });
  $("approvals-toggle").addEventListener("click", openRail);
  $("rail-close").addEventListener("click", closeRail);

  $("open-palette").addEventListener("click", openPalette);
  document.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") { ev.preventDefault(); openPalette(); }
    if (ev.key === "Escape") closeRail();
  });
  $("palette-input").addEventListener("input", () => { paletteIndex = 0; renderPalette(); });
  $("palette-input").addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown") { ev.preventDefault(); paletteIndex = Math.min(paletteIndex + 1, paletteItems.length - 1); renderPalette(); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); paletteIndex = Math.max(paletteIndex - 1, 0); renderPalette(); }
    else if (ev.key === "Enter") { ev.preventDefault(); runPalette(paletteIndex); }
  });
  $("palette-list").addEventListener("click", (ev) => {
    const li = ev.target.closest("[data-i]");
    if (li) runPalette(Number(li.dataset.i));
  });
  $("palette").addEventListener("click", (ev) => { if (ev.target === $("palette")) $("palette").close(); });

  // Installable app. Browsers only allow service workers on https or localhost.
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  if (state.token) enter().catch((err) => { if (!(err instanceof AuthError)) lockOut(""); });
  else $("token-input").focus();
}

wire();
