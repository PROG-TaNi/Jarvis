// The phone's Jarvis: the same character and the same free AI models as the laptop (brain.json is made from config.yaml), asked
// through your own cloud, which adds the keys. It acts through tools.js; what needs your yes is decided there, never by the AI.
import { TOOLS, schemas, groupsFor, groupOf, MORE } from "./tools.js";

const STEPS = 6, STALL_MS = 15000, PICTURE_MS = 20000;

export class BrainDown extends Error {
  constructor(why, waitS) { super(why); this.why = why; this.waitS = waitS; }
}

// --- which model ------------------------------------------------------------------------------------------------

function rests() { try { return JSON.parse(localStorage.getItem("rests") || "{}"); } catch { return {}; } }
function rest(key, seconds, why) { const r = rests(); r[key] = { until: Date.now() + seconds * 1000, why }; localStorage.setItem("rests", JSON.stringify(r)); }
function resting(m) { const r = rests(), now = Date.now(); for (const k of [m.provider, m.key]) if (r[k] && r[k].until > now) return r[k]; return null; }

export function candidates(setup, { picture = false, private: secret = false } = {}) {
  const first = setup.talk_first || [];
  const usable = setup.models.filter((m) => (!picture || m.sees) && (!secret || setup.for_private.includes(m.provider)));
  const ready = usable.filter((m) => !resting(m));
  if (!picture) ready.sort((a, b) => (a.last_resort - b.last_resort) || ((first.includes(a.key) ? first.indexOf(a.key) : first.length) - (first.includes(b.key) ? first.indexOf(b.key) : first.length)));
  return ready.length ? ready : usable.filter((m) => resting(m)?.why === "down");
}

// --- one request, as it streams in -------------------------------------------------------------------------------

class ThinkFilter {
  constructor() { this.held = ""; this.thinking = false; }
  feed(text) {
    this.held += text;
    let out = "";
    for (;;) {
      const tag = this.thinking ? "</think>" : "<think>", at = this.held.indexOf(tag);
      if (at >= 0) { if (!this.thinking) out += this.held.slice(0, at); this.held = this.held.slice(at + tag.length); this.thinking = !this.thinking; continue; }
      let n = 0;
      for (let k = tag.length - 1; k > 0; k--) if (this.held.endsWith(tag.slice(0, k))) { n = k; break; }
      if (!this.thinking) out += this.held.slice(0, this.held.length - n);
      this.held = this.held.slice(this.held.length - n);
      return out;
    }
  }
  flush() { const r = this.thinking ? "" : this.held; this.held = ""; return r; }
}

function madeFor(provider, messages) {
  return messages.map((m) => {
    if (!m.tool_calls) return m;
    const calls = m.tool_calls.map((c, n) => {
      const { extra_content, ...rest } = c;
      const extra = provider === "gemini" ? extra_content || (n === 0 ? { google: { thought_signature: "skip_thought_signature_validator" } } : null) : null;
      return extra ? { ...rest, extra_content: extra } : rest;
    });
    return { ...(provider === "cloudflare" ? { content: "" } : {}), ...m, tool_calls: calls };
  });
}

