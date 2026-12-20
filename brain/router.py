"""The brain: free cloud models, tried in the order in config.yaml until one answers.

There is no AI model on this laptop. If a model is over its free limit, slow or
broken, the next one takes over within the same reply, and the failed one is left
alone until it is likely to work again.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import AsyncIterator, Awaitable, Callable

from brain.clients import online, with_retry
from brain.limits import Usage, limit_rest
from tools.base import Call

log = logging.getLogger("jarvis.brain")

_STALL_S = 8.0   # silence in the middle of an answer
_PICTURE_S = 12.0   # a picture has to be uploaded and looked at before the first word
_PICTURE_TOKENS = 300   # Groq counts this against the 8,000 tokens a minute too; a picture itself is 2,048
_SEARCH_S = 20.0   # searching the web and reading a page or two; usually 2 to 4
_SEARCH_TOKENS = 1500   # includes what it thinks and the searches it types


@dataclass(frozen=True)
class Model:
    provider: str
    id: str
    params: dict = field(default_factory=dict, hash=False, compare=False)
    per_day: int | None = None
    params_hi: dict = field(default_factory=dict, hash=False, compare=False)   # changes for Hindi
    sees: bool = False        # accepts pictures
    last_resort: bool = False # for talking, anything else goes first

    @property
    def key(self) -> str:
        return f"{self.provider}/{self.id}"


@dataclass
class Found:
    """An answer from the web, and the pages it came from."""
    answer: str
    pages: list[str]


class BrainDown(Exception):
    """No model could answer. `why` picks what Jarvis says about it."""

    def __init__(self, why: str, wait_s: float | None = None):
        super().__init__(why)
        self.why = why         # "offline", "no_key", "no_eyes", "no_search", "bad_key", "limit", "down", or "cut" (died mid-answer)
        self.wait_s = wait_s


class _Empty(Exception):
    """The model finished without saying anything."""


class Brain:
    def __init__(self, cfg, clients, usage: Usage, is_online: Callable[[], Awaitable[bool]] = online):
        self._clients, self._usage, self._is_online = clients, usage, is_online
        self._first_word_s = float(cfg.get("brain.first_word_timeout_s", 5))
        self._max_tokens = int(cfg.get("brain.max_output_tokens", 400))
        self.models = [Model(name, m["id"], m.get("params") or {}, m.get("requests_per_day"), m.get("params_hi") or {}, bool(m.get("sees")),
                             bool(m.get("last_resort")))
                       for name in cfg.get("brain.order") for m in cfg.get(f"brain.providers.{name}.models")]
        self._search_with = cfg.get("brain.look_up_with", {}) or {}
        self._talk_first = list(cfg.get("brain.talk_first", []) or [])
        self._keep = int(cfg.get("brain.keep_for_look_ups", 0) or 0)
        self._discreet = frozenset(cfg.get("brain.for_private", []) or [])
        self.private: Callable[[], bool] = lambda: False   # is there something as private as your mail in the conversation?
        self.answered_by: Model | None = None

    @property
    def first_provider(self) -> str | None:
        """Where the next request will go, so its connection can be opened ahead of time."""
        models = self._candidates()
        return models[0].provider if models else None

    @property
    def can_see(self) -> bool:
        """Is there a key for any model that accepts pictures?"""
        return any(m.sees and self._clients.has_key(m.provider) for m in self.models)

    async def look(self, picture: bytes, question: str, system: str, language: str = "en") -> str:
        """Answer a question about one picture (a JPEG), which is sent to the first service that accepts pictures."""
        url = f"data:image/jpeg;base64,{base64.b64encode(picture).decode()}"
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": [{"type": "text", "text": question}, {"type": "image_url", "image_url": {"url": url}}]}]
        return "".join([piece async for piece in self.reply(messages, language, max_tokens=_PICTURE_TOKENS, with_picture=True) if isinstance(piece, str)]).strip()

    async def look_up(self, question: str, system: str, language: str = "en") -> Found:
        """Answer a question with what is on the web now. The AI service does the searching and reading itself."""
        self.answered_by = None
        by_key = {m.key: m for m in self.models if self._clients.has_key(m.provider)}
        usable = [by_key[key] for key in self._search_with.get(language) or self._search_with.get("en") or [] if key in by_key]
        if not usable:
            raise BrainDown("no_search")
        problems: list[str] = []
        for m in usable:
            if self._resting(m):
                continue
            try:
                async with asyncio.timeout(_SEARCH_S):
                    reply = await with_retry(lambda m=m: self._clients.get(m.provider).chat.completions.create(
                        model=m.id, messages=[{"role": "system", "content": system}, {"role": "user", "content": question}], stream=False,
                        tools=[{"type": "browser_search"}], tool_choice="required", max_completion_tokens=_SEARCH_TOKENS, extra_body=m.params or None))
                self._usage.add(m.key)
                found = _found(reply.model_dump()["choices"][0]["message"])
                if not found.answer:
                    raise _Empty
                self.answered_by = m
                return found
            except Exception as e:  # noqa: BLE001
                why, _ = await self._note(m, e)
                if why == "offline":
                    raise BrainDown(why) from e
                problems.append(why)
        raise self._explain(problems, usable=usable)

    async def reply(self, messages: list[dict], language: str = "en", tools: list[dict] | None = None, *, only_talk: bool = False,
                    max_tokens: int | None = None, may_be_empty: bool = False, with_picture: bool = False,
                    private: bool = False) -> AsyncIterator[str | Call]:
        """Yield the answer piece by piece, then the tools the AI wants to use. Raises BrainDown if no model can answer.

        `only_talk`: the tools are there for reference, but no more calls. `may_be_empty`: nothing left to say is fine.
        `with_picture`: there is a picture in the messages, so only models that accept those are asked.
        `private`: there is something personal in them, such as your resume, so only services that don't learn from it are asked.
        """
        self.answered_by = None
        problems: list[str] = []
        skip: set[str] = set()
        options = {"tools": tools, **({"tool_choice": "none"} if only_talk else {})} if tools else {}
        options["max_completion_tokens"] = max_tokens or self._max_tokens
        models = [(m, calmer) for m in self._candidates(with_picture, private) for calmer in (False, True)]
        patience_s = _PICTURE_S if with_picture else self._first_word_s
        garbled: Model | None = None
        for m, calmer in models:
            if m.provider in skip or calmer and garbled is not m:   # the second try is only for a garbled tool call
                continue
            started = working = False
            try:
                async with aclosing(self.stream(m, messages, language, calmer=calmer, **options)) as pieces:
                    while True:
                        async with asyncio.timeout(_STALL_S if working else patience_s):
                            piece = await anext(pieces, None)
                        if piece is None:
                            break
                        working = True
                        if piece != "":
                            started, self.answered_by = True, m
                            yield piece
                if started or may_be_empty:
                    self.answered_by = m
                    return
                raise _Empty
            except Exception as e:  # noqa: BLE001
                if "tool_use_failed" in f"{getattr(e, 'code', '')} {e}" and not started:
                    log.warning("%s wrote a garbled tool call", m.key)
                    garbled = m
                    problems.append("down")
                    continue
                why, whole_provider = await self._note(m, e)
                if started:   # part of the answer has been spoken, so starting over would repeat it
                    raise BrainDown("cut") from e
                if why == "offline":
                    raise BrainDown(why) from e
                problems.append(why)
                if whole_provider:
                    skip.add(m.provider)
        raise self._explain(problems, with_picture)

    async def stream(self, m: Model, messages: list[dict], language: str = "en", *, calmer: bool = False,
                     **options) -> AsyncIterator[str | Call]:
        """The answer of one particular model. "" means it is still working. Errors are passed on."""
        params = m.params | (m.params_hi if language == "hi" else {}) | ({"temperature": 0.2} if calmer else {})
        options.setdefault("max_completion_tokens", self._max_tokens)
        stream = await with_retry(lambda: self._clients.get(m.provider).chat.completions.create(
            model=m.id, messages=_made_for(m.provider, messages), stream=True, extra_body=params or None, **options))
        self._usage.add(m.key)
        finished, visible, calls = False, ThinkFilter(), _Calls()
        try:
            async for chunk in stream:
                delta = chunk.choices[0].delta if chunk.choices else None
                if delta and delta.tool_calls:
                    calls.feed(delta.tool_calls)
                    yield ""
                if delta and delta.content and (text := visible.feed(delta.content)):
                    yield text
            finished = True
            if rest := visible.flush():
                yield rest
            for call in calls.complete():
                yield call
        finally:
            if not finished:
                self._clients.went_cold(m.provider)
            await stream.close()

    # --- which models to try --------------------------------------------------

    def _resting(self, m: Model) -> tuple[float, str] | None:
        return self._usage.resting(m.provider) or self._usage.resting(m.key)

    def _usable(self, with_picture: bool = False, private: bool = False) -> list[Model]:
        return [m for m in self.models if self._clients.has_key(m.provider) and (m.sees or not with_picture)
                and (m.provider in self._discreet or not (private or self.private()))]

    def _candidates(self, with_picture: bool = False, private: bool = False) -> list[Model]:
        usable = self._usable(with_picture, private)
        ready = [m for m in usable if not self._resting(m)]
        if not with_picture:
            first = self._talk_first   # what isn't in it keeps the order of config.yaml
            ready.sort(key=lambda m: (2 if m.last_resort else self._precious(m), first.index(m.key) if m.key in first else len(first)))
        # If everything is resting, models that merely had a hiccup deserve another try.
        return ready or [m for m in usable if self._resting(m)[1] == "down"]

    def _precious(self, m: Model) -> bool:
        """Only these can look things up on the internet, so their last requests of the day are kept for that."""
        return bool(m.per_day and m.per_day - self._usage.used(m.key) <= self._keep and any(m.key in keys for keys in self._search_with.values()))

    def _explain(self, problems: list[str], with_picture: bool = False, usable: list[Model] | None = None) -> BrainDown:
        keys = [m for m in self.models if self._clients.has_key(m.provider)]
        usable = usable or self._usable(with_picture)
        if not usable:
            return BrainDown("no_key" if not keys else "not_private" if self.private() else "no_eyes")
        reasons = problems or [r[1] for m in usable if (r := self._resting(m))]
        if "limit" in reasons:
            waits = [r[0] for m in usable if (r := self._resting(m)) and r[1] == "limit"]
            return BrainDown("limit", min(waits, default=None))
        return BrainDown("bad_key" if reasons and set(reasons) == {"bad_key"} else "down")

    async def _note(self, m: Model, e: Exception) -> tuple[str, bool]:
        """Leave a failed model alone for a suitable time. Returns (why, is the whole provider affected?)."""
        from openai import APIConnectionError, APIStatusError, APITimeoutError

        status = e.status_code if isinstance(e, APIStatusError) else None
        why, whole, seconds = "down", False, 30.0
        if status == 429:
            why = "limit"
            seconds, whole = limit_rest(m.provider, e, time.time())
        elif status in (401, 402):
            why, whole, seconds = "bad_key", True, 86400.0
            log.error("%s rejected its API key (HTTP %s): check it in .env", m.provider, status)
        elif status in (403, 404, 410):   # 410: retired
            seconds = 3600.0
            log.error("%s is not available (HTTP %s). It may have been renamed or removed: "
                      "run scripts/list_models.py and update config.yaml", m.key, status)
        elif status is not None and status < 500:
            seconds = 60.0
        elif isinstance(e, APIConnectionError) and not isinstance(e, APITimeoutError):
            whole, seconds = True, 10.0
            if not await self._is_online():
                log.warning("no internet connection")
                return "offline", True
        self._usage.rest(m.provider if whole else m.key, seconds, why)
        detail = f"HTTP {status}" if status else type(e).__name__.lstrip("_")
        log.warning("%s failed (%s); leaving it alone for %.0f s", m.key, detail, seconds)
        return why, whole


_MARKER = re.compile(r"【(\d+)(?:†L(\d+))?[^】]*】")   # 【1†L5-L9】: lines 5 to 9 of the second page that was opened


def _found(message: dict) -> Found:
    """The answer without its markers, and the addresses they stand for.

    The addresses come from the list of pages that were really opened: asked for its source, the AI names one it didn't read.
    """
    text, opened = message.get("content") or "", message.get("executed_tools") or []
    pages: list[str] = []
    for marker in _MARKER.finditer(text):
        step = next((t for t in opened if t.get("index") == int(marker[1])), None)
        if step and (page := _page(step, int(marker[2] or 0))) and page not in pages:
            pages.append(page)
    if not pages:   # it left the markers out: then it's the last page it opened
        pages = [page for t in reversed(opened) if "open" in str(t.get("name")) and (page := _page(t, 0))][:1]
    text = re.sub(r"\*\*|^\s*(?:[-*•]|#{1,6})\s+", "", _MARKER.sub("", text), flags=re.M)
    return Found(re.sub(r"\s+([.,;:!?।])", r"\1", " ".join(text.split())), pages)


def _page(step: dict, line: int) -> str:
    """The address behind one step: the page that was opened, or the search result on that line."""
    results = (step.get("search_results") or {}).get("results") or []
    n = 0
    if len(results) > 1:   # a list of search results, where each starts with 【number†title
        for at, number in re.findall(r"(?m)^L(\d+):.*?【(\d+)†", step.get("output") or ""):
            n = int(number) if int(at) <= line else n
    address = str(results[n].get("url") or "") if n < len(results) else ""
    return address if address.startswith(("https://", "http://")) else ""


# Gemini signs its tool calls and wants the signature back. This stands in for calls that another model made.
_UNSIGNED = {"google": {"thought_signature": "skip_thought_signature_validator"}}


def _made_for(provider: str, messages: list[dict]) -> list[dict]:
    """The same messages, with the extra data that only Gemini knows added for Gemini and removed for the others.

    Cloudflare's gpt-oss refuses a message without "content", even if it only holds tool calls.
    """
    needs = {"content": ""} if provider == "cloudflare" else {}
    def fit(n: int, call: dict) -> dict:
        extra = call.get("extra_content") or (_UNSIGNED if n == 0 else None) if provider == "gemini" else None
        return {k: v for k, v in call.items() if k != "extra_content"} | ({"extra_content": extra} if extra else {})
    return [needs | m | {"tool_calls": [fit(n, c) for n, c in enumerate(m["tool_calls"])]} if m.get("tool_calls") else m for m in messages]


class _Calls:
    """Puts tool calls together from the pieces they arrive in."""

    def __init__(self):
        self._parts: list[dict] = []

    def feed(self, pieces) -> None:
        for p in pieces:
            # Normally each call has its own index, but some services send index 0 for every one.
            same = next((c for c in self._parts if c["index"] == p.index and (not p.id or p.id == c["id"])), None)
            if same is None:
                same = {"index": p.index, "id": p.id or "", "name": "", "arguments": "", "extra": None}
                self._parts.append(same)
            if p.function:
                same["name"] += p.function.name or ""
                same["arguments"] += p.function.arguments or ""
            same["extra"] = (p.model_extra or {}).get("extra_content") or same["extra"]

    def complete(self) -> list[Call]:
        out = []
        for c in self._parts:
            try:
                args = json.loads(c["arguments"] or "{}")
            except ValueError:
                args = None
            out.append(Call(c["name"], args if isinstance(args, dict) else None, c["id"], c["extra"]))
        return out


class ThinkFilter:
    """Removes <think>...</think>, which some free models write before their answer."""

    def __init__(self):
        self._held, self._thinking = "", False

    def feed(self, text: str) -> str:
        self._held += text
        out = ""
        while True:
            tag = "</think>" if self._thinking else "<think>"
            before, found, after = self._held.partition(tag)
            if found:
                out += "" if self._thinking else before
                self._held, self._thinking = after, not self._thinking
                continue
            # Hold back an ending that could be the first half of a tag.
            n = next((n for n in range(len(tag) - 1, 0, -1) if self._held.endswith(tag[:n])), 0)
            cut = len(self._held) - n
            out += "" if self._thinking else self._held[:cut]
            self._held = self._held[cut:]
            return out

    def flush(self) -> str:
        rest, self._held = ("" if self._thinking else self._held), ""
        return rest
