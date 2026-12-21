// Jarvis on the phone: pairing, the talk screen, the notebook, reminders, the laptop, and settings.
import { Link } from "./link.js";
import * as store from "./store.js";
import { tidyCode } from "./seal.js";
import { turn, Conversation, BrainDown, languageOf } from "./brain.js";
import { Gate, Problem, spokenWhen } from "./tools.js";
import { Ears, Mouth, Sentences, takeTag, hear, setFeelings } from "./voice.js";
import { Sphere, GOLD } from "./sphere.js";

const $ = (s, root = document) => root.querySelector(s);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); for (const k of kids) if (k != null) e.append(k); return e; };
const NATIVE = window.JarvisNative || null;
const APPLE = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const STANDALONE = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
let KIND = NATIVE ? "android" : APPLE ? "iphone" : /Android/.test(navigator.userAgent) ? "android" : "iphone";

let setup, link, ctx, mouth, ears, sphere;
const laptopAsks = new Map();

// --- start ---------------------------------------------------------------------------------------------------------

async function boot() {
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  setup = await (await fetch("/brain.json", { cache: "no-cache" }).catch(() => caches.match("/brain.json"))).json();
  setFeelings(setup.feelings);
  link = new Link();
  const code = (location.hash.match(/p=([0-9A-Za-z]+)/) || [])[1];
  if (!(await link.load())) return pairing(code);
  if (code) history.replaceState(null, "", "/");
  main();
}

function pairing(code) {
  const view = $("#pair");
  view.hidden = false; $("#app").hidden = true;
  if (APPLE && !STANDALONE) {   // the Home Screen app has its own storage: pairing must happen there
    view.replaceChildren(el("img", { className: "logo", src: "/logo.png", alt: "" }), el("h1", { textContent: "JARVIS" }), el("p", { className: "dim", textContent: "First, put Jarvis on your Home Screen:" }),
      el("ol", {}, el("li", { innerHTML: "Tap <b>Share</b> <span class=icon>⎋</span> at the bottom of Safari." }), el("li", { innerHTML: "Tap <b>Add to Home Screen</b>, then <b>Add</b>." }),
        el("li", { innerHTML: "Open <b>Jarvis</b> from the Home Screen and type the code from your laptop." })),
      code ? el("div", { className: "code", textContent: tidyCode(code).replace(/(.{4})(?=.)/g, "$1-") }) : null,
      el("p", { className: "dim small", textContent: "Works on iPhone XS and newer. The code works once, for ten minutes." }));
    return;
  }
  if (KIND === "android" && !NATIVE) {   // in Chrome on Android: the app can do much more, so offer it first
    const tidy = code ? tidyCode(code) : "";
    view.replaceChildren(el("img", { className: "logo", src: "/logo.png", alt: "" }), el("h1", { textContent: "JARVIS" }),
      el("p", { className: "dim", textContent: "Get the Jarvis app for Android: \"Hey Jarvis\" while other apps are open, calls, messages, alarms, notifications, and more." }),
      el("ol", {}, el("li", { innerHTML: "Tap <b>Download the app</b>. Chrome may warn about apps from outside the Play Store: tap <b>Download anyway</b>." }),
        el("li", { innerHTML: "Open it, and allow Chrome to install apps when asked. Then tap <b>Install</b>." }),
        el("li", { innerHTML: "Come back here and tap <b>Open in the app</b>, or open Jarvis and type the code." })),
      el("a", { className: "button primary", href: "/jarvis.apk", download: "jarvis.apk", textContent: "Download the app" }),
      tidy ? el("a", { className: "button", href: `intent://pair?c=${tidy}#Intent;scheme=jarvis;package=com.jarvis.phone;end`, textContent: "Open in the app" }) : null,
      tidy ? el("div", { className: "code", textContent: tidy.replace(/(.{4})(?=.)/g, "$1-") }) : null,
      el("button", { className: "ghost", textContent: "Use it here in Chrome instead", onclick: () => { KIND = "android-web"; pairing(code); } }));
    return;
  }
  const input = el("input", { className: "field big", placeholder: "ABCD-EFGH-JKMN", autocapitalize: "characters", autocomplete: "off", spellcheck: false, value: code ? tidyCode(code) : "" });
  const name = el("input", { className: "field", placeholder: "Name of this phone", value: KIND.startsWith("android") ? "Android" : "iPhone" });
  const note = el("p", { className: "dim small" });
  const go = el("button", { className: "primary", textContent: "Pair with my laptop" });
  go.onclick = async () => {
    go.disabled = true; note.textContent = "Pairing …";
    try { await link.pair(input.value, name.value.trim() || "Phone", KIND.startsWith("android") ? "android" : "iphone"); history.replaceState(null, "", "/"); view.hidden = true; main(); }
    catch (e) { note.textContent = e.message; go.disabled = false; }
  };
  view.replaceChildren(el("img", { className: "logo", src: "/logo.png", alt: "" }), el("h1", { textContent: "JARVIS" }), el("p", { className: "dim", textContent: "On your laptop, open Jarvis's app, go to the Phone page and click Show a code. Then type it here." }), input, name, go, note);
}

