// The line to the cloud, and through it to the laptop and your other phones. When it's down, everything works on this phone's
// own copy, and changes are sent as soon as it's back. The newest change wins.
import * as seal from "./seal.js";
import * as store from "./store.js";

const MINE = ["note", "person", "remind", "set", "chat"];

export class Link extends EventTarget {
  constructor() {
    super();
    this.items = new Map();       // k -> {k, rev, at, dev, gone, value}
    this.devices = [];
    this.online = false;
    this.waiting = new Map();
    this.n = 1;
    this.wait = 1000;
  }

  /** Paired already? Then the shared key is here. */
  async load() {
    this.pass = await store.get("pass");
    this.key = await store.get("key");
    this.me = await store.get("me");
    this.rev = (await store.get("rev")) || 0;
    if (!this.pass || !this.key) return false;
    for (const i of await store.all("items")) await this.unlock(i);
    return true;
  }

  async unlock(i) {
    let value = null;
    if (!i.gone) try { value = await seal.open(this.key, i.v, i.k); } catch { return; }
    this.items.set(i.k, { ...i, value });
  }

  /** The code from the laptop's screen. */
  async pair(code, name, kind) {
    const { wrap, proof } = await seal.stretch(code);
    const r = await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: proof, name, kind }) });
    const got = await r.json();
    if (!r.ok) throw new Error(got.error || "That didn't work.");
    const { k } = await seal.open(wrap, got.v, "pair");
    const key = await seal.keyFrom(seal.un64(k));
    await store.set("key", key);
    await store.set("pass", `${got.id}.${got.token}`);
    await store.set("me", { id: got.id, name, kind });
    return this.load();
  }

  // --- the line ------------------------------------------------------------------------------------------

  start() {
    if (this.ws || !this.pass) return;
    const ws = (this.ws = new WebSocket(location.origin.replace(/^http/, "ws") + "/api/live", ["jarvis", this.pass]));
    ws.onopen = () => { this.wait = 1000; };
    ws.onmessage = (e) => this.got(e.data);
    ws.onclose = (e) => {
      this.ws = null;
      clearInterval(this.pinger);
      if (this.online) { this.online = false; this.emit("online"); }
      for (const [, f] of this.waiting) f.reject(new Error("offline"));
      this.waiting.clear();
      if (e.code === 4001) return this.emit("removed");
      if (e.code === 4002) return;   // opened again in another tab
      setTimeout(() => this.start(), this.wait);
      this.wait = Math.min(this.wait * 2, 60000);
    };
    this.pinger = setInterval(() => ws.readyState === 1 && ws.send("ping"), 20000);
    ws.addEventListener("open", () => { this.call({ t: "since", rev: this.rev }, false); this.online = true; this.emit("online"); this.flush(); }, { once: true });
  }

  stop() { if (this.ws) { this.ws.onclose = null; this.ws.close(); this.ws = null; this.online = false; } }

  emit(type, detail) { this.dispatchEvent(new CustomEvent(type, { detail })); }

  call(m, wait = true) {
    if (!this.ws || this.ws.readyState !== 1) return Promise.reject(new Error("offline"));
    m.id = this.n++;
    this.ws.send(JSON.stringify(m));
    if (!wait) return Promise.resolve({});
    return new Promise((resolve, reject) => {
      this.waiting.set(m.id, { resolve, reject });
      setTimeout(() => { if (this.waiting.delete(m.id)) reject(new Error("no answer")); }, 20000);
    });
  }

  async got(raw) {
    if (raw === "pong") return;
    let m;
    try { m = JSON.parse(raw); } catch { return; }
    if (m.t === "re") { const f = this.waiting.get(m.re); if (f) { this.waiting.delete(m.re); f.resolve(m); } }
    else if (m.t === "items") {
      await this.take(m.items || []);
      if (m.page && m.more) this.call({ t: "since", rev: this.rev }, false);
    } else if (m.t === "who") { this.devices = m.devices || []; this.emit("who"); }
    else if (m.t === "post") {
      if (m.n) this.ws?.send(JSON.stringify({ t: "got", n: m.n }));
      try { this.emit("post", { from: m.from, ...(await seal.open(this.key, m.v, "post")) }); } catch { /* not for us */ }
    } else if (m.t === "bell") {
      try { this.emit("bell", { id: m.bell, ...(await seal.open(this.key, m.v, "bell")) }); } catch { /* ignore */ }
    }
  }

  // --- shared things ------------------------------------------------------------------------------------------

  async take(list) {
    const changed = new Set();
    for (const i of list) {
      await store.put("items", i);
      await this.unlock(i);
      this.rev = Math.max(this.rev, i.rev || 0);
      changed.add(i.k.split("/")[0]);
    }
    await store.set("rev", this.rev);
    for (const kind of changed) this.emit("changed", { kind });
  }

  /** The things of one kind, newest last, without deleted ones. */
  list(kind) {
    return [...this.items.values()].filter((i) => i.k.startsWith(kind + "/") && !i.gone && i.value).sort((a, b) => a.at - b.at);
  }

  value(k) { const i = this.items.get(k); return i && !i.gone ? i.value : undefined; }

  /** Change something here: it's kept at once, and sent when the line is up. */
  async change(k, value) {
    if (!MINE.includes(k.split("/")[0])) throw new Error("unknown kind");
    const old = this.items.get(k), at = Date.now(), gone = value == null;
    const v = gone ? "" : await seal.close(this.key, value, k);
    const item = { k, rev: old?.rev || 0, at, dev: this.me?.id, gone: gone ? 1 : 0, v };
    await store.put("items", item);
    await store.put("pending", { k, v, at, gone, base: old?.rev || 0 });
    this.items.set(k, { ...item, value: gone ? null : value });
    this.emit("changed", { kind: k.split("/")[0] });
    this.flush();
  }

  async flush() {
    if (!this.online || this.flushing) return;
    this.flushing = true;
    try {
      const out = await store.all("pending");
      for (let s = 0; s < out.length; s += 100) {
        const part = out.slice(s, s + 100);
        const r = await this.call({ t: "put", items: part });
        for (const d of r.done || []) {
          const i = this.items.get(d.k);
          if (i) { i.rev = d.rev; await store.put("items", { k: i.k, rev: d.rev, at: i.at, dev: i.dev, gone: i.gone, v: i.v }); }
          await store.drop("pending", d.k);
        }
        for (const b of r.back || []) await store.drop("pending", b.k);
        await this.take(r.back || []);
      }
    } catch { /* offline again: next time */ }
    finally { this.flushing = false; }
  }

  // --- messages -----------------------------------------------------------------------------------------------

  /** To "laptop", "phones", "all" or a device id. `keep`: seconds it may wait for a device that's off. */
  async send(to, message, { keep = 0, push = null } = {}) {
    const body = { t: "send", to, keep, v: await seal.close(this.key, message, "post") };
    if (push) body.push = await seal.close(this.key, push, "bell");
    return this.call(body);
  }

  async bell(id, due, words) {
    return this.call({ t: "bell", bell: id, due, v: await seal.close(this.key, { title: "Reminder", body: words }, "bell") }).catch(() => null);
  }

  async unbell(id) { return this.call({ t: "bell", bell: id, gone: true }).catch(() => null); }

  laptop() { return this.devices.find((d) => d.kind === "laptop") || { live: false }; }
}
