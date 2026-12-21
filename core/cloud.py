"""The line to your phones: this laptop and every paired phone share one notebook, list of people, reminders and conversation.

Everything goes through your own free Cloudflare account (phone/cloud), locked with a key that only your devices have (core/seal.py).
When the line is down, each device simply works with its own copy, and what changed meanwhile is sent when it's back. If the
same thing was changed on two devices, the newer change wins, and the older one is kept in the cloud for 30 days.

What the phone asks the laptop to do goes through the same Jarvis, the same gate and the same "ask me first" rules; only the
question comes up on the phone instead of out loud here. Your mail and what came from it never leave this laptop this way.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from pathlib import Path
from typing import Callable

from core.logging_setup import log_action
from core.seal import Seal, Secrets, invite, new_code, shown

log = logging.getLogger("jarvis.cloud")

PING_S = 20                 # the cloud thinks a device is asleep after 45 s without one
KEEP_TALKS_S = 30 * 86400   # conversations are kept for 30 days, then deleted here and in the cloud
ANSWER_S = 120              # how long a question on the phone waits for a yes
SHARED_SETTINGS = ("assistant.user_name", "weather.home", "look.colour", "look.follow")   # the colour: the phones' sphere looks like the laptop's
_MINE = ("note", "person", "remind", "set")   # kinds this laptop has a store for; chat is only added to


def _hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


class Cloud:
    def __init__(self, cfg, assistant, data: Path, settings=None, notifier=None, connect: Callable | None = None):
        self._cfg, self._a, self._data, self._settings, self._notifier = cfg, assistant, data / "phone", settings, notifier
        self._secrets = Secrets(data / "phone.key")
        self._connect = connect   # for the tests
        self._ws = None
        self._seal: Seal | None = None
        self.url = ""
        self.devices: list[dict] = []
        self.online = False
        self.listeners: list[Callable[[], None]] = []
        self._state = self._read("state.json", {"rev": 0, "known": {}})
        self._talks: dict[str, dict] = self._read("talks.json", {})
        self._ids = iter(range(1, 1 << 62))
        self._waiting: dict[int, asyncio.Future] = {}
        self._questions: dict[str, asyncio.Future] = {}
        self._dirty = asyncio.Event()
        self._applying = False
        self._from_phone: set[str] = set()   # jobs started from a phone, whose end the phone hears about
        self._battery_told = 0.0
        self._background: set[asyncio.Task] = set()
        self.load()

    # --- set up ------------------------------------------------------------------------------------------------

    def load(self) -> bool:
        s = self._secrets.load()
        if not s:
            return False
        self.url, self._pass = s["url"].rstrip("/"), s["pass"]
        self._seal = Seal(bytes.fromhex(s["key"]))
        return True

    @property
    def ready(self) -> bool:
        return self._seal is not None

    def _read(self, name: str, empty):
        try:
            return json.loads((self._data / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty

    def _write(self, name: str, value) -> None:
        self._data.mkdir(parents=True, exist_ok=True)
        temp = self._data / f"{name}.tmp"
        temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        temp.replace(self._data / name)

    def watch(self) -> None:
        """Hear about every change on this laptop."""
        ctx = self._a.context
        for store in (ctx.notebook, ctx.people, ctx.reminders):
            store.listeners.append(self._changed)
        if self._settings:
            self._settings.listeners.append(lambda key, value: self._changed() if key in SHARED_SETTINGS else None)
        ctx.jobs.listeners.append(self._job)
        ctx.phone = self
        self._a.on_turn = self._turn

    def _changed(self) -> None:
        if not self._applying:
            self._dirty.set()

    def status(self) -> dict:
        return {"ready": self.ready, "online": self.online, "url": self.url, "devices": [d for d in self.devices if d.get("kind") != "laptop"]}

    def _tell_app(self) -> None:
        for listener in self.listeners:
            try:
                listener()
            except Exception:  # noqa: BLE001
                log.exception("a phone listener failed")

    # --- the line --------------------------------------------------------------------------------------------------

    async def run(self) -> None:
        """Keeps the line open for as long as Jarvis runs. Does nothing at all until the phone apps have been set up."""
        wait, refused = 2.0, 0
        while True:
            if not self.ready and not self.load():
                await asyncio.sleep(60)
                continue
            try:
                await self._session()
                wait, refused = 2.0, 0
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001  (no internet, the cloud is restarting ...)
                if self.online:
                    log.info("the line to the phones is down: %s", type(e).__name__)
                elif wait >= 60 and not refused:
                    log.info("can't reach the phones' cloud: %s", type(e).__name__)
                if "not paired" in str(e):   # can happen for a moment while the cloud is being updated; if it lasts, ask less often
                    refused += 1
                    if refused == 3:
                        log.error("the cloud doesn't know this laptop any more: set the phone apps up again (phone/publish.py)")
                    wait = min(30.0 * 2 ** (refused - 1), 600.0)
            finally:
                self._ws, self.online = None, False
                for f in self._waiting.values():
                    f.cancel()
                self._waiting.clear()
                self._tell_app()
            await asyncio.sleep(wait * random.uniform(0.8, 1.2))
            if not refused:
                wait = min(wait * 2, 120.0)

    async def _session(self) -> None:
        url = self.url.replace("https://", "wss://").replace("http://", "ws://") + "/api/live"
        if self._connect:
            ws = await self._connect(url, self._pass)
        else:
            import ssl

            import certifi
            from websockets.asyncio.client import connect

            # certifi's list, as for every other request: Windows' own store can hold an expired certificate that breaks the check
            trust = ssl.create_default_context(cafile=certifi.where()) if url.startswith("wss://") else None
            ws = await connect(url, subprotocols=["jarvis", f"laptop.{self._pass}"], ping_interval=30, max_size=2 ** 21, open_timeout=15, ssl=trust)
        async with ws:
            self._ws = ws
            reader = asyncio.create_task(self._read_all(ws))
            try:
                await self._call({"t": "since", "rev": self._state["rev"]}, wait=False)
                self.online = True
                log.info("the line to the phones is open")
                self._tell_app()
                self._dirty.set()
                await asyncio.gather(reader, self._keep_alive(ws), self._push_loop())
            finally:
                reader.cancel()

    async def _keep_alive(self, ws) -> None:
        while True:
            await asyncio.sleep(PING_S)
            await ws.send("ping")
            self._watch_battery()

    async def _read_all(self, ws) -> None:
        from websockets.exceptions import ConnectionClosed

        try:
            await self._read_each(ws)
        except ConnectionClosed:
            pass
        if ws.close_code == 4001:
            raise ConnectionError("not paired")
        raise ConnectionError(f"closed ({ws.close_code})")

    async def _read_each(self, ws) -> None:
        async for raw in ws:
            if raw == "pong":
                continue
            try:
                m = json.loads(raw)
            except ValueError:
                continue
            try:
                await self._got(m)
            except Exception:  # noqa: BLE001  (one strange message must not close the line)
                log.exception("a message from the cloud couldn't be handled")

    async def _call(self, m: dict, wait: bool = True) -> dict:
        if self._ws is None:
            raise ConnectionError("offline")
        m["id"] = n = next(self._ids)
        future = self._waiting[n] = asyncio.get_running_loop().create_future()
        await self._ws.send(json.dumps(m, ensure_ascii=False))
        if not wait:
            self._waiting.pop(n, None)
            return {}
        try:
            async with asyncio.timeout(20):
                return await future
        finally:
            self._waiting.pop(n, None)

    async def _got(self, m: dict) -> None:
        t = m.get("t")
        if t == "re":
            if (f := self._waiting.get(m.get("re"))) and not f.done():
                f.set_result(m)
        elif t == "items":
            self._take(m.get("items") or [])
            if m.get("page") and m.get("more"):
                await self._call({"t": "since", "rev": self._state["rev"]}, wait=False)
        elif t == "who":
            self.devices = m.get("devices") or []
            self._tell_app()
        elif t == "post":
            if m.get("n"):
                await self._ws.send(json.dumps({"t": "got", "n": m["n"]}))
            try:
                note = self._seal.open(m.get("v", ""), "post")
            except ValueError:
                return log.warning("a message from %s couldn't be opened", m.get("from"))
            self._later(self._post(str(m.get("from")), note))
        elif t == "ask":   # Siri: it gets an answer in words only
            self._later(self._siri(str(m.get("ask")), str(m.get("text", ""))))

    def _later(self, work) -> None:
        task = asyncio.create_task(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    # --- keeping the shared things the same everywhere ------------------------------------------------------------

    def _mine(self) -> dict[str, dict]:
        """Everything this laptop shares, as it is now."""
        ctx, out = self._a.context, {}
        for i in ctx.notebook.all():
            out[f"note/{i['id']}"] = {"about": i["about"], "text": i["text"]}
        for i in ctx.people.all():
            out[f"person/{i['id']}"] = {"name": i["name"], "mail": i["mail"]}
        for i in ctx.reminders.all():
            out[f"remind/{i['id']}"] = {"text": i["text"], "due": i["due"], "done": i["done"], "by": i["by"]}
        for key in SHARED_SETTINGS:
            out[f"set/{key}"] = {"value": self._cfg.get(key, "") or ""}
        return out

    def changes(self) -> list[dict]:
        """What is different from what the cloud last had."""
        known, now, out = self._state["known"], int(time.time() * 1000), []
        for k, value in self._mine().items():
            if known.get(k, {}).get("h") != _hash(value):
                out.append({"k": k, "v": self._seal.close(value, k), "at": now, "base": known.get(k, {}).get("rev", 0), "h": _hash(value)})
        mine = self._mine()
        for k, was in known.items():
            if k.split("/")[0] in _MINE and k not in mine and was.get("h") != "gone" and not k.startswith("set/"):
                out.append({"k": k, "gone": True, "at": now, "base": was.get("rev", 0), "h": "gone"})
        return out

    async def _push_loop(self) -> None:
        while True:
            await self._dirty.wait()
            self._dirty.clear()
            await asyncio.sleep(0.5)   # a few changes in a row go together
            out = self.changes()
            for start in range(0, len(out), 100):
                part = out[start:start + 100]
                reply = await self._call({"t": "put", "items": [{k: v for k, v in i.items() if k != "h"} for i in part]})
                hashes = {i["k"]: i["h"] for i in part}
                for d in reply.get("done", []):
                    self._state["known"][d["k"]] = {"rev": d["rev"], "h": hashes.get(d["k"], "")}
                self._take(reply.get("back", []))
            if out:
                self._write("state.json", self._state)
                log_action("phone_sync", sent=len(out))

    def _take(self, items: list[dict]) -> None:
        """Changes from the other devices."""
        if not items:
            return
        self._applying = True
        try:
            for i in items:
                self._apply(i)
                self._state["rev"] = max(self._state["rev"], int(i.get("rev") or 0))
        finally:
            self._applying = False
        self._write("state.json", self._state)
        self._write("talks.json", self._talks)
        self._dirty.set()   # a store may have changed what it was given (a too-long note): send the result back

    def _apply(self, i: dict) -> None:
        k, rev, gone = str(i.get("k")), int(i.get("rev") or 0), bool(i.get("gone"))
        kind, _, id = k.partition("/")
        if kind == "chat":
            if gone:
                self._talks.pop(k, None)
            else:
                self._talks[k] = {"at": i.get("at"), "dev": i.get("dev"), "v": i.get("v")}
                if i.get("dev") != "laptop":
                    self._heard_elsewhere(k, i)
            self._state["known"][k] = {"rev": rev, "h": ""}
            return
        if kind not in _MINE:
            return
        value = None
        if not gone:
            try:
                value = self._seal.open(i.get("v", ""), k)
            except ValueError:
                return log.warning("%s couldn't be opened", kind)
        ctx = self._a.context
        try:
            if kind == "note":
                ctx.notebook.remove([id]) if gone else ctx.notebook.save(value["text"], value.get("about", ""), id)
            elif kind == "person":
                ctx.people.remove([id]) if gone else ctx.people.save(value["name"], value["mail"], id)
            elif kind == "remind":
                ctx.reminders.remove([id]) if gone else ctx.reminders.save(value["text"], float(value["due"]), id, str(value.get("by") or "phone"), bool(value.get("done")))
            elif kind == "set" and not gone and id in SHARED_SETTINGS and self._settings:
                self._settings.change(id, value.get("value", ""))
        except (ValueError, KeyError, TypeError) as e:
            log.warning("a %s from the phone wasn't taken: %s", kind, e)
        self._state["known"][k] = {"rev": rev, "h": "gone" if gone else _hash(value)}

    # --- the conversation -----------------------------------------------------------------------------------------

    def _turn(self, said: str, answer: str, device: str) -> None:
        """A turn on this laptop, or one of a phone's that the laptop answered. Never one with your mail in it (the assistant checks)."""
        if not self.ready:
            return
        at = int(time.time() * 1000)
        k = f"chat/{at}-l"
        value = {"you": said, "jarvis": answer, "on": device or "laptop"}
        self._talks[k] = {"at": at, "dev": "laptop", "v": self._seal.close(value, k)}
        self._state["known"][k] = {"rev": 0, "h": "sent"}
        self._write("talks.json", self._talks)
        if self._ws is not None:
            self._later(self._send_talk(k))

    async def _send_talk(self, k: str) -> None:
        try:
            t = self._talks[k]
            reply = await self._call({"t": "put", "items": [{"k": k, "v": t["v"], "at": t["at"], "base": 0}]})
            for d in reply.get("done", []):
                self._state["known"][d["k"]] = {"rev": d["rev"], "h": "sent"}
        except Exception as e:  # noqa: BLE001
            log.info("a turn wasn't shared: %s", type(e).__name__)

    def _heard_elsewhere(self, k: str, i: dict) -> None:
        """You talked to Jarvis on the phone a moment ago: the laptop's Jarvis knows what about."""
        if time.time() * 1000 - float(i.get("at") or 0) > 10 * 60 * 1000:
            return
        try:
            t = self._seal.open(i["v"], k)
        except (ValueError, KeyError):
            return
        self._a.chat.elsewhere(str(t.get("you", "")), str(t.get("jarvis", "")), str(t.get("on") or "phone"))

    def earlier(self, days: float = 30) -> list[dict]:
        """The conversations of the last days, on every device, oldest first."""
        since, out = (time.time() - days * 86400) * 1000, []
        for k, t in sorted(self._talks.items(), key=lambda kv: kv[1].get("at") or 0):
            if (t.get("at") or 0) >= since:
                try:
                    out.append({"at": t["at"] / 1000, **self._seal.open(t["v"], k)})
                except (ValueError, KeyError):
                    continue
        return out

    def tidy(self) -> None:
        old = time.time() * 1000 - KEEP_TALKS_S * 1000
        for k in [k for k, t in self._talks.items() if (t.get("at") or 0) < old]:
            del self._talks[k]
        self._write("talks.json", self._talks)

    # --- what a phone asks this laptop ------------------------------------------------------------------------------

    def _name(self, device_id: str) -> str:
        d = next((d for d in self.devices if d.get("id") == device_id), None)
        return {"iphone": "iPhone", "android": "Android phone"}.get((d or {}).get("kind"), "phone")

    async def _post(self, src: str, m: dict) -> None:
        kind = m.get("kind")
        if kind == "ask":
            await self._asked(src, m)
        elif kind == "answer":
            if (f := self._questions.get(str(m.get("q")))) and not f.done():
                f.set_result(bool(m.get("yes")))
        elif kind == "status?":
            await self.send(src, {"kind": "status", **self._laptop_now()})

    async def _asked(self, src: str, m: dict) -> None:
        ask, device = str(m.get("id", "")), self._name(src)
        text = " ".join(str(m.get("text", "")).split())[:2000]
        if not text:
            return
        late = time.time() * 1000 - float(m.get("at") or 0) > 60_000   # it waited until the laptop was on
        pieces: list[str] = []
        sending: list[asyncio.Task] = []

        def said(piece: str, feels: str = "") -> None:
            pieces.append(piece)
            if not late:   # in order, each after the one before, and all before "done"
                sending.append(asyncio.create_task(self._in_turn(sending[-1] if sending else None, src, {"kind": "said", "ask": ask, "text": piece, "feels": feels})))

        async def question(words: str) -> bool:
            q = f"{ask}.{next(self._ids)}"
            self._questions[q] = future = asyncio.get_running_loop().create_future()
            await self.send(src, {"kind": "question", "ask": ask, "q": q, "text": words}, keep=ANSWER_S, push=("Jarvis on your laptop asks", words))
            try:
                async with asyncio.timeout(ANSWER_S):
                    return await future
            except TimeoutError:
                return False
            finally:
                self._questions.pop(q, None)

        log_action("phone_request", device=device, late=late)
        answer = await self._a.from_phone(text, device, said, question, str(m.get("language") or ""))
        if sending:
            await asyncio.gather(*sending, return_exceptions=True)
        whole = " ".join(pieces).strip() or answer
        await self.send(src, {"kind": "done", "ask": ask, "text": whole}, keep=3 * 86400, push=("Jarvis on your laptop", whole) if late else None)

    async def _in_turn(self, before: asyncio.Task | None, to: str, message: dict) -> None:
        if before:
            await asyncio.gather(before, return_exceptions=True)
        await self.send(to, message)

    async def _siri(self, ask: str, text: str) -> None:
        pieces: list[str] = []

        async def never(words: str) -> bool:   # Siri can't show a question: that needs the app
            pieces.append(f"I need your yes for that, so ask me in the app. {words}")
            return False

        try:
            async with asyncio.timeout(20):
                await self._a.from_phone(text, "iPhone, through Siri", lambda piece, feels="": pieces.append(piece), never)
        except TimeoutError:
            pieces.append("I'm still working on it.")
        if self._ws is not None:
            await self._ws.send(json.dumps({"t": "said", "ask": ask, "text": " ".join(pieces).strip() or "Done."}, ensure_ascii=False))

    def _laptop_now(self) -> dict:
        from tools import hardware, win

        b = hardware.battery()
        jobs = [{"title": j.title, "status": j.status, "progress": j.progress} for j in self._a.context.jobs.all()[-5:]] if hasattr(self._a.context.jobs, "all") else []
        return {"battery": round(b.percent) if b else None, "charging": bool(b and b.plugged), "locked": win.locked(), "jobs": jobs, "at": time.time()}

    # --- telling the phones -----------------------------------------------------------------------------------------

    async def send(self, to: str, message: dict, keep: int = 0, push: tuple[str, str] | None = None) -> dict:
        """To one device, or "phones". `keep`: seconds it may wait for a phone that is off. `push`: (title, words) for a notification."""
        if not self.ready or self._ws is None:
            return {"to": 0}
        body = {"t": "send", "to": to, "v": self._seal.close(message, "post"), "keep": keep}
        if push:
            body["push"] = self._seal.close({"title": push[0], "body": push[1][:300]}, "bell")
        try:
            return await self._call(body)
        except Exception as e:  # noqa: BLE001
            log.info("the phone wasn't told: %s", type(e).__name__)
            return {"to": 0}

    def tell(self, title: str, words: str, extra: dict | None = None) -> None:
        """A notification on your phones, e.g. that a document is ready."""
        if self.ready:
            self._later(self.send("phones", {"kind": "note", "title": title, "text": words, **(extra or {})}, keep=86400, push=(title, words)))

    def _job(self, job) -> None:
        if self._a.context.remote and job.running:
            self._from_phone.add(job.id)
        elif not job.running and job.id in self._from_phone:
            self._from_phone.discard(job.id)
            self.tell("Jarvis", f"{job.title}: {'done' if job.status == 'done' else job.status}. {job.detail}".strip())

    def _watch_battery(self) -> None:
        from tools import hardware

        b = hardware.battery()
        if b and not b.plugged and b.percent <= 12 and time.time() - self._battery_told > 3600:
            self._battery_told = time.time()
            self.tell("Laptop battery low", f"Your laptop is at {round(b.percent)} percent. Plug it in?")

    # --- adding and removing phones -----------------------------------------------------------------------------------

    async def invite(self) -> dict:
        """A new code for a phone, valid for ten minutes. Shown on the laptop's screen only."""
        s = self._secrets.load()
        if not s or self._ws is None:
            return {"error": "The phone link isn't online right now." if s else "The phone apps haven't been set up yet: run phone\\publish.py."}
        code = new_code()
        reply = await self._call({"t": "invite", **invite(bytes.fromhex(s["key"]), code)})
        if reply.get("error"):
            return {"error": reply["error"]}
        log_action("phone_invite")
        return {"code": shown(code), "link": f"{self.url}/#p={code}", "qr": qr(f"{self.url}/#p={code}"), "until": time.time() + 600}

    async def remove(self, device: str) -> None:
        await self._call({"t": "remove", "device": device}, wait=False)
        log_action("phone_removed", device=device)


def qr(text: str) -> str:
    """A QR code as an SVG picture (data: address), for the app."""
    import segno

    return segno.make(text, error="m").svg_data_uri(dark="#0b1d2e", light="#e8fbff", scale=6, border=2)
