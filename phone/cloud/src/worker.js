// Jarvis's address on the internet: it hands out the web app, and for your own paired phones it passes questions on to
// the free AI services, so that their keys never have to be on a phone.
import { WorkerEntrypoint } from "cloudflare:workers";
import { Home } from "./home.js";
import { publicKey } from "./push.js";
import setup from "./setup.json";   // written by phone/build.py from config.yaml

export { Home };

const OPEN = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Authorization, Content-Type", "Access-Control-Expose-Headers": "X-Voice, Retry-After", "Access-Control-Max-Age": "86400" };
const json = (value, status = 200) => new Response(JSON.stringify(value), { status, headers: { ...OPEN, "Content-Type": "application/json" } });
const MAX_BODY = 12_000_000;

export default class extends WorkerEntrypoint {
  async fetch(request) {
    const { env } = this, url = new URL(request.url), path = url.pathname;
    if (!path.startsWith("/api/")) return env.ASSETS.fetch(request);
    if (request.method === "OPTIONS") return new Response(null, { headers: OPEN });
    const home = env.HOME.get(env.HOME.idFromName("home"));
    try {
      if (path === "/api/live") return home.fetch(request);
      if (path === "/api/hello") return json({ jarvis: setup.version, push: publicKey(env) });
      if (request.method !== "POST") return json({ error: "not here" }, 404);
      if (Number(request.headers.get("Content-Length") || 0) > MAX_BODY) return json({ error: "too big" }, 413);
      if (path === "/api/pair") {
        const { code, name, kind } = await request.json();
        const got = await home.pair(code, name, kind);
        return json(got, got.error ? 403 : 200);
      }
      const me = await home.who((request.headers.get("Authorization") || "").replace(/^Bearer /, ""));
      if (!me) return json({ error: "not paired" }, 401);
      if (path === "/api/ask") return await this.ask(home, request);
      if (me.only_ask) return json({ error: "not allowed" }, 403);
      if (path.startsWith("/api/ai/")) return await this.think(path.slice(8), request);
      if (path === "/api/hear") return await this.hear(request, url.searchParams.get("language"));
      if (path === "/api/say") return await this.say(await request.json());
      return json({ error: "not here" }, 404);
    } catch (e) {
      console.log(path, e.name, String(e.message).slice(0, 200));
      return json({ error: "That didn't work." }, e.name === "TimeoutError" ? 504 : 502);
    }
  }

  // --- thinking ---------------------------------------------------------------------------------------

  /** Passes the request on as it is, with the key added. Which model to ask next if one is used up is decided on the phone. */
  async think(provider, request) {
    const p = setup.providers[provider], body = await request.json();
    if (!p || !p.models.includes(body.model)) return json({ error: "no such model" }, 404);
    if (provider === "cloudflare") return this.own(body);
    const key = this.env[p.key];
    if (!key) return json({ error: "no key" }, 402);
    return passed(await fetch(`${p.url}/chat/completions`, { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify(body) }));
  }

  async own({ model, options, ...body }) {   // "options" (rejectIfBusy) is for the REST address only
    try {
      return passed(await this.env.AI.run(model, body, { returnRawResponse: true }));
    } catch (e) {   // "4006: you have used up your daily free allocation of 10,000 neurons", "3040: out of capacity"
      const limit = /4006|neurons/i.test(e.message), busy = /3040|capacity|busy/i.test(e.message);
      return json({ error: { message: limit ? "daily limit" : busy ? "busy" : String(e.message).slice(0, 200) } }, limit || busy ? 429 : 502);
    }
  }

  // --- hearing and speaking ------------------------------------------------------------------------------

