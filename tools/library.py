"""The documents Jarvis has written or changed for you, newest first. The app lists them.

Only names, places and dates are kept here (data/documents.json), never what is in the files.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger("jarvis.library")

_KEEP = 200


class Library:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self._path, self._clock = path, clock
        self._lock = threading.Lock()
        self.listeners: list[Callable[[dict], None]] = []

    def add(self, file: Path, how: str, **info) -> dict:
        """how: "written" (a whole document), "created", "edited" or "restored"."""
        file = Path(file)
        entry = {"path": str(file), "name": file.name, "kind": file.suffix.lower().lstrip("."), "how": how,
                 "at": round(self._clock(), 3), **{k: v for k, v in info.items() if v not in (None, "")}}
        with self._lock:
            entries = [e for e in self._read() if os.path.normcase(e.get("path", "")) != os.path.normcase(str(file))]
            self._write([entry, *entries][:_KEEP])
        for listener in self.listeners:
            try:
                listener(entry)
            except Exception:  # noqa: BLE001
                log.exception("a library listener failed")
        return entry

    def all(self) -> list[dict]:
        """Newest first. Each says whether the file is still there."""
        with self._lock:
            entries = self._read()
        return [e | {"exists": Path(e["path"]).exists()} for e in entries]

    def forget(self, file: str) -> None:
        with self._lock:
            self._write([e for e in self._read() if os.path.normcase(e.get("path", "")) != os.path.normcase(file)])

    def _read(self) -> list[dict]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return [e for e in data if isinstance(e, dict) and e.get("path")] if isinstance(data, list) else []
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as e:
            log.warning("ignoring unreadable %s: %s", self._path.name, e)
            return []

    def _write(self, entries: list[dict]) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temp, self._path)
        except OSError as e:
            log.warning("could not save %s: %s", self._path.name, e)
