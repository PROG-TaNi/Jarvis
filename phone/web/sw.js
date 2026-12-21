// Keeps the app working without internet, and shows notifications while it's closed. What a notification says arrives locked,
// and is opened here with the key that only your devices have.
const CACHE = "jarvis-v3";
const SHELL = ["/", "/index.html", "/app.js", "/brain.js", "/tools.js", "/voice.js", "/sphere.js", "/link.js", "/store.js", "/seal.js", "/brain.json", "/manifest.webmanifest", "/icon-192.png", "/logo.png", "/hud/ring-ticks.png", "/hud/ring-segments.png", "/hud/ring-inner.png"];

self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).catch(() => {})); self.skipWaiting(); });
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

// The newest version when online, the kept one when not.
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/") || url.pathname.endsWith(".apk")) return;
  e.respondWith((async () => {
    try {
      const fresh = await Promise.race([fetch(e.request), new Promise((_, no) => setTimeout(() => no(new Error("slow")), 5000))]);
      if (fresh.ok) (await caches.open(CACHE)).put(e.request, fresh.clone());
      return fresh;
    } catch {
      return (await caches.match(e.request, { ignoreSearch: true })) || (await caches.match("/")) || Response.error();
    }
  })());
});

function key() {
  return new Promise((done) => {
    const r = indexedDB.open("jarvis");
    r.onsuccess = () => {
      try {
        const g = r.result.transaction("kv").objectStore("kv").get("key");
        g.onsuccess = () => done(g.result || null);
        g.onerror = () => done(null);
      } catch { done(null); }
    };
    r.onerror = () => done(null);
  });
}

async function open(envelope) {
  const k = await key();
  if (!k) return null;
  const raw = Uint8Array.from(atob(envelope), (c) => c.charCodeAt(0));
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: raw.subarray(0, 12), additionalData: new TextEncoder().encode("bell") }, k, raw.subarray(12));
  return JSON.parse(new TextDecoder().decode(plain));
}

self.addEventListener("push", (e) => {
  e.waitUntil((async () => {
    let note = null, tag = "jarvis";
    try { const d = e.data.json(); tag = d.tag || tag; note = await open(d.v); } catch { /* shown plainly below */ }
    await self.registration.showNotification(note?.title || "Jarvis", { body: note?.body || "Open Jarvis to see it.", tag, icon: "/icon-192.png", badge: "/logo.png", renotify: true });
  })());
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil((async () => {
    const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (open.length) return open[0].focus();
    return self.clients.openWindow("/");
  })());
});
