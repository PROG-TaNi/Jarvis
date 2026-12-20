"""Speech to text: Groq first, then Cloudflare if you have its key, then this laptop."""
from __future__ import annotations

import logging
import time
from typing import Awaitable, Callable

import numpy as np

from brain.clients import online
from brain.limits import limit_rest
from stt.engines import LocalWhisper, Transcript

log = logging.getLogger("jarvis.stt")


class CannotHear(Exception):
    """Speech could not be turned into text. `why` picks what Jarvis says about it."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why   # "offline", "no_key", "bad_key", "limit" or "down"


class Transcriber:
    TIDY_S = LocalWhisper.KEEP_S + 5
    SPARE = 25   # with fewer requests than this left today, they're too precious for a head start

    def __init__(self, cfg, cloud, local=None, is_online: Callable[[], Awaitable[bool]] = online):
        """`cloud` is one engine, or several with a free allowance each, best first."""
        self.cloud = list(cloud) if isinstance(cloud, (list, tuple)) else [cloud]
        self._local = local
        self._languages = list(cfg.get("assistant.languages", ["en"]))
        self._is_online = is_online
        self._resting: dict[int, tuple[float, str]] = {}   # by engine: until when it wants to be left alone, and why

    @property
    def _has_cloud(self) -> bool:
        return any(e.ready for e in self.cloud)

    def resting(self, engine) -> tuple[float, str] | None:
        """(seconds left, why), or None if this engine can be used."""
        until, why = self._resting.get(id(engine), (0.0, ""))
        left = until - time.monotonic()
        return (left, why) if left > 0 else None

    async def quick(self, pcm: np.ndarray) -> Transcript:
        """Cloud only, no second chances: for a head start while you may still be talking."""
        engine = next((e for e in self.cloud if e.ready and not self.resting(e)), None)
        if engine is None or (left := getattr(engine, "left", None)) is not None and left < self.SPARE:
            raise CannotHear("down")
        return await self._listen(engine, pcm)

    async def transcribe(self, pcm: np.ndarray, on_slow: Callable[[str], None] = lambda why: None) -> Transcript:
        """Raises CannotHear if nothing works. `on_slow` is told why, before the slow local engine starts."""
        why, down = "no_key", set()
        for engine in self.cloud:
            if not engine.ready or _service(engine) in down:
                continue
            if rest := self.resting(engine):
                why = rest[1]
                continue
            try:
                return await self._listen(engine, pcm)
            except Exception as e:  # noqa: BLE001
                why, only_this_one = await self._note(engine, e)
                if why == "offline":
                    break
                if not only_this_one:
                    down.add(_service(engine))
        # Also without internet: the AI is gone then, but "turn on the Wi-Fi" and other simple commands still work.
        if self._local is None or not self._local.ready or not self._has_cloud:
            raise CannotHear(why)
        on_slow(why)
        try:
            return await self._listen(self._local, pcm)
        except Exception as e:  # noqa: BLE001
            log.exception("local speech-to-text failed")
            raise CannotHear(why) from e

    def tidy(self) -> None:
        """Free the memory of the local engine if it hasn't been needed for a while."""
        if self._local:
            self._local.unload_if_idle()

    async def _listen(self, engine, pcm: np.ndarray) -> Transcript:
        heard = await engine.transcribe(pcm)
        if not heard.text or heard.language in self._languages:
            return heard
        # Spoken Hindi is often taken for Urdu, and a short English word for some other language.
        latin = sum(c.isascii() and c.isalpha() for c in heard.text) * 2 > sum(c.isalpha() for c in heard.text)
        guess = "en" if latin or "hi" not in self._languages else "hi"
        log.info("speech was taken for %s; trying again as %s", heard.language or "unknown", guess)
        return await engine.transcribe(pcm, guess)

    async def _note(self, engine, e: Exception) -> tuple[str, bool]:
        """Work out what went wrong and how long to leave it alone. -> (why, is it only about this one model?)"""
        from openai import APIConnectionError, APIStatusError

        status = e.status_code if isinstance(e, APIStatusError) else None
        rest, why, name = 10.0, "down", getattr(engine, "model", "")
        if status == 429:
            rest, why = limit_rest(_service(engine), e, time.time())[0], "limit"
        elif status == 401:
            rest, why = 3600.0, "bad_key"
        elif status in (403, 404, 410):
            rest = 3600.0
            log.error("%s has no speech-to-text model called %s any more (HTTP %s): run scripts/list_models.py and "
                      "update stt.%s in config.yaml", _service(engine).capitalize(), name, status, _service(engine))
        elif isinstance(e, (APIConnectionError, TimeoutError)) and not await self._is_online():
            rest, why = 0.0, "offline"
        log.info("%s speech-to-text (%s) failed (%s): %s", _service(engine), name, why, type(e).__name__)
        only_this_one = status in (403, 404, 410, 429)
        for one in [engine] if only_this_one else [x for x in self.cloud if why == "offline" or _service(x) == _service(engine)]:
            self._resting[id(one)] = time.monotonic() + rest, why
        return why, only_this_one


def _service(engine) -> str:
    return getattr(engine, "name", "")