async function* stream(pass, m, messages, { hindi, tools, onlyTalk, maxTokens, signal }) {
  const body = { model: m.id, messages: madeFor(m.provider, messages), stream: true, max_completion_tokens: maxTokens, ...m.params, ...(hindi ? m.params_hi : {}) };
  if (tools?.length) { body.tools = tools; if (onlyTalk) body.tool_choice = "none"; }
  const r = await fetch(`/api/ai/${m.provider}`, { method: "POST", headers: { Authorization: `Bearer ${pass}`, "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  if (!r.ok) { const e = new Error(`HTTP ${r.status}`); e.status = r.status; e.retry = Number(r.headers.get("Retry-After")) || 0; e.text = await r.text().catch(() => ""); throw e; }
  const reader = r.body.getReader(), dec = new TextDecoder(), think = new ThinkFilter(), calls = [];
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line.startsWith("data:")) continue;
      const data = line.slice(5).trim();
      if (data === "[DONE]") continue;
      let chunk;
      try { chunk = JSON.parse(data); } catch { continue; }
      if (chunk.error) { const e = new Error(chunk.error.message || "error"); e.status = chunk.error.code === 429 ? 429 : 500; throw e; }
      const delta = chunk.choices?.[0]?.delta;
      if (!delta) continue;
      for (const tc of delta.tool_calls || []) {
        let c = calls.find((x) => x.index === (tc.index ?? 0) && (!tc.id || !x.id || tc.id === x.id));
        if (!c) calls.push((c = { index: tc.index ?? 0, id: tc.id || "", name: "", args: "", extra: null }));
        c.id ||= tc.id || "";
        if (tc.function?.name) c.name += tc.function.name;
        if (tc.function?.arguments) c.args += tc.function.arguments;
        c.extra = tc.extra_content || c.extra;
        yield "";
      }
      if (delta.content) { const t = think.feed(delta.content); if (t) yield t; }
    }
  }
  const rest = think.flush();
  if (rest) yield rest;
  for (const c of calls) { let args = null; try { args = JSON.parse(c.args || "{}"); } catch { /* garbled */ } yield { call: true, id: c.id || `c${Math.random().toString(36).slice(2, 9)}`, name: c.name, args, extra: c.extra }; }
}

function note(m, e) {
  const s = e.status;
  if (s === 429) { const daily = /daily|neurons|per day|tokens per day|TPD|RPD/i.test(e.text || ""); rest(m.key, e.retry || (daily ? 3600 : 60), "limit"); return "limit"; }
  if (s === 402) { rest(m.provider, 86400, "no_key"); return "no_key"; }
  if (s === 401) return "not_paired";
  if (s === 403 || s === 404 || s === 410) { rest(m.key, 3600, "down"); return "down"; }
  if (s && s < 500) { rest(m.key, 60, "down"); return "down"; }
  if (!navigator.onLine) return "offline";
  rest(m.key, 30, "down");
  return "down";
}

/** The answer piece by piece (strings), then the tools the AI wants ({call: true, ...}). Throws BrainDown if no model can answer. */
export async function* ask(setup, pass, messages, { hindi = false, tools = null, onlyTalk = false, maxTokens = null, picture = false, private: secret = false, emptyOk = false } = {}) {
  const problems = [];
  const patience = picture ? PICTURE_MS : (setup.first_word_s || 5) * 1000;
  for (const m of candidates(setup, { picture, private: secret })) {
    const control = new AbortController();
    let started = false, timer = setTimeout(() => control.abort(), patience);
    try {
      for await (const piece of stream(pass, m, messages, { hindi, tools, onlyTalk, maxTokens: maxTokens || setup.max_tokens, signal: control.signal })) {
        clearTimeout(timer);
        timer = setTimeout(() => control.abort(), STALL_MS);
        if (piece === "") continue;
        started = true;
        yield typeof piece === "string" ? piece : { ...piece, model: m };
      }
      clearTimeout(timer);
      if (started || emptyOk) return;
      problems.push("down");
    } catch (e) {
      clearTimeout(timer);
      if (started) throw new BrainDown("cut");
      const why = e.name === "AbortError" ? (rest(m.key, 30, "down"), "down") : note(m, e);
      if (why === "offline" || why === "not_paired") throw new BrainDown(why);
      problems.push(why);
    }
  }
  const limits = problems.filter((p) => p === "limit").length;
  throw new BrainDown(problems.length && problems.every((p) => p === "no_key") ? "no_key" : limits ? "limit" : "down");
}

// --- one turn: think, use tools, answer --------------------------------------------------------------------------

export function languageOf(text, fallback = "en") {
  const hindi = [...text].filter((c) => c >= "\u0900" && c <= "\u097F").length, latin = (text.match(/[a-z]/gi) || []).length;
  if (!hindi && !latin) return fallback;
  if (hindi * 3 >= latin) return "hi";
  const hinglish = (text.toLowerCase().match(/\b(kya|hai|hain|karo|kar|mera|meri|mujhe|nahi|nahin|kal|aaj|batao|bata|kaise|kaun|kab|kahan|haan|chalo|accha|acha|yaar|bhai|thoda|zara|abhi|wala|wali|dena|dijiye|chahiye)\b/g) || []).length;
  return hinglish >= 2 ? "hi" : "en";
}

