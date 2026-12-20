"""The line between Jarvis and its app: JSON messages, one per line, over a local connection.

Only programs on this laptop can connect (127.0.0.1), and only with the secret in data/link.json, which is
made afresh each time Jarvis starts. Web pages can't use it: they can't read that file, and anything that
looks like a web request is cut off at once.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import secrets
from pathlib import Path

from core.paths import DATA

log = logging.getLogger("jarvis.link")

_HELLO_S = 3.0
_MAX_LINE = 256_000
_BACKLOG = 2_000   # messages waiting for a slow app before it is cut off
_FRAMES = 2        # a slow app skips pictures from the camera instead of falling behind


class Link:
    def __init__(self, hub, path: Path = DATA / "link.json"):
        self._hub, self._path = hub, path
        self._token = secrets.token_urlsafe(32)
        self._clients: set[asyncio.Queue] = set()
        self._pets: set[asyncio.Queue] = set()   # those of them that are the desktop pet
        self._server: asyncio.base_events.Server | None = None
        self.port = 0
        hub.send = self.broadcast

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0, limit=_MAX_LINE)
        self.port = self._server.sockets[0].getsockname()[1]
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(".tmp")
        temp.write_text(json.dumps({"port": self.port, "token": self._token, "pid": os.getpid()}), encoding="utf-8")
        os.replace(temp, self._path)
        log.info("the app can connect on port %d", self.port)
        return self.port

    async def close(self) -> None:
        try:
            if json.loads(self._path.read_text(encoding="utf-8")).get("pid") == os.getpid():
                self._path.unlink()
        except (OSError, ValueError):
            pass
        for q in list(self._clients):
            q.put_nowait(None)
        if self._server:
            self._server.close()

    @property
    def clients(self) -> int:
        """How many windows of the app are open. The desktop pet is connected too, but it isn't one."""
        return len(self._clients - self._pets)

    def broadcast(self, message: dict) -> None:
        if not self._clients:
            return
        line = (json.dumps(message, ensure_ascii=False, default=str) + "\n").encode("utf-8")
        for q in list(self._clients):
            if message.get("type") == "frame" and q.qsize() > _FRAMES:
                continue
            if q.qsize() > _BACKLOG:
                q.put_nowait(None)   # it isn't reading: let it go, it will reconnect
                self._clients.discard(q)
            else:
                q.put_nowait(line)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        q: asyncio.Queue | None = None
        sending = None
        try:
            first = await asyncio.wait_for(reader.readline(), _HELLO_S)
            if first[:5].upper() in (b"GET /", b"POST ", b"PUT /", b"HEAD ", b"OPTIO", b"DELET", b"PATCH"):
                return   # a web page trying its luck
            hello = json.loads(first or b"{}")
            if not isinstance(hello, dict) or not hmac.compare_digest(str(hello.get("hello", "")), self._token):
                log.warning("refused a connection without the right secret")
                return
            q = asyncio.Queue()
            q.put_nowait((json.dumps(self._hub.snapshot(), ensure_ascii=False, default=str) + "\n").encode("utf-8"))
            self._clients.add(q)
            if hello.get("app") == "jarvis-pet":
                self._pets.add(q)
            self._hub.connected.set()
            sending = asyncio.create_task(self._send(q, writer))
            log.info("the app connected")
            while line := await reader.readline():
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    try:
                        reply = await self._hub.command(message)
                    except Exception:  # noqa: BLE001
                        log.exception("the app's command failed")
                        reply = {"type": "error", "text": "That didn't work."}
                    if reply:
                        q.put_nowait((json.dumps(reply, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
        except (asyncio.TimeoutError, ValueError, ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            if q is not None:
                self._clients.discard(q)
                self._pets.discard(q)
                q.put_nowait(None)
                if not self._clients:
                    self._hub.connected.clear()
                log.info("the app disconnected")
            if sending:
                await asyncio.wait([sending], timeout=1)
            writer.close()

    @staticmethod
    async def _send(q: asyncio.Queue, writer: asyncio.StreamWriter) -> None:
        try:
            while (line := await q.get()) is not None:
                writer.write(line)
                await writer.drain()
        except (ConnectionError, OSError):
            pass