// --- the app -----------------------------------------------------------------------------------------------------------

function main() {
  $("#pair").hidden = true; $("#app").hidden = false;
  if (link.me?.kind && !NATIVE) KIND = link.me.kind;
  mouth = new Mouth(link.pass); ears = new Ears();
  sphere = new Sphere($("#orb"));
  lookLikeTheLaptop();
  mouth.onLevel = (l) => { sphere.level = l; };
  mouth.onDone = () => {
    if (sphere.state === "speaking") sphere.state = "idle";
    const next = afterSpeaking; afterSpeaking = null;
    if (next) next(); else if (!busy) { NATIVE?.mic?.("off"); NATIVE?.done?.(); }
  };
  ctx = {
    setup, link, ui, device: KIND, deviceName: link.me?.name || (KIND === "android" ? "Android phone" : "iPhone"), timers: new Map(), chat: new Conversation(),
    get pass() { return link.pass; }, get owner() { return link.value("set/assistant.user_name")?.value || ""; }, get laptopOn() { return Boolean(link.laptop().live); },
    get notebook() { const n = link.list("note"), facts = n.filter((i) => i.value.about).map((i) => i.value.about), others = n.length - facts.length; return [...facts.slice(0, 20), ...(others ? [`and ${others} thing${others > 1 ? "s" : ""} they asked you to remember`] : [])].join(", "); },
    ring, where, toLaptop, say: (piece, feels = "") => speakPiece(piece, feels),
  };
  ctx.gate = new Gate(ctx);

  link.addEventListener("online", status);
  link.addEventListener("who", status);
  link.addEventListener("changed", (e) => { render(e.detail.kind); if (e.detail.kind === "chat") heardElsewhere(); });
  link.addEventListener("post", (e) => fromOthers(e.detail));
  link.addEventListener("bell", (e) => ring(e.detail.body || "Reminder"));
  link.addEventListener("removed", async () => { await store.wipe(); location.replace("/"); });
  link.start();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { link.start(); remindersDue(); } });
  setInterval(remindersDue, 30000);

  $("#orb").onclick = () => { mouth.unlock(); if (sphere.state === "listening") ears.stop(); else if (mouth.speaking) mouth.stop(); else listen(); };
  $("#send").onclick = () => { const t = $("#say").value.trim(); if (t) { $("#say").value = ""; mouth.unlock(); talk(t, languageOf(t)); } };
  $("#say").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#send").click(); });
  for (const b of document.querySelectorAll("nav button")) b.onclick = () => page(b.dataset.page);
  window.jarvisWake = () => { page("talk"); listen(); };                         // "Hey Jarvis" in the Android app
  window.jarvisHeard = (b64, lang) => heardNative(b64, lang);
  window.jarvisAsk = (text) => talk(text, languageOf(text));                     // the share menu, a widget, the quick tile
  window.jarvisRefresh = () => { renderMore(); status(); };                      // back from Android's settings
  status(); render(); page("talk");
  if (NATIVE) NATIVE.ready(JSON.stringify({ host: location.host }));
  const shared = new URLSearchParams(location.search).get("ask");
  if (shared) talk(shared, languageOf(shared));
}