export class Conversation {
  constructor() { this.turns = []; this.last = 0; }
  youSaid(text) {
    if (Date.now() - this.last > 10 * 60 * 1000) this.turns = [];
    this.last = Date.now();
    this.turns.push({ said: text, steps: [], answer: "" });
    this.turns = this.turns.slice(-9);
    while (this.turns.length > 1 && this.turns.reduce((n, t) => n + t.said.length + t.answer.length, 0) > 6000) this.turns.shift();
    return this.turns.at(-1);
  }
  elsewhere(said, answer, device) {
    if (said) { const t = this.youSaid(`[Said on their ${device} a moment ago.]\n\n${said}`); t.answer = answer; }
  }
  get private() { return this.turns.some((t) => t.steps.some((s) => s.private)); }
  messages(system, situation) {
    const out = [{ role: "system", content: system }];
    this.turns.forEach((t, n) => {
      const latest = n === this.turns.length - 1;
      out.push({ role: "user", content: latest && situation ? `[${situation}]\n\n${t.said}` : t.said });
      if (n >= this.turns.length - 3) for (const s of t.steps) {
        out.push({ role: "assistant", ...(s.said ? { content: s.said } : {}), tool_calls: s.calls.map((c) => ({ id: c.id, type: "function", function: { name: c.name, arguments: JSON.stringify(c.args || {}) }, ...(c.extra ? { extra_content: c.extra } : {}) })) });
        for (const c of s.calls) out.push({ role: "tool", tool_call_id: c.id, content: (latest ? s.results[c.id]?.[0] : s.results[c.id]?.[1]) || "Done." });
      }
      if (t.answer || (!latest && t.steps.length)) out.push({ role: "assistant", content: t.answer || "(interrupted)" });
    });
    return out;
  }
}

const WRITING = /\b(write|poem|letter|essay|story|draft|article|translate|rewrite|likh\w*|kavita|kahani)\b|लिख|कविता|कहानी|चिट्ठी/i;

/**
 * Answer `text`. `ctx` has: setup, pass, chat (Conversation), device ("iphone"/"android"), gate (tools.js Gate), say(piece) for
 * each piece of the answer, and the facts for the prompt (owner, notebook, laptopOn).
 */
