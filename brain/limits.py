"""Free-tier bookkeeping: what was used today, and which models are resting until a limit resets."""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date
from pathlib import Path
from typing import Callable

log = logging.getLogger("jarvis.brain")

_RETRY_DELAY = re.compile(r"""retryDelay['"]?\s*:\s*['"]([\d.]+)s""")                          # Gemini
_TRY_AGAIN = re.compile(r"(?:try again|retry) in (?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)(ms|s))?")   # Groq, Gemini
_DAILY = re.compile(r"per[-_ ]?day|daily", re.I)


def retry_after(e: Exception) -> float | None:
    """Seconds the provider asked us to wait, from its header or its message."""
    headers = getattr(getattr(e, "response", None), "headers", None) or {}
    try:
        return max(float(headers.get("retry-after")), 0.0)
    except (TypeError, ValueError):
        pass
    text = str(e)
    if m := _RETRY_DELAY.search(text):
        return float(m[1])
    if (m := _TRY_AGAIN.search(text)) and any(m.groups()):
        hours, minutes, rest, unit = m.groups()
        return int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(rest or 0) / (1000 if unit == "ms" else 1)
    return None


def limit_rest(provider: str, e: Exception, now: float) -> tuple[float, bool]:
    """After a "too many requests" reply: (seconds to wait, does it cover every model of this provider?)."""
    asked = retry_after(e)
    daily = bool(_DAILY.search(str(e)))
    if provider == "openrouter":   # one shared allowance; the daily one resets at 00:00 UTC
        return (_until_utc_hour(0, now) if daily else asked or 60.0), True
    if provider == "cloudflare":   # one allowance for everything, new at 00:00 UTC. Otherwise it's just busy for a moment
        return (_until_utc_hour(0, now), True) if daily else (asked or 20.0, False)
    if provider == "gemini" and daily:   # resets at midnight Pacific: 08:00 UTC, an hour earlier in summer
        return _until_utc_hour(8, now), False
    return asked or 60.0, False


def _until_utc_hour(hour: int, now: float) -> float:
    return (hour * 3600 - now) % 86400 or 86400.0


class Usage:
    """Survives restarts, so Jarvis doesn't forget that a model is used up for today."""

    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self._path, self._clock = path, clock
        self._day, self._used = "", {}
        self._rest: dict[str, tuple[float, str]] = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self._day, self._used = str(data["day"]), {k: int(v) for k, v in data["used"].items()}
            self._rest = {k: (float(until), "limit") for k, until in data["limited_until"].items()}
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
            log.warning("ignoring unreadable %s: %s", path.name, e)

    def add(self, key: str) -> None:
        self._new_day()
        self._used[key] = self._used.get(key, 0) + 1
        self._save()

    def used(self, key: str) -> int:
        self._new_day()
        return self._used.get(key, 0)

    def rest(self, key: str, seconds: float, why: str) -> None:
        self._rest[key] = (self._clock() + seconds, why)
        if why == "limit":
            self._save()

    def resting(self, key: str) -> tuple[float, str] | None:
        """(seconds left, why), or None if this model or provider is free to use."""
        until, why = self._rest.get(key, (0.0, ""))
        left = until - self._clock()
        return (left, why) if left > 0 else None

    def _new_day(self) -> None:
        today = date.fromtimestamp(self._clock()).isoformat()
        if today != self._day:
            self._day, self._used = today, {}

    def _save(self) -> None:
        now = self._clock()
        data = {"day": self._day, "used": self._used,
                "limited_until": {k: round(until) for k, (until, why) in self._rest.items()
                                  if why == "limit" and until > now}}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(temp, self._path)
        except OSError as e:
            log.warning("could not save %s: %s", self._path.name, e)
