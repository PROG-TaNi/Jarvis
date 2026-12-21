"""The laptop, the cloud and a phone together: pairing, sharing the notebook, and a request from the phone that the laptop answers.

The cloud runs on this laptop (Cloudflare's `wrangler dev`, without any account), so these only run where the build tools are:
set JARVIS_BUILD to their folder, or keep them in ~/JarvisBuild. No AI is asked; the laptop's Jarvis is a stand-in.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import socket
import subprocess
import time
from pathlib import Path

import httpx
import pytest

from core import seal
from core.cloud import Cloud
from tools.context import Context

BUILD = Path(os.environ.get("JARVIS_BUILD") or Path.home() / "JarvisBuild")
WRANGLER = BUILD / "cloudflare" / "node_modules" / "wrangler" / "bin" / "wrangler.js"
CLOUD = Path(__file__).resolve().parent.parent / "phone" / "cloud"
PASS = "laptop-pass-for-the-tests"

pytestmark = pytest.mark.skipif(not WRANGLER.exists(), reason="the phone build tools aren't installed")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(port: int, store: Path) -> subprocess.Popen:
    """The cloud on this laptop (wrangler dev), without Cloudflare's AI, which only works online."""
    from phone import build

    build.write()
    config = CLOUD / "wrangler.test.toml"
    config.write_text("\n".join(line for line in (CLOUD / "wrangler.toml").read_text(encoding="utf-8").split("\n")
                                if not line.startswith(("[ai]", "binding = \"AI\""))), encoding="utf-8")
    env = os.environ | {"WRANGLER_SEND_METRICS": "false", "CI": "1", "NO_COLOR": "1"}
    process = subprocess.Popen(["node", str(WRANGLER), "dev", "--config", config.name, "--port", str(port), "--ip", "127.0.0.1", "--persist-to", str(store),
                                "--var", f"OWNER_HASH:{hashlib.sha256(PASS.encode()).hexdigest()}", "--var", "PUSH_CONTACT:mailto:jarvis@example.com"],
                               cwd=CLOUD, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(90):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/hello", timeout=2).status_code == 200:
                return process
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    _stop(process)
    pytest.fail("the cloud didn't start")


def _stop(process: subprocess.Popen) -> None:
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)   # wrangler and the workerd it started
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()
    (CLOUD / "wrangler.test.toml").unlink(missing_ok=True)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    port = _free_port()
    process = _start(port, tmp_path_factory.mktemp("cloud"))
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        _stop(process)


class Stand_in:
    """The laptop's Jarvis, without voice or AI: it answers "Got: <text>", and asks a question first if the text says so."""

    def __init__(self, cfg, data: Path):
        from brain.conversation import Conversation

        self.context = Context(cfg, data)
        self.chat = Conversation()
        self.on_turn = lambda said, answer, device: None
        self.asked: list[tuple[str, str]] = []

    async def from_phone(self, text, device, said, ask, language=""):
        self.asked.append((text, device))
        if "ask me" in text and not await ask("Shall I?"):
            said("Okay, I won't.", "calm")
            return "Okay, I won't."
        said(f"Got: {text}", "happy")
        self.on_turn(text, f"Got: {text}", device)
        return f"Got: {text}"