function page(name) {
  for (const p of document.querySelectorAll("main > section")) p.hidden = p.id !== name;
  for (const b of document.querySelectorAll("nav button")) b.classList.toggle("on", b.dataset.page === name);
  if (name === "laptop") askLaptopStatus();
  render(name === "talk" ? null : name);
}

function status() {
  const lap = link.laptop();
  $("#status").textContent = !link.online ? "Offline: notes and reminders still work" : lap.live ? "Laptop online" : "Laptop off: requests wait for it";
  $("#status").className = !link.online ? "bad" : lap.live ? "good" : "dim";
  if (sphere) sphere.state = link.online || sphere.state !== "idle" ? sphere.state : "idle";
}

// --- talking --------------------------------------------------------------------------------------------------------------

let busy = false, afterSpeaking = null, current = null;

async function listen(follow = false) {
  if (busy && !follow) return;
  try {
    mouth.stop();
    NATIVE?.mic?.("on");
    sphere.state = "listening";
    const blob = await ears.listen({ waitS: follow ? 5 : 7, onLevel: (l) => (sphere.level = l) });
    if (!blob) { sphere.state = "idle"; ears.close(); NATIVE?.mic?.("off"); NATIVE?.done?.(); return; }
    sphere.state = "thinking";
    const heard = await hear(link.pass, blob);
    if (!heard.text.trim()) { sphere.state = "idle"; return; }
    await talk(heard.text, heard.language === "hi" ? "hi" : languageOf(heard.text), true);
  } catch (e) {
    sphere.state = "idle";
    NATIVE?.mic?.("off");
    toast(e.name === "NotAllowedError" ? "Allow the microphone for Jarvis (Settings, Jarvis, Microphone)." : e.message === "not_paired" ? "This phone isn't paired any more." : "I couldn't hear that. Check the internet.");
  }
}

async function heardNative(b64, lang) {
  const blob = new Blob([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], { type: "audio/wav" });
  sphere.state = "thinking";
  try { const h = await hear(link.pass, blob, lang || ""); if (h.text.trim()) await talk(h.text, h.language === "hi" ? "hi" : languageOf(h.text), true); else sphere.state = "idle"; }
  catch { sphere.state = "idle"; NATIVE?.speak?.("I couldn't hear that.", "en", "1"); }
}

function lookLikeTheLaptop() {   // the sphere's colour, as on the laptop: one colour, the mood of the answer, or the time of day
  if (!sphere) return;
  sphere.colour = link.value("set/look.colour")?.value || GOLD;
  sphere.follow = link.value("set/look.follow")?.value || "one";
}

function speakPiece(piece, feels) {
  const [text, tag] = takeTag(piece);
  if (!text.trim()) return;
  current.named = tag || feels || current.named;
  sphere.feeling = current.named || "calm";
  NATIVE?.mic?.("on");
  mouth.say(text, current.hindi, current.named);
  sphere.state = "speaking";
  current.bubble.textContent = `${current.bubble.textContent} ${text}`.trim();
  scrollChat();
}

async function talk(text, language, byVoice = false) {
  if (busy) { mouth.stop(); }
  busy = true;
  const hindi = language === "hi";
  bubble("you", text);
  current = { hindi, named: "", bubble: bubble("jarvis", "") };
  sphere.state = "thinking";
  const sentences = new Sentences();
  let reply = "";
  try {
    for await (const piece of turn(ctx, text, language)) {
      reply += piece;
      for (const s of sentences.feed(piece)) speakPiece(s);
    }
    for (const s of sentences.flush()) speakPiece(s);
  } catch (e) {
    const why = e instanceof BrainDown ? e.why : "error";
    const words = (setup.lines[why] || setup.lines.error)[hindi ? 1 : 0].replace("{wait}", hindi ? "कुछ देर" : "a while");
    speakPiece(why === "not_paired" ? "This phone isn't paired any more." : words);
    if (!(e instanceof BrainDown)) console.error(e);
  } finally {
    busy = false;
    if (!mouth.speaking && sphere.state !== "listening") sphere.state = "idle";
  }
  const answer = takeTag(current.bubble.textContent)[0];
  if (!ctx.chat.private && answer) link.change(`chat/${Date.now()}-${link.me?.id || "p"}`, { you: text, jarvis: answer, on: ctx.deviceName }).catch(() => {});
  if (byVoice) afterSpeaking = () => listen(true);   // for a few seconds, go on without tapping, as on the laptop
  if (byVoice && !mouth.speaking) { const go = afterSpeaking; afterSpeaking = null; go(); }
  else if (!byVoice && !mouth.speaking) { NATIVE?.mic?.("off"); NATIVE?.done?.(); }
}

