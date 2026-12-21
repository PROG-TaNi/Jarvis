// This phone's own copy of everything: kept in the browser's database, still locked. Unlocked only in memory while the app is open.
const DB = "jarvis", VERSION = 1;
let db;

function ready() {
  if (db) return Promise.resolve(db);
  return new Promise((done, fail) => {
    const r = indexedDB.open(DB, VERSION);
    r.onupgradeneeded = () => {
      const d = r.result;
      d.createObjectStore("kv");
      d.createObjectStore("items", { keyPath: "k" });
      d.createObjectStore("pending", { keyPath: "k" });
    };
    r.onsuccess = () => { db = r.result; done(db); };
    r.onerror = () => fail(r.error);
  });
}

async function run(store, mode, work) {
  const d = await ready();
  return new Promise((done, fail) => {
    const t = d.transaction(store, mode), s = t.objectStore(store);
    const r = work(s);
    t.oncomplete = () => done(r && "result" in r ? r.result : undefined);
    t.onerror = () => fail(t.error);
  });
}

export const get = (key) => run("kv", "readonly", (s) => s.get(key));
export const set = (key, value) => run("kv", "readwrite", (s) => s.put(value, key));
export const all = (store) => run(store, "readonly", (s) => s.getAll());
export const put = (store, value) => run(store, "readwrite", (s) => s.put(value));
export const drop = (store, key) => run(store, "readwrite", (s) => s.delete(key));

/** Removed from the laptop, or "forget this phone": everything goes. */
export async function wipe() {
  if (db) { db.close(); db = null; }
  await new Promise((done) => { const r = indexedDB.deleteDatabase(DB); r.onsuccess = r.onerror = r.onblocked = () => done(); });
  localStorage.clear();
  if (self.caches) for (const name of await caches.keys()) await caches.delete(name);
}