class Phone:
    """What the web app does, in Python."""

    def __init__(self, url: str):
        self.url, self.messages = url, []

    async def pair(self, code: str, kind: str = "iphone") -> None:
        async with httpx.AsyncClient() as c:
            r = await c.post(f"{self.url}/api/pair", json={"code": seal.proof(code), "name": "Test phone", "kind": kind})
        r.raise_for_status()
        got = r.json()
        self.id, self.token = got["id"], got["token"]
        self.seal = seal.Seal(seal.accept(code, got["v"]))

    async def open(self):
        from websockets.asyncio.client import connect

        self.ws = await connect(self.url.replace("http", "ws") + "/api/live", subprotocols=["jarvis", f"{self.id}.{self.token}"])
        self.reader = asyncio.create_task(self._read())
        return self

    async def _read(self):
        from websockets.exceptions import ConnectionClosed

        try:
            async for raw in self.ws:
                if raw != "pong":
                    self.messages.append(json.loads(raw))
        except ConnectionClosed:
            pass

    async def wait_for(self, test, seconds: float = 10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            for m in self.messages:
                if test(m):
                    return m
            await asyncio.sleep(0.05)
        raise AssertionError(f"not received; got {[m.get('t') for m in self.messages]}")

    def opened(self, m):
        return self.seal.open(m["v"], "post") if m.get("t") == "post" else None

    async def send(self, m: dict):
        await self.ws.send(json.dumps(m))


@pytest.fixture
def laptop(server, tmp_path, cfg):
    key = os.urandom(32)
    secrets = seal.Secrets(tmp_path / "phone.key")
    secrets.save({"url": server, "pass": PASS, "key": key.hex()})
    jarvis = Stand_in(cfg, tmp_path)
    cloud = Cloud(cfg, jarvis, tmp_path)
    cloud.watch()
    return cloud, jarvis


async def _online(cloud: Cloud) -> asyncio.Task:
    task = asyncio.create_task(cloud.run())
    for _ in range(200):
        if cloud.online:
            return task
        await asyncio.sleep(0.05)
    raise AssertionError("the laptop didn't get online")


async def test_pairing_sharing_and_a_request_from_the_phone(laptop, server):
    cloud, jarvis = laptop
    running = await _online(cloud)
    try:
        jarvis.context.notebook.save("14 June 2001", "Birthday")
        jarvis.context.people.save("Rohan", "rohan@example.com")

        invite = await cloud.invite()
        assert invite["link"].startswith(server) and invite["qr"].startswith("data:image/svg")
        phone = Phone(server)
        with pytest.raises(httpx.HTTPStatusError):   # a wrong code gets nothing
            await phone.pair("0000-0000-0000")
        await phone.pair(invite["code"])
        with pytest.raises(httpx.HTTPStatusError):   # and the right one only works once
            await Phone(server).pair(invite["code"])
        await phone.open()

        # the phone gets the notebook, locked, and opens it with the key from the code
        await phone.send({"t": "since", "rev": 0, "id": 1})
        page = await phone.wait_for(lambda m: m.get("t") == "items" and m.get("page"))
        opened = {i["k"].split("/")[0]: phone.seal.open(i["v"], i["k"]) for i in page["items"] if not i["gone"]}
        assert opened["note"] == {"about": "Birthday", "text": "14 June 2001"} and opened["person"]["mail"] == "rohan@example.com"
        assert all("2001" not in i["v"] and "rohan" not in i["v"] for i in page["items"])   # the cloud only has locked envelopes

        # the phone writes a note: it arrives in the laptop's notebook
        k = "note/fromphone1"
        await phone.send({"t": "put", "id": 2, "items": [{"k": k, "v": phone.seal.close({"about": "", "text": "Buy milk"}, k), "at": int(time.time() * 1000), "base": 0}]})
        for _ in range(100):
            if any(i["text"] == "Buy milk" for i in jarvis.context.notebook.all()):
                break
            await asyncio.sleep(0.05)
        assert any(i["id"] == "fromphone1" and i["text"] == "Buy milk" for i in jarvis.context.notebook.all())
        assert any(d["id"] == phone.id and d["live"] for d in cloud.devices)

        # a request from the phone: the laptop's Jarvis answers it, and the answer comes back to the phone
        ask = {"kind": "ask", "id": "a1", "text": "lock the laptop", "at": int(time.time() * 1000)}
        await phone.send({"t": "send", "id": 3, "to": "laptop", "v": phone.seal.close(ask, "post")})
        done = await phone.wait_for(lambda m: (o := phone.opened(m)) and o.get("kind") == "done")
        assert phone.opened(done)["text"] == "Got: lock the laptop"
        assert jarvis.asked == [("lock the laptop", "iPhone")]

        # a question for the user shows up on the phone, and the phone's "yes" goes back
        ask = {"kind": "ask", "id": "a2", "text": "ask me first", "at": int(time.time() * 1000)}
        await phone.send({"t": "send", "id": 4, "to": "laptop", "v": phone.seal.close(ask, "post")})
        question = phone.opened(await phone.wait_for(lambda m: (o := phone.opened(m)) and o.get("kind") == "question"))
        assert question["text"] == "Shall I?"
        await phone.send({"t": "send", "id": 5, "to": "laptop", "v": phone.seal.close({"kind": "answer", "q": question["q"], "yes": True}, "post")})
        done = await phone.wait_for(lambda m: (o := phone.opened(m)) and o.get("kind") == "done" and o.get("ask") == "a2")
        assert phone.opened(done)["text"] == "Got: ask me first"

        # the turn was shared as a conversation, locked
        talk = await phone.wait_for(lambda m: m.get("t") == "items" and any(i["k"].startswith("chat/") for i in m["items"]))
        item = next(i for i in talk["items"] if i["k"].startswith("chat/"))
        assert phone.seal.open(item["v"], item["k"])["you"] == "lock the laptop"

        # "Hey Siri, ask Jarvis": a pass that can only ask; the laptop answers in words, and Siri's questions are never a yes
        await phone.send({"t": "siri", "id": 6})
        siri = (await phone.wait_for(lambda m: m.get("re") == 6))["pass"]
        async with httpx.AsyncClient(timeout=30) as c:
            said = await c.post(f"{server}/api/ask", headers={"Authorization": f"Bearer {siri}"}, json={"text": "what is the time"})
            assert said.status_code == 200 and said.text == "Got: what is the time"
            careful = await c.post(f"{server}/api/ask", headers={"Authorization": f"Bearer {siri}"}, json={"text": "ask me first"})
            assert careful.text.startswith("I need your yes for that, so ask me in the app.") and "Okay, I won't." in careful.text
            assert (await c.post(f"{server}/api/ask", headers={"Authorization": "Bearer s1.wrong"}, json={"text": "hi"})).status_code == 401
            assert (await c.post(f"{server}/api/ai/groq", headers={"Authorization": f"Bearer {siri}"}, json={})).status_code in (401, 403)   # it can't do more
        assert ("what is the time", "iPhone, through Siri") in jarvis.asked

        # removed: the phone is thrown out and can't come back
        await cloud.remove(phone.id)
        await asyncio.wait_for(phone.reader, 10)
        assert phone.ws.close_code == 4001
        again = await phone.open()
        await asyncio.wait_for(again.reader, 10)
        assert again.ws.close_code == 4001
    finally:
        running.cancel()


async def test_a_reminder_set_on_the_phone_rings_on_the_laptop(laptop, server):
    cloud, jarvis = laptop
    rang = []
    jarvis.context.ring = rang.append
    running = await _online(cloud)
    try:
        phone = Phone(server)
        await phone.pair((await cloud.invite())["code"])
        await phone.open()
        k, due = "remind/r1", time.time() + 1.5
        await phone.send({"t": "put", "id": 1, "items": [{"k": k, "v": phone.seal.close({"text": "Call Asha", "due": due, "done": False, "by": "iPhone"}, k),
                                                         "at": int(time.time() * 1000), "base": 0}]})
        for _ in range(100):
            if rang:
                break
            await asyncio.sleep(0.05)
        assert rang and rang[0]["text"] == "Call Asha" and rang[0]["by"] == "iPhone"
    finally:
        running.cancel()


async def test_the_laptop_comes_back_when_the_cloud_restarts(tmp_path, cfg):
    """An update of the cloud (publish.py) restarts it and drops every line: the laptop has to find its way back by itself."""
    port, store = _free_port(), tmp_path / "cloud"
    process = _start(port, store)
    try:
        seal.Secrets(tmp_path / "phone.key").save({"url": f"http://127.0.0.1:{port}", "pass": PASS, "key": os.urandom(32).hex()})
        cloud = Cloud(cfg, Stand_in(cfg, tmp_path), tmp_path)
        cloud.watch()
        task = await _online(cloud)
        _stop(process)
        for _ in range(100):
            if not cloud.online:
                break
            await asyncio.sleep(0.1)
        assert not cloud.online
        process = _start(port, store)
        for _ in range(600):
            if cloud.online:
                break
            await asyncio.sleep(0.1)
        assert cloud.online, "the laptop didn't come back within a minute"
        task.cancel()
    finally:
        _stop(process)