export async function* turn(ctx, text, language) {
  const hindi = language === "hi", t = ctx.chat.youSaid(text);
  let groups = new Set([...groupsFor(text), ...ctx.chat.turns.slice(-3).flatMap((x) => x.steps.flatMap((s) => s.calls.map((c) => groupOf(c.name))))].filter(Boolean));
  ctx.gate.newTurn(text);
  const system = systemPrompt(ctx);
  const situation = `The phone's clock says it is ${spokenNow()}. That is right, so go by it. The laptop is ${ctx.laptopOn ? "on and online" : "off or offline, so a request for it waits until it's on"}.${ctx.setup.prompts.spoke[language] || ""}`;
  let told = "";
  const did = [];
  for (let n = 0; n < STEPS; n++) {
    let said = "";
    const calls = [];
    try {
      for await (const piece of ask(ctx.setup, ctx.pass, ctx.chat.messages(system, situation), { hindi, tools: schemas(groups, ctx.device), onlyTalk: n === STEPS - 1,
        maxTokens: WRITING.test(text) ? 2500 : null, private: ctx.chat.private, emptyOk: Boolean(told) })) {
        if (typeof piece === "string") { said += piece; yield piece; } else calls.push(piece);
      }
    } catch (e) {
      if (!told || !(e instanceof BrainDown)) throw e;
      break;
    }
    if (!calls.length) { told += said; break; }
    yield "\n";
    const step = { calls, said: said.replace(/^\s*\[\w+\]\s*$/, ""), results: {}, private: false };
    t.steps.push(step);
    let fine = true, finished = !said.trim(), stop = false;
    for (const call of calls) {
      if (!fine) { step.results[call.id] = ["Skipped, because the one before it didn't work.", "Skipped."]; continue; }
      if (call.name === MORE.function.name) { if (call.args?.group) groups.add(call.args.group); step.results[call.id] = ["You have them now.", "You have them now."]; finished = false; continue; }
      if (did.some((d) => d.name === call.name && JSON.stringify(d.args) === JSON.stringify(call.args)) && TOOLS[call.name]?.acts) { step.results[call.id] = ["This was already done a moment ago.", "Done before."]; continue; }
      const r = await ctx.gate.run(call, hindi);
      const line = !r.spoken && (r.end || r.asks || (r.ok && !said.trim() && TOOLS[call.name]?.final)) && r.say ? r.say : "";
      if (r.spoken) told += (r.data || "") + "\n";   // the laptop has said it already, piece by piece
      step.results[call.id] = [(r.data || r.say || "Done.") + (line ? `\n(The user has been told: "${line}")` : ""), r.keep ? (r.data || r.say || "").slice(0, 1500) : (r.say || (r.data || "Done.").slice(0, 150))];
      step.private ||= Boolean(r.private);
      if (line) { told += line + "\n"; yield line + "\n"; }
      if (r.end) { t.answer = told.trim(); return; }
      if (r.ok) did.push(call);
      fine = r.ok; finished = finished && (Boolean(line) || Boolean(r.spoken)); stop ||= r.asks;
    }
    if (stop || (fine && finished)) break;
  }
  t.answer = told.trim();
}

export function systemPrompt(ctx) {
  const p = ctx.setup.prompts;
  const parts = [p[ctx.device === "android" ? "android" : "iphone"].replaceAll("<<owner>>", ctx.owner ? `${ctx.owner}'s` : "the user's")];
  if (ctx.notebook) parts.push(`You keep a notebook for the user. It holds: ${ctx.notebook}. If a question needs one of these, or it may be among what they asked you to remember, call recall; never guess.`);
  parts.push("Square brackets at the start of a message from the user are notes from the phone, not their words. Never mention or repeat them.");
  return parts.join("\n\n");
}

export function spokenNow(now = new Date()) {
  return now.toLocaleString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true }).replace(" at ", ", ");
}

/** For look_up and look: one question, one answer, no tools. */
export async function once(ctx, system, content, { picture = false, hindi = false, maxTokens = 700, lookUp = false } = {}) {
  if (lookUp) {
    const keys = ctx.setup.look_up_with[hindi ? "hi" : "en"] || ctx.setup.look_up_with.en || [];
    for (const key of keys) {
      const m = ctx.setup.models.find((x) => x.key === key);
      if (!m || resting(m)) continue;
      const r = await fetch(`/api/ai/${m.provider}`, { method: "POST", headers: { Authorization: `Bearer ${ctx.pass}`, "Content-Type": "application/json" },
        body: JSON.stringify({ model: m.id, messages: [{ role: "system", content: system }, { role: "user", content }], stream: false, tools: [{ type: "browser_search" }], tool_choice: "required", max_completion_tokens: 3000, ...m.params }) }).catch(() => null);
      if (!r) throw new BrainDown("offline");
      if (!r.ok) { note(m, { status: r.status, retry: Number(r.headers.get("Retry-After")) || 0, text: await r.text() }); continue; }
      const message = (await r.json()).choices?.[0]?.message || {};
      const answer = (message.content || "").replace(/【[^】]*】/g, "").replace(/\*\*/g, "").replace(/\s+([.,;:!?।])/g, "$1").trim();
      if (answer) return answer;
    }
    throw new BrainDown("no_search");
  }
  let out = "";
  for await (const piece of ask(ctx.setup, ctx.pass, [{ role: "system", content: system }, { role: "user", content }], { picture, hindi, maxTokens }))
    if (typeof piece === "string") out += piece;
  return out.trim();
}
