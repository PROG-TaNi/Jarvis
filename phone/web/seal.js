// The lock: the same as core/seal.py on the laptop. The shared key is kept as a key the browser can use but never hand out.
const enc = new TextEncoder(), dec = new TextDecoder();
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

export const b64 = (bytes) => { let s = ""; const a = new Uint8Array(bytes); for (let i = 0; i < a.length; i += 32768) s += String.fromCharCode(...a.subarray(i, i + 32768)); return btoa(s); };
export const un64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const hex = (bytes) => [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");

export async function keyFrom(raw, extractable = false) {
  return crypto.subtle.importKey("raw", raw, "AES-GCM", extractable, ["encrypt", "decrypt"]);
}

export async function close(key, value, aad) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const sealed = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: enc.encode(aad) }, key, enc.encode(JSON.stringify(value)));
  const out = new Uint8Array(12 + sealed.byteLength);
  out.set(iv); out.set(new Uint8Array(sealed), 12);
  return b64(out);
}

export async function open(key, envelope, aad) {
  const raw = un64(envelope);
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: raw.subarray(0, 12), additionalData: enc.encode(aad) }, key, raw.subarray(12));
  return JSON.parse(dec.decode(plain));
}

export function tidyCode(typed) {
  return String(typed || "").toUpperCase().replace(/I/g, "1").replace(/L/g, "1").replace(/O/g, "0").replace(/U/g, "V").split("").filter((c) => ALPHABET.includes(c)).join("");
}

/** The code from the laptop's screen -> {wrap: key that opens the shared key, proof: what the cloud checks}. */
export async function stretch(code) {
  const base = await crypto.subtle.importKey("raw", enc.encode(tidyCode(code)), "PBKDF2", false, ["deriveBits"]);
  const bits = new Uint8Array(await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: enc.encode("jarvis-pair-1"), iterations: 200000 }, base, 512));
  return { wrap: await keyFrom(bits.slice(0, 32)), proof: hex(bits.slice(32)) };
}

export async function sha256(text) {
  return hex(await crypto.subtle.digest("SHA-256", enc.encode(text)));
}