function bubble(who, text) {
  const b = el("div", { className: `bubble ${who}`, textContent: text });
  $("#chat").append(b);
  while ($("#chat").children.length > 60) $("#chat").firstChild.remove();
  scrollChat();
  return b;
}
const scrollChat = () => { $("#chat").scrollTop = $("#chat").scrollHeight; };

function heardElsewhere() {
  const latest = link.list("chat").at(-1);
  if (!latest || latest.dev === link.me?.id || latest.at < Date.now() - 600000 || latest.k === ctx.lastElsewhere) return;
  ctx.lastElsewhere = latest.k;
  ctx.chat.elsewhere(latest.value.you, latest.value.jarvis, latest.value.on || "laptop");
}

// --- cards: questions, photos, links ------------------------------------------------------------------------------------------

const ui = {
  /** A question that needs a yes. No answer within two minutes is a no. */
  confirm(question) {
    mouth.say(question, current?.hindi);
    sphere.state = "asking";
    return card(question, [["Yes", true, "primary"], ["No", false]], 120000, false).then((yes) => { sphere.state = "thinking"; return yes; });
  },
  /** Opens something only a tap may open on a phone (a call, a message, another app). */
  go(target, label) {
    return card(label, [[label, true, "primary"], ["Not now", false]], 120000, false).then((yes) => {
      if (!yes) throw new Problem("okay, not now", "ठीक है, अभी नहीं");
      if (typeof target === "function") return target();
      if (NATIVE?.openUrl && !/^https?:/.test(target)) return NATIVE.openUrl(target);
      location.href = target;
    });
  },
  photo(label) {
    return new Promise((done) => {
      const input = el("input", { type: "file", accept: "image/*", capture: "environment", hidden: true });
      input.onchange = async () => { const f = input.files?.[0]; input.remove(); done(f ? await shrink(f) : null); };
      document.body.append(input);
      card(label, [[label, true, "primary"], ["Cancel", false]], 120000, false).then((yes) => (yes ? input.click() : (input.remove(), done(null))));
    });
  },
};

function card(text, buttons, timeoutMs, fallback) {
  return new Promise((done) => {
    const box = el("div", { className: "card" }, el("p", { textContent: text }));
    const row = el("div", { className: "row" });
    let over = false;
    const finish = (value) => { if (over) return; over = true; box.remove(); done(value); };
    for (const [label, value, cls] of buttons) row.append(el("button", { className: cls || "", textContent: label, onclick: () => { mouth.unlock(); finish(value); } }));
    box.append(row);
    $("#cards").append(box);
    setTimeout(() => finish(fallback), timeoutMs);
  });
}

async function shrink(file, size = 1024) {
  const img = await createImageBitmap(file);
  const scale = Math.min(1, size / Math.max(img.width, img.height)), c = el("canvas", { width: Math.round(img.width * scale), height: Math.round(img.height * scale) });
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", 0.82);
}

function toast(text) {
  const t = el("div", { className: "toast", textContent: text });
  document.body.append(t);
  setTimeout(() => t.remove(), 4000);
}

// --- the laptop, the other phones, bells -----------------------------------------------------------------------------------------

