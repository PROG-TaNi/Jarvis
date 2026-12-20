"""One warm connection per AI provider, shared by speech-to-text and the brain.

Opening a secure connection takes as long as getting the first word of an
answer. So connections stay open for a while, and a cold one is reopened while
you are still talking instead of after you finish.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time

log = logging.getLogger("jarvis.cloud")

_KEEP_OPEN_S = 120
_FRESH_S = 50   # used within this long = assume the connection is still open


class Clients:
    def __init__(self, cfg, transport=None):
        self._cfg = cfg
        self._transport = transport   # tests pass a fake one here
        self._clients: dict[str, object] = {}
        self._used: dict[str, float] = {}

    def has_key(self, provider: str) -> bool:
        return self._cfg.has_key(provider)

    def get(self, provider: str):
        """The provider's client. Keys go only to the provider's own address."""
        if provider not in self._clients:
            import httpx2
            from openai import AsyncOpenAI, DefaultAsyncHttpxClient

            p = self._cfg.get(f"brain.providers.{provider}")
            options = {"limits": httpx2.Limits(max_connections=10, max_keepalive_connections=5,
                                               keepalive_expiry=_KEEP_OPEN_S)}
            if self._transport:
                options["transport"] = self._transport
            self._clients[provider] = AsyncOpenAI(
                api_key=self._cfg.secret(p["api_key_env"]), base_url=self._address(p),
                max_retries=0,   # the router moves to another model instead of waiting
                http_client=DefaultAsyncHttpxClient(**options))
        self._used[provider] = time.monotonic()
        return self._clients[provider]

    def _address(self, p: dict) -> str:
        account = self._cfg.secret(p.get("account_env") or "") or ""
        found = re.search(r"[0-9a-f]{32}", account, re.I)   # also in a whole address that was copied by mistake
        return p["base_url"].replace("{account}", found[0] if found else re.sub(r"[^\w-]", "", account))

    def went_cold(self, provider: str) -> None:
        """An answer was cut short, which closes its connection."""
        self._used.pop(provider, None)

    async def warm(self, provider: str) -> None:
        """Reopen the connection if it has probably closed. Uses none of the free quota."""
        if not self.has_key(provider) or time.monotonic() - self._used.get(provider, -1e9) < _FRESH_S:
            return
        from openai import APIStatusError

        try:
            async with asyncio.timeout(5):
                await self.get(provider).models.list()
        except APIStatusError:
            pass   # Cloudflare has no such list, but the connection is open now, and that's all this is for
        except Exception as e:  # noqa: BLE001  (only a head start; the real request reports problems)
            self.went_cold(provider)
            log.debug("could not warm up %s: %s", provider, type(e).__name__)

    async def close(self) -> None:
        for client in self._clients.values():
            await client.close()
        self._clients.clear()


async def with_retry(request):
    """Run request(); if a kept-open connection turns out to be dead, try once more on a new one."""
    from openai import APIConnectionError, APITimeoutError

    try:
        return await request()
    except APITimeoutError:
        raise
    except APIConnectionError:
        return await request()


async def online(timeout: float = 1.5) -> bool:
    """Is there any internet at all? (Tells "you're offline" apart from "the service is down".)"""

    async def reach(host: str) -> None:
        _, writer = await asyncio.open_connection(host, 443)
        writer.close()

    tries = [asyncio.create_task(reach(h)) for h in ("1.1.1.1", "8.8.8.8")]
    try:
        async with asyncio.timeout(timeout):
            for t in asyncio.as_completed(tries):
                try:
                    await t
                    return True
                except OSError:
                    continue
        return False
    except TimeoutError:
        return False
    finally:
        for t in tries:
            t.cancel()
        await asyncio.gather(*tries, return_exceptions=True)
