"""The link between Jarvis and its app: only the app, holding the secret, on this laptop, can use it."""
import asyncio
import json
import os

import pytest

from core.link import Link


class FakeHub:
    def __init__(self):
        self.connected = asyncio.Event()
        self.send = None
        self.commands = []

    def snapshot(self):
        return {"type": "snapshot", "chat": []}

    async def command(self, message):
        self.commands.append(message)
        if message.get("cmd") == "boom":
            raise RuntimeError("broken")
        return {"type": "reply", "to": "ping"} if message.get("cmd") == "ping" else None


@pytest.fixture
async def running(tmp_path):
    hub = FakeHub()
    link = Link(hub, tmp_path / "link.json")
    await link.start()
    yield link, hub, json.loads((tmp_path / "link.json").read_text(encoding="utf-8"))
    await link.close()


async def read(reader):
    return json.loads(await asyncio.wait_for(reader.readline(), 3))


async def test_it_listens_only_on_this_laptop_and_says_where(running):
    link, hub, info = running
    assert link._server.sockets[0].getsockname()[0] == "127.0.0.1"
    assert info["port"] == link.port and info["pid"] == os.getpid() and len(info["token"]) >= 40
    assert hub.send == link.broadcast


async def test_the_app_gets_a_snapshot_then_live_news_and_can_send_commands(running):
    link, hub, info = running
    reader, writer = await asyncio.open_connection("127.0.0.1", link.port)
    writer.write((json.dumps({"hello": info["token"], "app": "jarvis-app"}) + "\n").encode())
    assert (await read(reader))["type"] == "snapshot"
    assert hub.connected.is_set() and link.clients == 1
    hub.send({"type": "chat", "item": {"text": "नमस्ते"}})
    assert (await read(reader))["item"]["text"] == "नमस्ते"
    writer.write(b'{"cmd": "ping"}\n')
    assert await read(reader) == {"type": "reply", "to": "ping"}
    writer.write(b'{"cmd": "boom"}\n')
    assert (await read(reader))["type"] == "error"
    writer.write(b'not json\n["a list"]\n{"cmd": "ping"}\n')
    assert await read(reader) == {"type": "reply", "to": "ping"}
    assert [c["cmd"] for c in hub.commands] == ["ping", "boom", "ping"]
    writer.close()
    for _ in range(50):
        if not link.clients:
            break
        await asyncio.sleep(0.02)
    assert link.clients == 0 and not hub.connected.is_set()


async def test_a_wrong_secret_gets_nothing(running):
    link, hub, info = running
    reader, writer = await asyncio.open_connection("127.0.0.1", link.port)
    writer.write(b'{"hello": "a guess"}\n{"cmd": "say", "text": "delete everything"}\n')
    assert await asyncio.wait_for(reader.read(), 3) == b""
    assert hub.commands == [] and link.clients == 0
    writer.close()


async def test_a_web_page_gets_nothing(running):
    link, hub, info = running
    reader, writer = await asyncio.open_connection("127.0.0.1", link.port)
    writer.write(b"POST / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n" + json.dumps({"hello": info["token"]}).encode() + b"\n")
    assert await asyncio.wait_for(reader.read(), 3) == b""
    assert hub.commands == [] and link.clients == 0
    writer.close()


async def test_closing_removes_the_link_file(tmp_path):
    link = Link(FakeHub(), tmp_path / "link.json")
    await link.start()
    await link.close()
    assert not (tmp_path / "link.json").exists()