async function toLaptop(request, hindi) {
  if (!link.online) throw new Problem("I'm offline, so I can't reach the laptop. Try again when there's internet", "इंटरनेट नहीं है, लैपटॉप तक नहीं पहुँच सकते");
  const id = "a" + Date.now().toString(36), live = link.laptop().live;
  await link.send("laptop", { kind: "ask", id, text: request, language: hindi ? "hi" : "en", at: Date.now() }, { keep: 2 * 86400 });
  if (!live) return { say: ["Your laptop is off. It'll do that as soon as it's on, and I'll let you know.", "लैपटॉप बंद है। चालू होते ही काम हो जाएगा, और बता दिया जाएगा।"] };
  return new Promise((done) => {
    const finish = (r) => { if (laptopAsks.delete(id)) done(r); };
    laptopAsks.set(id, { pieces: [], finish });
    setTimeout(() => finish({ say: ["The laptop is still at it. I'll tell you when it's done.", "लैपटॉप अभी काम कर रहा है। पूरा होने पर बता दिया जाएगा।"] }), 90000);
  });
}

async function fromOthers(m) {
  const pending = m.ask && laptopAsks.get(m.ask);
  if (m.kind === "said" && pending) { pending.pieces.push(m.text); speakPiece(m.text, m.feels); }
  else if (m.kind === "done") {
    if (pending && !pending.pieces.length && m.text) speakPiece(m.text);   // nothing was said on the way
    if (pending) pending.finish({ spoken: true, data: m.text || pending.pieces.join(" ") });
    else { notify("From your laptop", m.text); bubble("jarvis", `Laptop: ${m.text}`); }
  } else if (m.kind === "question") {
    const yes = await ui.confirm(m.text);
    link.send(m.from, { kind: "answer", q: m.q, yes }).catch(() => {});
  } else if (m.kind === "status") showLaptop(m);
  else if (m.kind === "note") { notify(m.title || "Jarvis", m.text); bubble("jarvis", `${m.title ? m.title + ": " : ""}${m.text}`); if (m.url) card(m.text || m.url, [["Open", true, "primary"], ["Later", false]], 600000, false).then((y) => y && (location.href = m.url)); }
  else if (m.kind === "file") {
    const blob = new Blob([Uint8Array.from(atob(m.data), (c) => c.charCodeAt(0))], { type: m.type });
    const a = el("a", { href: URL.createObjectURL(blob), download: m.name, textContent: `Save ${m.name}`, className: "primary button" });
    const box = el("div", { className: "card" }, el("p", { textContent: `From your laptop: ${m.name}` }), a);
    a.onclick = () => setTimeout(() => box.remove(), 500);
    $("#cards").append(box);
    notify("From your laptop", m.name);
  } else if (m.kind === "ring") ringLoud();
}

function notify(title, body) {
  if (document.hidden && "Notification" in window && Notification.permission === "granted") navigator.serviceWorker?.ready.then((r) => r.showNotification(title, { body, icon: "/icon-192.png", tag: "jarvis" }));
  else toast(`${title}: ${body}`);
}

function ring(text) {
  notify("Jarvis", text);
  mouth.say(text, languageOf(text) === "hi");
  NATIVE?.vibrate?.();
  navigator.vibrate?.([300, 150, 300]);
  bubble("jarvis", text);
}

function remindersDue() {
  const now = Date.now();
  for (const i of link.list("remind")) {
    const due = i.value.due * 1000;
    if (!i.value.done && due <= now && due > now - 15 * 60000 && !sessionStorage.getItem("rang-" + i.k)) {
      sessionStorage.setItem("rang-" + i.k, "1");
      ring(`Reminder: ${i.value.text}`);
      link.change(i.k, { ...i.value, done: true });
    }
  }
}

function ringLoud() {
  if (NATIVE?.ring) return NATIVE.ring();
  const a = new (window.AudioContext || window.webkitAudioContext)(), o = a.createOscillator(), g = a.createGain();
  o.type = "square"; o.connect(g); g.connect(a.destination); g.gain.value = 0.4;
  for (let t = 0; t < 10; t += 0.5) o.frequency.setValueAtTime(t % 1 ? 660 : 880, a.currentTime + t);
  o.start(); o.stop(a.currentTime + 10);
  toast("Here I am!");
}

function where() {
  if (NATIVE?.status) { const s = JSON.parse(NATIVE.status()); if (s.lat) return Promise.resolve({ lat: s.lat, lon: s.lon }); }
  return new Promise((done, fail) => navigator.geolocation ? navigator.geolocation.getCurrentPosition((p) => done({ lat: p.coords.latitude, lon: p.coords.longitude }), fail, { timeout: 8000, maximumAge: 600000 }) : fail(new Error("no location")));
}

