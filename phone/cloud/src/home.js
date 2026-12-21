// Where the laptop and the phones meet. There is exactly one "Home", and only paired devices get in.
//
// It keeps sealed envelopes: what is inside (notebook, people, reminders, conversations, messages) was encrypted on
// one of your devices, with a key that never comes here. What it can see: which device wrote something, when, what
// kind of thing it is, and when a reminder is due.
import { DurableObject } from "cloudflare:workers";
import { push } from "./push.js";

const DAY = 86_400_000;
const KEEP_TALKS = 30 * DAY, KEEP_OLD = 30 * DAY, KEEP_DELETED = 90 * DAY;
const LIVE = 45_000;             // a device that hasn't pinged for this long is asleep, even if its line looks open
const PAGE = 200;                // items per message
const MAX_ITEM = 100_000, MAX_POST = 700_000, MAX_WAITING = 500;

export const sha256 = async (text) => hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
const hex = (bytes) => [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
export const random = (n) => hex(crypto.getRandomValues(new Uint8Array(n)));

function same(a, b) {   // takes equally long, whatever is different
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

export class Home extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(`
      CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, name TEXT, kind TEXT, hash TEXT, added INTEGER, seen INTEGER, push TEXT, only_ask INTEGER DEFAULT 0);
      CREATE TABLE IF NOT EXISTS items (k TEXT PRIMARY KEY, rev INTEGER, at INTEGER, dev TEXT, gone INTEGER, v TEXT);
      CREATE INDEX IF NOT EXISTS items_rev ON items (rev);
      CREATE TABLE IF NOT EXISTS old (n INTEGER PRIMARY KEY AUTOINCREMENT, k TEXT, at INTEGER, dev TEXT, v TEXT, kept INTEGER);
      CREATE TABLE IF NOT EXISTS post (n INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT, dest TEXT, src TEXT, until INTEGER, v TEXT);
      CREATE TABLE IF NOT EXISTS bells (id TEXT PRIMARY KEY, due INTEGER, v TEXT);
      CREATE TABLE IF NOT EXISTS invites (hash TEXT PRIMARY KEY, v TEXT, until INTEGER);`);
    this.rev = this.one("SELECT max(rev) AS n FROM items")?.n || 0;
    this.tries = [];
    this.waiting = new Map();   // questions from Siri that the laptop is answering
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  all(query, ...values) { return this.sql.exec(query, ...values).toArray(); }
  one(query, ...values) { return this.all(query, ...values)[0]; }

  // --- who is it? -------------------------------------------------------------------------------

  /** "id.token" -> the device, or null. The laptop's token is set when this is published; phones get theirs by pairing. */
  async who(pass) {
    const [id, token] = String(pass || "").split(".");
    if (!id || !token) return null;
    const hash = await sha256(token);
    if (id === "laptop") return same(hash, this.env.OWNER_HASH) ? { id, name: "Laptop", kind: "laptop", only_ask: 0 } : null;
    const d = this.one("SELECT id, name, kind, hash, only_ask FROM devices WHERE id = ?", id);
    return d && same(hash, d.hash) ? { id, name: d.name, kind: d.kind, only_ask: d.only_ask } : null;
  }

  /** A phone shows the code from the laptop's screen. It works once, for ten minutes, and guessing is slowed down. */
  async pair(code, name, kind) {
    const now = Date.now();
    this.tries = this.tries.filter((t) => t > now - 60_000);
    if (this.tries.length >= 10) return { error: "Too many tries. Wait a minute." };
    this.tries.push(now);
    this.sql.exec("DELETE FROM invites WHERE until < ?", now);
    const hash = await sha256(String(code));
    const invite = this.one("SELECT v FROM invites WHERE hash = ?", hash);
    if (!invite) return { error: "This code isn't valid any more. Show a new one on the laptop." };
    this.sql.exec("DELETE FROM invites WHERE hash = ?", hash);
    const id = "p" + random(6), token = random(32);
    this.sql.exec("INSERT INTO devices (id, name, kind, hash, added, seen) VALUES (?, ?, ?, ?, ?, ?)", id, tidy(name) || "Phone", kind === "android" ? "android" : "iphone", await sha256(token), now, now);
    this.sayWho();
    return { id, token, v: invite.v };
  }

  devices() {
    const live = this.live();
    const phones = this.all("SELECT id, name, kind, added, seen, push, only_ask FROM devices ORDER BY added").map((d) => ({ ...d, push: Boolean(d.push), live: live.has(d.id) }));
    return [{ id: "laptop", name: "Laptop", kind: "laptop", live: live.has("laptop"), seen: Number(this.meta("laptop_seen")) || 0 }, ...phones];
  }

  meta(k, v) {
    if (v !== undefined) this.ctx.storage.kv.put(k, v);
    return v ?? this.ctx.storage.kv.get(k);
  }

  // --- the open lines -----------------------------------------------------------------------------

  async fetch(request) {
    const asked = (request.headers.get("Sec-WebSocket-Protocol") || "").split(",").map((s) => s.trim());
    const me = await this.who(asked.find((s) => s.includes(".")));
    if (request.headers.get("Upgrade") !== "websocket") return new Response("This is a line for Jarvis.", { status: 426 });
    const [theirs, ours] = Object.values(new WebSocketPair());
    if (!me || me.only_ask) {   // opened and closed with a reason, because a browser can't read a refusal
      ours.accept();
      ours.close(4001, "not paired");
      return new Response(null, { status: 101, webSocket: theirs, headers: { "Sec-WebSocket-Protocol": "jarvis" } });
    }
    for (const ws of this.ctx.getWebSockets(me.id)) ws.close(4002, "opened somewhere else");
    this.ctx.acceptWebSocket(ours, [me.id]);
    ours.serializeAttachment({ id: me.id, since: Date.now() });
    this.seen(me.id);
    for (const m of this.all("SELECT n, id, src, v FROM post WHERE dest = ? AND until > ? ORDER BY n", me.id, Date.now())) this.send(ours, { t: "post", n: m.n, id: m.id, from: m.src, v: m.v });
    await this.plan();
    this.sayWho();
    return new Response(null, { status: 101, webSocket: theirs, headers: { "Sec-WebSocket-Protocol": "jarvis" } });
  }

  send(ws, message) { try { ws.send(JSON.stringify(message)); } catch { /* it has just gone */ } }

  live() {
    const now = Date.now(), ids = new Set();
    for (const ws of this.ctx.getWebSockets()) {
      const { id, since } = ws.deserializeAttachment() || {};
      const last = this.ctx.getWebSocketAutoResponseTimestamp(ws)?.getTime() || since;
      if (id && ws.readyState === WebSocket.READY_STATE_OPEN && now - last < LIVE) ids.add(id);
    }
    return ids;
  }

  others(me, message) { for (const ws of this.ctx.getWebSockets()) if (ws.deserializeAttachment()?.id !== me) this.send(ws, message); }
  sayWho() { const m = { t: "who", devices: this.devices() }; for (const ws of this.ctx.getWebSockets()) this.send(ws, m); }

  seen(id) {
    if (id === "laptop") this.meta("laptop_seen", Date.now());
    else this.sql.exec("UPDATE devices SET seen = ? WHERE id = ?", Date.now(), id);
  }

  async webSocketClose(ws, code) {
    const id = ws.deserializeAttachment()?.id;
    try { ws.close(code === 1005 || code === 1006 ? 1000 : code); } catch { /* closed already */ }
    if (id) { this.seen(id); this.sayWho(); }
  }
  async webSocketError(ws) { await this.webSocketClose(ws, 1011); }

  async webSocketMessage(ws, raw) {
    const me = ws.deserializeAttachment()?.id;
    let m;
    try { m = JSON.parse(raw); } catch { return; }
    const reply = (more) => this.send(ws, { t: "re", re: m.id, ...more });
    switch (m.t) {
      case "since": return this.page(ws, Number(m.rev) || 0);
      case "put": return reply(this.put(me, m.items || []));
      case "old": return reply({ items: this.all("SELECT n, k, at, dev, v FROM old ORDER BY n DESC LIMIT 50") });
      case "send": return reply(await this.post(me, m));
      case "got": this.sql.exec("DELETE FROM post WHERE dest = ? AND n = ?", me, Number(m.n)); return;
      case "bell":
        if (m.gone) this.sql.exec("DELETE FROM bells WHERE id = ?", String(m.bell));
        else if (String(m.v).length < MAX_ITEM) this.sql.exec("INSERT OR REPLACE INTO bells (id, due, v) VALUES (?, ?, ?)", String(m.bell), Number(m.due), String(m.v));
        await this.plan();
        return reply({ ok: true });
      case "push":
        this.sql.exec("UPDATE devices SET push = ? WHERE id = ?", m.sub ? JSON.stringify(m.sub).slice(0, 2000) : null, me);
        this.sayWho();
        return reply({ ok: true });
      case "siri": {   // for Apple's Shortcuts: it can ask a question, and nothing else
        const id = "s" + random(6), token = random(32);
        this.sql.exec("INSERT INTO devices (id, name, kind, hash, added, seen, only_ask) VALUES (?, ?, 'siri', ?, ?, ?, 1)", id, "Siri", await sha256(token), Date.now(), Date.now());
        this.sayWho();
        return reply({ pass: `${id}.${token}` });
      }
      case "said": return this.waiting.get(m.ask)?.(String(m.text || ""));
      case "name": this.sql.exec("UPDATE devices SET name = ? WHERE id = ?", tidy(m.name) || "Phone", me); return this.sayWho();
      case "remove": return this.remove(me, String(m.device));
      case "invite":
        if (me !== "laptop") return reply({ error: "Only the laptop can add a phone." });
        this.sql.exec("DELETE FROM invites");   // one at a time
        this.sql.exec("INSERT INTO invites (hash, v, until) VALUES (?, ?, ?)", String(m.hash), String(m.v).slice(0, 500), Date.now() + 600_000);
        return reply({ ok: true });
    }
  }

  remove(me, id) {
    if (id === "laptop" || (me !== "laptop" && me !== id && !this.one("SELECT 1 FROM devices WHERE id = ? AND only_ask = 1", id))) return;
    this.sql.exec("DELETE FROM devices WHERE id = ?", id);
    this.sql.exec("DELETE FROM post WHERE dest = ?", id);
    for (const ws of this.ctx.getWebSockets(id)) ws.close(4001, "removed");
    this.sayWho();
  }

  // --- what all devices share ------------------------------------------------------------------------

  page(ws, rev) {
    const items = this.all("SELECT k, rev, at, dev, gone, v FROM items WHERE rev > ? ORDER BY rev LIMIT ?", rev, PAGE);
    this.send(ws, { t: "items", items, more: items.length === PAGE, page: true });
  }

  /** The newest change wins. What it replaces without having known about it is kept for 30 days. */
  put(me, list) {
    const now = Date.now(), changed = [], done = [], back = [];
    for (const i of list.slice(0, PAGE)) {
      const k = String(i.k), v = i.gone ? "" : String(i.v || ""), at = Math.min(Number(i.at) || now, now + 60_000);
      if (!/^[a-z]+\/[\w.:-]{1,80}$/.test(k) || v.length > MAX_ITEM) continue;
      const there = this.one("SELECT rev, at, dev, gone, v FROM items WHERE k = ?", k);
      if (there && there.rev !== (Number(i.base) || 0)) {
        const mine = at > there.at || (at === there.at && me > there.dev);
        const loser = mine ? there : { at, dev: me, v };
        if (loser.v && loser.v !== (mine ? v : there.v)) this.sql.exec("INSERT INTO old (k, at, dev, v, kept) VALUES (?, ?, ?, ?, ?)", k, loser.at, loser.dev, loser.v, now);
        if (!mine) { back.push({ k, ...there }); continue; }
      }
      const row = { k, rev: ++this.rev, at, dev: me, gone: i.gone ? 1 : 0, v };
      this.sql.exec("INSERT OR REPLACE INTO items (k, rev, at, dev, gone, v) VALUES (?, ?, ?, ?, ?, ?)", row.k, row.rev, row.at, row.dev, row.gone, row.v);
      changed.push(row);
      done.push({ k, rev: row.rev });
    }
    if (changed.length) this.others(me, { t: "items", items: changed });
    return { done, back };
  }

  // --- from one device to another ------------------------------------------------------------------------

  /** `keep`: for how many seconds it may wait for a device that is off. `push`: wake a sleeping phone with this sealed note. */
  async post(me, m) {
    const v = String(m.v || "");
    if (v.length > MAX_POST) return { error: "too big" };
    const live = this.live(), now = Date.now(), all = this.devices().filter((d) => !d.only_ask && d.id !== me);
    const to = all.filter((d) => (m.to === "phones" ? d.kind !== "laptop" : m.to === "all" || d.id === m.to));
    const reached = [], pushed = [];
    for (const d of to) {
      let n = 0;
      if (m.keep && (!live.has(d.id) || m.sure)) {
        if (this.one("SELECT count(*) AS n FROM post WHERE dest = ?", d.id).n < MAX_WAITING)
          n = this.one("INSERT INTO post (id, dest, src, until, v) VALUES (?, ?, ?, ?, ?) RETURNING n", String(m.id), d.id, me, now + Math.min(Number(m.keep), 7 * 86_400) * 1000, v).n;
      }
      if (live.has(d.id)) {
        for (const ws of this.ctx.getWebSockets(d.id)) this.send(ws, { t: "post", n, id: m.id, from: me, v });
        reached.push(d.id);
      } else if (m.push && d.push && (await this.ring(d.id, m.push, m.tag))) pushed.push(d.id);
    }
    return { to: to.length, reached, pushed };
  }

  async ring(id, v, tag = "") {
    const sub = this.one("SELECT push FROM devices WHERE id = ?", id)?.push;
    if (!sub) return false;
    const status = await push(JSON.parse(sub), JSON.stringify({ v, tag }), this.env);
    if (status === 404 || status === 410) this.sql.exec("UPDATE devices SET push = NULL WHERE id = ?", id);   // notifications were switched off there
    return status >= 200 && status < 300;
  }

  /** Siri asks. The laptop answers if it's on; otherwise null, and the worker asks the AI itself. */
  async ask(text) {
    if (!this.live().has("laptop")) return null;
    const id = random(8);
    for (const ws of this.ctx.getWebSockets("laptop")) this.send(ws, { t: "ask", ask: id, text });
    const answer = await new Promise((done) => {
      this.waiting.set(id, done);
      setTimeout(() => done(null), 22_000);
    });
    this.waiting.delete(id);
    return answer;
  }

  // --- reminders, also while everything is switched off ----------------------------------------------------

  async plan() {
    const next = this.one("SELECT min(due) AS due FROM bells")?.due, tidyUp = this.meta("tidied") + DAY || Date.now() + 1000;
    await this.ctx.storage.setAlarm(Math.max(Date.now() + 50, Math.min(next ?? Infinity, tidyUp)));
  }

  async alarm() {
    const now = Date.now(), live = this.live();
    for (const b of this.all("SELECT id, due, v FROM bells WHERE due <= ?", now + 500)) {
      this.sql.exec("DELETE FROM bells WHERE id = ?", b.id);
      for (const ws of this.ctx.getWebSockets()) this.send(ws, { t: "bell", bell: b.id, v: b.v });
      for (const d of this.devices()) if (d.push && !live.has(d.id)) await this.ring(d.id, b.v, "bell-" + b.id);
    }
    if (!(this.meta("tidied") + DAY > now)) {
      this.sql.exec("DELETE FROM items WHERE k LIKE 'chat/%' AND at < ?", now - KEEP_TALKS);
      this.sql.exec("DELETE FROM items WHERE gone = 1 AND at < ?", now - KEEP_DELETED);
      this.sql.exec("DELETE FROM old WHERE kept < ?", now - KEEP_OLD);
      this.sql.exec("DELETE FROM post WHERE until < ?", now);
      this.meta("tidied", now);
    }
    await this.plan();
  }
}

const tidy = (name) => String(name || "").replace(/[^\p{L}\p{N} .'’_-]/gu, "").trim().slice(0, 40);
