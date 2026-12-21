// Listening and speaking. What you say is recorded only from when you tap (or say "Hey Jarvis" in the Android app) until you
// stop talking, sent to be turned into text, and not kept anywhere.

export const FEELINGS = ["calm", "happy", "funny", "caring", "sorry", "angry", "warning", "curious"];
let also = {};
export function setFeelings(f) { also = f?.also || {}; }
const TAG = () => new RegExp(`\\s*[\\[(](${[...FEELINGS, ...Object.keys(also)].join("|")})[\\])]:?\\s*`, "gi");

/** "[caring] Oh no!" -> ["Oh no!", "caring"] */
export function takeTag(text) {
  const found = text.match(TAG());
  if (!found) return [text, ""];
  const word = found[0].replace(/[\s[\]():]/g, "").toLowerCase();
  return [text.replace(TAG(), " ").trim(), also[word] || word];
}

/** Cuts the streaming answer into sentences, so the first one can be spoken while the rest is still coming. */
export class Sentences {
  constructor() { this.buf = ""; this.first = true; }
  feed(text) { this.buf += text; return this.take(false); }
  flush() { return this.take(true); }
  take(final) {
    const out = [];
    for (;;) {
      const m = this.buf.match(/[.!?…]+["'”’)\]]*(?=\s)|[।॥]|\n+/);
      let end = m ? m.index + m[0].length : final ? this.buf.length : -1;
      const limit = this.first ? 60 : 220, upTo = end < 0 ? this.buf.length : end;
      if (upTo > limit) { const c = [...this.buf.slice(0, upTo).matchAll(/[,;:](?=\s)/g)].map((x) => x.index + 1).filter((i) => i >= 8); if (c.length) end = c.filter((i) => i <= limit).pop() || c[0]; }
      if (end < 0 || !this.buf.trim()) break;
      const piece = this.buf.slice(0, end).trim();
      this.buf = this.buf.slice(end);
      if (piece) { out.push(piece); this.first = false; }
      if (!this.buf.trim()) { this.buf = ""; break; }
    }
    return out;
  }
}

/** Plain words for the voice: no links, symbols or formatting. */
export function clean(text, hindi) {
  return text.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/https?:\/\/(www\.)?([^\s/]+)\S*/g, "$2").replace(/^\s*([-*•]|#{1,6})\s+/gm, "")
    .replace(/₹\s?([\d,.]+)/g, hindi ? "$1 रुपये" : "$1 rupees").replace(/°\s?C\b/g, hindi ? " डिग्री" : " degrees").replace(/[*_`#|<>{}\\]/g, "").replace(/\s+/g, " ").trim();
}

// --- listening ---------------------------------------------------------------------------------------------------------

export class Ears {
  constructor() { this.level = 0; }

  async open() {
    if (this.stream?.active) return;
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    this.audio ||= new (window.AudioContext || window.webkitAudioContext)();
    if (this.audio.state === "suspended") await this.audio.resume();
    this.source = this.audio.createMediaStreamSource(this.stream);
    this.meter = this.audio.createAnalyser();
    this.meter.fftSize = 1024;
    this.source.connect(this.meter);
  }

  close() { this.stream?.getTracks().forEach((t) => t.stop()); this.stream = null; this.source?.disconnect(); }

  /** Records until you stop talking. Resolves with a Blob, or null if nothing was said. */
  async listen({ waitS = 7, maxS = 20, onLevel = () => {} } = {}) {
    await this.open();
    const type = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm", "audio/ogg"].find((t) => window.MediaRecorder?.isTypeSupported?.(t)) || "";
    const rec = new MediaRecorder(this.stream, type ? { mimeType: type } : {}), parts = [];
    rec.ondataavailable = (e) => e.data.size && parts.push(e.data);
    const samples = new Float32Array(this.meter.fftSize);
    let spoke = false, quietSince = 0, noise = 0.01;
    const started = performance.now();
    rec.start(250);
    this.stopNow = false;
    await new Promise((done) => {
      const tick = () => {
        this.meter.getFloatTimeDomainData(samples);
        let sum = 0; for (const s of samples) sum += s * s;
        const rms = Math.sqrt(sum / samples.length), now = performance.now();
        if (!spoke) noise = noise * 0.95 + rms * 0.05;
        this.level = Math.min(1, rms * 12); onLevel(this.level);
        const loud = rms > Math.max(0.02, noise * 3);
        if (loud) { spoke = true; quietSince = 0; } else if (spoke && !quietSince) quietSince = now;
        const finished = this.stopNow || (spoke && quietSince && now - quietSince > 1100) || (!spoke && now - started > waitS * 1000) || now - started > maxS * 1000;
        if (finished) done(); else requestAnimationFrame(tick);
      };
      tick();
    });
    await new Promise((done) => { rec.onstop = done; rec.stop(); });
    this.level = 0; onLevel(0);
    return spoke || this.stopNow ? new Blob(parts, { type: rec.mimeType || type || "audio/webm" }) : null;
  }

  stop() { this.stopNow = true; }
}

/** Speech -> text, through your cloud (Groq's Whisper, or Cloudflare's when Groq's share is used up). */
export async function hear(pass, blob, language = "") {
  const r = await fetch(`/api/hear${language ? `?language=${language}` : ""}`, { method: "POST", headers: { Authorization: `Bearer ${pass}`, "Content-Type": blob.type || "audio/webm" }, body: blob });
  if (!r.ok) throw new Error(r.status === 401 ? "not_paired" : "cant_hear");
  const got = await r.json();
  const made = got.nothing > 0.6 && /^(thank you\.?|thanks for watching\.?|you)$/i.test(got.text.trim());   // Whisper hears these in silence
  return { text: made ? "" : got.text, language: /^(hi|hindi)$/i.test(got.language) ? "hi" : "en" };
}

function silence() {   // a tenth of a second of nothing, as a WAV file
  const n = 800, b = new DataView(new ArrayBuffer(44 + n * 2)), w = (o, s) => [...s].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0)));
  w(0, "RIFF"); b.setUint32(4, 36 + n * 2, true); w(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
  b.setUint32(24, 8000, true); b.setUint32(28, 16000, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); w(36, "data"); b.setUint32(40, n * 2, true);
  return URL.createObjectURL(new Blob([b.buffer], { type: "audio/wav" }));
}

// --- speaking ------------------------------------------------------------------------------------------------------------

export class Mouth {
  constructor(pass) {
    this.pass = pass;
    this.queue = [];
    this.player = new Audio();
    this.player.setAttribute("playsinline", "");
    this.cloudVoice = true;
    this.onLevel = () => {};
    this.onDone = () => {};
  }

  /** iOS only lets a page play sound after a tap: call this from one. */
  unlock() {
    this.player.src = silence();
    this.player.play().catch(() => {});
    window.speechSynthesis?.speak(new SpeechSynthesisUtterance(""));
  }

  say(text, hindi = false, feels = "") {
    const words = clean(text, hindi);
    if (!words) return;
    this.queue.push({ words, hindi, feels, audio: this.fetchVoice(words, hindi, feels) });
    if (!this.busy) this.next();
  }

  fetchVoice(words, hindi, feels) {
    if (!this.cloudVoice) return Promise.resolve(null);   // then the phone's own voice speaks
    return fetch("/api/say", { method: "POST", headers: { Authorization: `Bearer ${this.pass}`, "Content-Type": "application/json" }, body: JSON.stringify({ text: words, language: hindi ? "hi" : "en", feels }) })
      .then((r) => { if (r.status === 204) { this.cloudVoice = false; setTimeout(() => (this.cloudVoice = true), 600000); return null; } return r.ok ? r.blob() : null; })
      .catch(() => null);
  }

  async next() {
    const item = this.queue.shift();
    if (!item) { this.busy = false; this.onLevel(0); this.onDone(); return; }
    this.busy = true;
    const audio = await item.audio;
    if (this.stopped) return;
    if (audio) {
      this.player.src = URL.createObjectURL(audio);
      this.player.onended = this.player.onerror = () => { URL.revokeObjectURL(this.player.src); this.next(); };
      this.pulse();
      return this.player.play().catch(() => this.speakHere(item));
    }
    this.speakHere(item);
  }

  speakHere(item) {
    const n = window.JarvisNative;
    if (n?.speak) { n.speak(item.words, item.hindi ? "hi" : "en", String(this.rate || 1)); this.waitNative(); return; }
    const s = window.speechSynthesis;
    if (!s) return this.next();
    const u = new SpeechSynthesisUtterance(item.words);
    u.lang = item.hindi ? "hi-IN" : "en-GB";
    const voices = s.getVoices().filter((v) => v.lang.replace("_", "-").startsWith(item.hindi ? "hi" : "en"));
    u.voice = voices.find((v) => /female|samantha|serena|kate|veena|lekha|google (uk|hindi)|en-in|hi-in/i.test(`${v.name} ${v.lang}`)) || voices[0] || null;
    u.rate = item.feels === "caring" || item.feels === "sorry" ? 0.92 : item.feels === "happy" ? 1.05 : 1;
    u.pitch = item.feels === "happy" || item.feels === "curious" ? 1.12 : item.feels === "sorry" ? 0.9 : 1;
    u.onend = u.onerror = () => this.next();
    this.pulse();
    s.speak(u);
  }

  waitNative() {
    clearInterval(this.watch);
    this.watch = setInterval(() => { if (!window.JarvisNative.speaking()) { clearInterval(this.watch); this.next(); } }, 120);
  }

  pulse() {
    cancelAnimationFrame(this.anim);
    const beat = () => { if (!this.busy) return this.onLevel(0); this.onLevel(0.35 + 0.3 * Math.abs(Math.sin(performance.now() / 140))); this.anim = requestAnimationFrame(beat); };
    beat();
  }

  stop() {
    this.queue = [];
    this.player.pause();
    window.speechSynthesis?.cancel();
    window.JarvisNative?.stopSpeaking?.();
    clearInterval(this.watch);
    this.busy = false;
    this.onLevel(0);
  }

  get speaking() { return this.busy; }
}