// --- the other pages -------------------------------------------------------------------------------------------------------------

function render(kind) {
  if (!kind || kind === "note" || kind === "person") renderNotes();
  if (!kind || kind === "remind") { renderReminders(); nativeBells(); }
  if (!kind || kind === "set") lookLikeTheLaptop();
  if (!kind || kind === "more") renderMore();
}

function renderNotes() {
  const facts = $("#facts"), people = $("#people");
  facts.replaceChildren(...link.list("note").map((i) => row(i.value.about ? `${i.value.about}: ${i.value.text}` : i.value.text, () => link.change(i.k, null), "Delete this note?")));
  people.replaceChildren(...link.list("person").map((i) => row(`${i.value.name}: ${i.value.mail}`, () => link.change(i.k, null), `Delete ${i.value.name}?`)));
  if (!facts.children.length) facts.append(el("p", { className: "dim small", textContent: "Nothing yet. Say \"Remember that …\", or add it below." }));
}

function row(text, remove, question) {
  const del = el("button", { className: "ghost", textContent: "✕", title: "Delete" });
  del.onclick = async () => { if (await card(question, [["Delete", true, "primary"], ["Keep", false]], 60000, false)) remove(); };
  return el("div", { className: "line" }, el("span", { textContent: text }), del);
}

function renderReminders() {
  const list = $("#reminders-list"), now = Date.now();
  const coming = link.list("remind").filter((i) => !i.value.done && i.value.due * 1000 > now - 60000).sort((a, b) => a.value.due - b.value.due);
  list.replaceChildren(...coming.map((i) => row(`${spokenWhen(i.value.due * 1000)[0]}: ${i.value.text}`, () => { link.change(i.k, null); link.unbell(i.k.slice(7)); }, "Cancel this reminder?")));
  if (!coming.length) list.append(el("p", { className: "dim small", textContent: "No reminders. Say \"Remind me tomorrow at 9 to …\"." }));
}

function nativeBells() {
  if (!NATIVE?.remindAt) return;
  const now = Date.now(), had = new Set(JSON.parse(localStorage.getItem("bells") || "[]")), have = [];
  for (const i of link.list("remind")) {
    const id = i.k.slice(7);
    if (i.value.done || i.value.due * 1000 < now) continue;
    NATIVE.remindAt(id, String(i.value.due), `Reminder: ${i.value.text}`);
    have.push(id); had.delete(id);
  }
  for (const id of had) NATIVE.unremind(id);
  localStorage.setItem("bells", JSON.stringify(have));
}

function askLaptopStatus() {
  $("#laptop-state").textContent = link.laptop().live ? "Asking the laptop …" : `Off. Last seen ${link.laptop().seen ? new Date(link.laptop().seen).toLocaleString() : "never"}.`;
  if (link.laptop().live) link.send("laptop", { kind: "status?" }).catch(() => {});
}

function showLaptop(s) {
  $("#laptop-state").textContent = `Online${s.locked ? ", locked" : ""}. Battery ${s.battery ?? "?"}%${s.charging ? ", charging" : ""}.`;
  $("#laptop-jobs").replaceChildren(...(s.jobs || []).map((j) => el("div", { className: "line" }, el("span", { textContent: `${j.title}: ${j.status}${j.progress != null ? ` ${Math.round(j.progress * 100)}%` : ""}` }))));
}

