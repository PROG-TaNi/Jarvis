"""A copy of every file before Jarvis changes it, kept for a week, so any change can be undone."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

log = logging.getLogger("jarvis.files")

KEEP_DAYS = 7


@dataclass
class Change:
    at: float
    file: str
    copy: str | None      # None: the file didn't exist before
    after: str            # fingerprint of the file right after the change


def fingerprint(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


class Backups:
    def __init__(self, folder: Path, clock: Callable[[], float] = time.time):
        self._folder, self._list, self._clock = folder, folder / "changes.json", clock

    def change(self, file: Path, write: Callable[[], None]) -> None:
        """Back up `file`, then let `write` change it. If that goes wrong, the original is put back."""
        copy = None
        if file.exists():
            copy = self._folder / f"{datetime.fromtimestamp(self._clock()):%Y-%m-%d %H%M%S %f} {file.name}"
            self._folder.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, copy)
        try:
            write()
        except BaseException:
            if copy:
                if fingerprint(copy) != fingerprint(file):
                    shutil.copy2(copy, file)
                copy.unlink()
            raise
        self._save([*self._changes(), Change(self._clock(), str(file), str(copy) if copy else None, fingerprint(file))])

    def last(self) -> Change | None:
        return next(iter(reversed(self._changes())), None)

    def undo(self, change: Change) -> None:
        """Put the old version back. The version it replaces is backed up too."""
        file, kept = Path(change.file), Path(change.copy)
        rest = [c for c in self._changes() if c != change]
        if file.exists():
            shutil.copy2(file, self._folder / f"{datetime.fromtimestamp(self._clock()):%Y-%m-%d %H%M%S %f} undone {file.name}")
        file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kept, file)
        self._save(rest)

    def tidy(self) -> None:
        """Forget copies older than a week."""
        oldest = self._clock() - KEEP_DAYS * 86400
        if not self._folder.exists():
            return
        self._save([c for c in self._changes() if c.at >= oldest])
        for copy in self._folder.iterdir():
            # The file's own date is copied along, so go by the date in the name.
            try:
                made = datetime.strptime(copy.name[:17], "%Y-%m-%d %H%M%S").timestamp()
            except ValueError:
                continue
            if made < oldest:
                copy.unlink(missing_ok=True)

    def _changes(self) -> list[Change]:
        try:
            return [Change(**c) for c in json.loads(self._list.read_text(encoding="utf-8"))]
        except FileNotFoundError:
            return []
        except (ValueError, TypeError, OSError) as e:
            log.warning("ignoring the unreadable list of changes: %s", e)
            return []

    def _save(self, changes: list[Change]) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        temp = self._list.with_suffix(".tmp")
        temp.write_text(json.dumps([asdict(c) for c in changes], indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self._list)
