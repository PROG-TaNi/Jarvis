"""Finding files with the search index that Windows already keeps. A search takes 0.2 to 1 s."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from stt.phrases import normalise
from stt.recordings import FILM, SOUND
from tools import win
from tools.base import Problem
from tools.names import closeness

log = logging.getLogger("jarvis.files")

KINDS = {
    "pdf": (".pdf",), "word": (".docx", ".doc", ".odt", ".rtf"), "spreadsheet": (".xlsx", ".xls", ".csv", ".ods"),
    "presentation": (".pptx", ".ppt", ".odp"), "text": (".txt", ".md"),
    "picture": (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp"),
    "video": (".mp4", ".mkv", ".mov", ".avi", ".webm"), "music": (".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus", ".wma")}
KINDS["audio"] = tuple(sorted(SOUND))
KINDS["recording"] = tuple(sorted(SOUND | FILM))   # anything with sound in it
KINDS["document"] = KINDS["pdf"] + KINDS["word"] + KINDS["spreadsheet"] + KINDS["presentation"] + KINDS["text"]

# Program innards that nobody means when they ask for a file.
_CLUTTER = re.compile(r"\\(node_modules|site-packages|__pycache__|venv|\$recycle\.bin|\.[^\\]+)\\|\\~\$", re.I)
_PATIENCE_S = 6


@dataclass(frozen=True)
class Found:
    path: Path
    changed: datetime
    size: int
    is_folder: bool


def search(name: str = "", kind: str = "", days: float | None = None, folder: Path | None = None, limit: int = 10) -> list[Found]:
    """The best matches first; without a name, the newest first."""
    words = [w for w in normalise(name).split() if len(w) > 1]
    where = [f"SCOPE='file:{(folder or win.folder('home')).as_posix().replace(chr(39), chr(39) * 2)}'"]
    if kind == "folder":
        where.append("System.ItemType='Directory'")
    elif kind in KINDS:
        where.append("(" + " OR ".join(f"System.FileExtension='{e}'" for e in KINDS[kind]) + ")")
    else:
        where += ["System.ItemType<>'Directory'"] if kind == "file" else []
    if days:
        where.append(f"System.DateModified>'{datetime.now(timezone.utc) - timedelta(days=days):%Y-%m-%d %H:%M:%S}'")
    # Only letters and digits are left in `words`, so they can't change the query.
    # Very short words must start a word in the name: looking for them anywhere takes many seconds.
    named = [f"System.FileName LIKE '%{w}%'" if len(w) > 2 else f"CONTAINS(System.FileName, '\"{w}*\"')" for w in words]
    found = _query(where + named, 200 if words else limit * 4)
    longer = [w for w in words if len(w) > 2]
    if not found and len(words) > 1 and longer:   # nothing has every word in it: settle for some of them
        some = " OR ".join(f'"{w}*"' for w in longer)
        found = _query([*where, f"CONTAINS(System.FileName, '{some}')"], 200)
    if words:
        found.sort(key=lambda f: (round(closeness(name, f.path.name if f.is_folder else f.path.stem), 1), f.changed), reverse=True)
    return found[:limit]


def _query(where: list[str], at_most: int) -> list[Found]:
    import comtypes.client

    # Not System.ItemPathDisplay: that shows your display name instead of the real name of your user folder.
    sql = (f"SELECT TOP {at_most} System.ItemUrl, System.DateModified, System.Size, System.ItemType FROM SystemIndex "
           f"WHERE {' AND '.join(where)} ORDER BY System.DateModified DESC")
    try:
        connection = comtypes.client.CreateObject("ADODB.Connection", dynamic=True)
        connection.CommandTimeout = _PATIENCE_S
        connection.Open("Provider=Search.CollatorDSO;Extended Properties='Application=Windows';")
        rows = comtypes.client.CreateObject("ADODB.Recordset", dynamic=True)
        rows.Open(sql, connection)
        table = [] if rows.EOF else list(zip(*rows.GetRows()))
        connection.Close()
        found = []
        for url, changed, size, kind in table:
            path = (url or "").removeprefix("file:").replace("/", "\\")
            if path and changed and not _CLUTTER.search(path):
                found.append(Found(Path(path), changed.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None),
                                   int(size or 0), kind == "Directory"))
        return found
    except Exception as e:  # noqa: BLE001
        log.warning("Windows Search failed: %s", e)
        raise Problem("Windows Search isn't answering, so I can't look for files right now",
                      "विंडोज़ सर्च जवाब नहीं दे रहा, इसलिए अभी फ़ाइल नहीं ढूँढ सकते") from e