function renderMore() {
  const box = $("#more-list");
  if (!box) return;
  const items = [];
  items.push(el("div", { className: "line" }, el("span", { textContent: `This phone: ${link.me?.name || ""} (${KIND === "android" ? "Android" : "iPhone"})` })));
  const pushButton = el("button", { textContent: "Turn on notifications" });
  pushButton.onclick = () => turnOnNotifications().then(() => toast("Notifications are on.")).catch((e) => toast(e.message));
  if (!NATIVE) items.push(pushButton);
  if (APPLE) {
    const siri = el("button", { textContent: "Make a Siri shortcut" });
    siri.onclick = async () => {
      const r = await link.call({ t: "siri" }).catch(() => null);
      if (!r?.pass) return toast("Only works online.");
      const text = `Address: ${location.origin}/api/ask\nHeader: Authorization = Bearer ${r.pass}`;
      card(`In Shortcuts: Dictate Text, then Get Contents of URL (Method POST, Request Body JSON: text = Dictated Text), then Speak Text. Use this:\n\n${text}`, [["Copy", true, "primary"], ["Close", false]], 600000, false)
        .then((y) => y && navigator.clipboard.writeText(text));
    };
    items.push(siri);
  }
  if (NATIVE) {
    const perms = JSON.parse(NATIVE.permissions?.() || "[]");
    for (const p of perms) {
      const b = el("button", { className: p.on ? "ghost" : "", textContent: `${p.on ? "✓ " : ""}${p.label}` });
      b.onclick = () => NATIVE.ask(p.id);
      items.push(b);
    }
  }
  const log = el("button", { textContent: "What Jarvis did (action log)" });
  log.onclick = () => { const a = JSON.parse(localStorage.getItem("actions") || "[]").slice(-40).reverse(); card(a.map((x) => `${new Date(x.at).toLocaleString()}  ${x.name}: ${x.how}`).join("\n") || "Nothing yet.", [["Close", true]], 600000, true); };
  const forget = el("button", { className: "danger", textContent: "Forget this phone" });
  forget.onclick = async () => { if (await card("Unpair this phone and delete Jarvis's copy here? The laptop keeps everything.", [["Forget it", true, "primary"], ["Cancel", false]], 60000, false)) { await link.call({ t: "remove", device: link.me.id }).catch(() => {}); await store.wipe(); location.replace("/"); } };
  items.push(log, forget, el("p", { className: "dim small", textContent: `Version ${setup.version}. Everything shared is locked with a key only your devices have.` }));
  box.replaceChildren(...items);
}

async function turnOnNotifications() {
  if (!("PushManager" in window)) throw new Error(APPLE ? "Open Jarvis from the Home Screen first (iOS 16.4 or newer)." : "This browser can't show notifications.");
  if ((await Notification.requestPermission()) !== "granted") throw new Error("Notifications aren't allowed for Jarvis.");
  const hello = await (await fetch("/api/hello")).json();
  const reg = await navigator.serviceWorker.ready;
  const key = Uint8Array.from(atob(hello.push.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const sub = (await reg.pushManager.getSubscription()) || (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }));
  await link.call({ t: "push", sub: sub.toJSON() });
}

// --- forms on the pages -------------------------------------------------------------------------------------------------------------

addEventListener("DOMContentLoaded", () => {
  $("#add-note").onclick = () => { const t = $("#new-note").value.trim(); if (t) { link.change(`note/n${Date.now()}`, { about: "", text: t }); $("#new-note").value = ""; } };
  $("#add-person").onclick = () => {
    const n = $("#new-name").value.trim(), m = $("#new-mail").value.trim();
    if (!n || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(m)) return toast("A name and a whole mail ID, please.");
    link.change(`person/p${Date.now()}`, { name: n, mail: m }); $("#new-name").value = $("#new-mail").value = "";
  };
  $("#add-reminder").onclick = () => {
    const t = $("#new-reminder").value.trim(), when = new Date($("#new-when").value).getTime();
    if (!t || !(when > Date.now())) return toast("What, and a time in the future, please.");
    const id = "r" + Date.now().toString(36);
    link.change(`remind/${id}`, { text: t, due: when / 1000, done: false, by: ctx.deviceName }); link.bell(id, when, t);
    $("#new-reminder").value = "";
  };
  for (const b of document.querySelectorAll("[data-laptop]")) b.onclick = () => { page("talk"); mouth.unlock(); talk(b.dataset.laptop, "en"); };
  $("#laptop-ask").onclick = () => { const t = $("#laptop-text").value.trim(); if (t) { $("#laptop-text").value = ""; page("talk"); talk(`On the laptop: ${t}`, languageOf(t)); } };
  boot().catch((e) => { document.body.prepend(el("p", { className: "bad", textContent: `Jarvis couldn't start: ${e.message}` })); });
});
