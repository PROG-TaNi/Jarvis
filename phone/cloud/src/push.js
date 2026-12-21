// Notifications for a phone whose app is closed: the Web Push standard (RFC 8291 for the contents, RFC 8292 for who sends it).
// What is inside has already been sealed by one of your devices, so neither Apple, Google nor this server can read it.

const text = new TextEncoder();
const un64 = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const b64 = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

function join(...parts) {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

async function stretch(secret, salt, info, length) {
  const key = await crypto.subtle.importKey("raw", secret, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt, info }, key, length * 8));
}

export async function seal(sub, message, { salt = crypto.getRandomValues(new Uint8Array(16)), pair } = {}) {
  const theirs = un64(sub.keys.p256dh), auth = un64(sub.keys.auth);
  pair ||= await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
  const ours = new Uint8Array(await crypto.subtle.exportKey("raw", pair.publicKey));
  const their = await crypto.subtle.importKey("raw", theirs, { name: "ECDH", namedCurve: "P-256" }, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: their }, pair.privateKey, 256));
  const ikm = await stretch(shared, auth, join(text.encode("WebPush: info\0"), theirs, ours), 32);
  const key = await stretch(ikm, salt, text.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await stretch(ikm, salt, text.encode("Content-Encoding: nonce\0"), 12);
  const aes = await crypto.subtle.importKey("raw", key, "AES-GCM", false, ["encrypt"]);
  const sealed = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce }, aes, join(text.encode(message), new Uint8Array([2]))));
  return join(salt, new Uint8Array([0, 0, 16, 0, ours.length]), ours, sealed);
}

async function pass(endpoint, env) {
  const jwk = JSON.parse(env.PUSH_KEY);
  const key = await crypto.subtle.importKey("jwk", { ...jwk, key_ops: ["sign"] }, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const claims = { aud: new URL(endpoint).origin, exp: Math.floor(Date.now() / 1000) + 43_200, sub: env.PUSH_CONTACT };
  const said = `${b64(text.encode('{"typ":"JWT","alg":"ES256"}'))}.${b64(text.encode(JSON.stringify(claims)))}`;
  const signed = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, text.encode(said));
  return `vapid t=${said}.${b64(signed)}, k=${publicKey(env)}`;
}

/** What a browser needs to subscribe. */
export function publicKey(env) {
  if (!env.PUSH_KEY) return "";
  const jwk = JSON.parse(env.PUSH_KEY);
  return b64(join(new Uint8Array([4]), un64(jwk.x), un64(jwk.y)));
}

/** Returns the push service's HTTP status; 404 and 410 mean the phone doesn't want any more. */
export async function push(sub, message, env) {
  try {
    if (!env.PUSH_KEY || !/^https:\/\//.test(sub.endpoint)) return 0;
    const r = await fetch(sub.endpoint, {
      method: "POST", body: await seal(sub, message), signal: AbortSignal.timeout(8000),
      headers: { Authorization: await pass(sub.endpoint, env), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", TTL: "43200", Urgency: "high" },
    });
    if (!r.ok) console.log("push was refused", r.status, (await r.text()).slice(0, 200));
    return r.status;
  } catch (e) {
    console.log("push failed", e.name);
    return 0;
  }
}