  async hear(request, language) {
    const audio = await request.arrayBuffer(), type = request.headers.get("Content-Type") || "audio/wav", { env } = this;
    if (!audio.byteLength) return json({ error: "nothing recorded" }, 400);
    if (env.GROQ_API_KEY) {
      const form = new FormData();
      form.append("file", new Blob([audio], { type }), /mp4|m4a|aac/.test(type) ? "a.m4a" : /webm/.test(type) ? "a.webm" : /ogg/.test(type) ? "a.ogg" : "a.wav");
      form.append("model", setup.hear.groq);
      form.append("response_format", "verbose_json");
      form.append("temperature", "0");
      if (language) form.append("language", language);
      const r = await fetch(`${setup.providers.groq.url}/audio/transcriptions`, { method: "POST", headers: { Authorization: `Bearer ${env.GROQ_API_KEY}` }, body: form, signal: AbortSignal.timeout(12_000) }).catch(() => null);
      if (r?.ok) {
        const { text, language: heard, segments } = await r.json();
        return json({ text: (text || "").trim(), language: heard, nothing: segments?.length ? Math.max(...segments.map((s) => s.no_speech_prob || 0)) : 1 });
      }
      if (r) console.log("groq can't hear", r.status);
    }
    const bytes = new Uint8Array(audio);
    let s = "";
    for (let i = 0; i < bytes.length; i += 32_766) s += btoa(String.fromCharCode(...bytes.subarray(i, i + 32_766)));
    const r = await env.AI.run(setup.hear.cloudflare, { audio: s, condition_on_previous_text: false, ...(language ? { language } : {}) });
    return json({ text: (r.text || "").trim(), language: r.transcription_info?.language || "", nothing: 0 });
  }

  /** A human-sounding voice, as long as there is a free share left. Otherwise 204, and the phone uses its own. */
  async say({ text, language, feels, voice }) {
    const { env } = this, words = String(text || "").slice(0, 1000), hindi = language === "hi";
    if (!words) return new Response(null, { status: 204, headers: OPEN });
    if (env.DEEPGRAM_API_KEY) {
      const model = voice || setup.say.deepgram[hindi ? "hi" : "en"];
      const r = await fetch(`https://api.deepgram.com/v2/speak?model=${encodeURIComponent(model)}&encoding=mp3&mip_opt_out=true`, {
        method: "POST", headers: { Authorization: `Token ${env.DEEPGRAM_API_KEY}`, "Content-Type": "application/json" }, body: JSON.stringify({ text: words }), signal: AbortSignal.timeout(10_000) }).catch(() => null);
      if (r?.ok) return new Response(r.body, { headers: { ...OPEN, "Content-Type": "audio/mpeg", "X-Voice": "deepgram" } });
      console.log("deepgram", r?.status);
    }
    return new Response(null, { status: 204, headers: OPEN });
  }

  // --- "Hey Siri, ask Jarvis" ---------------------------------------------------------------------------------

  /** One question from Apple's Shortcuts, answered as plain text for Siri to read out. */
  async ask(home, request) {
    const type = request.headers.get("Content-Type") || "", body = /json/.test(type) ? (await request.json()).text : /form/.test(type) ? (await request.formData()).get("text") : await request.text();
    const words = String(body || "").trim().slice(0, 1500), plain = (s) => new Response(s, { headers: { ...OPEN, "Content-Type": "text/plain; charset=utf-8" } });
    if (!words) return plain("I didn't hear anything.");
    const said = await home.ask(words);
    if (said) return plain(said);
    const now = new Date().toLocaleString("en-GB", { timeZone: setup.zone, weekday: "long", day: "numeric", month: "long", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true });
    const messages = [{ role: "system", content: setup.siri }, { role: "user", content: `[It is ${now}.]\n\n${words}` }];
    for (const { provider, id, params } of setup.siri_models) {
      const r = await this.think(provider, new Request("https://x/", { method: "POST", body: JSON.stringify({ model: id, messages, max_completion_tokens: 500, stream: false, ...params }) })).catch(() => null);
      const text = r?.ok ? (await r.json()).choices?.[0]?.message?.content : "";
      if (text?.trim()) return plain(text.replace(/\[\w+\]\s*/g, "").trim());
    }
    return plain("I can't think right now. Try again in a minute.");
  }
}

function passed(r) {
  const headers = new Headers(OPEN);
  for (const h of ["Content-Type", "Retry-After"]) if (r.headers.has(h)) headers.set(h, r.headers.get(h));
  return new Response(r.body, { status: r.status, headers });
}
