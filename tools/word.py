"""Microsoft Word as a helper: turns a PDF into a file that can be changed, and a Word file into a PDF. All on this laptop.

Word itself runs unseen in a process of its own (word_worker.py), which is stopped if it takes too long or you stop Jarvis.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import subprocess
import sys
import winreg
from pathlib import Path

from tools.base import Problem

log = logging.getLogger("jarvis.word")
_WORKER = Path(__file__).with_name("word_worker.py")
_PATIENCE_S = 90
_QUIETLY = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


def is_there() -> bool:
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"))
        return True
    except OSError:
        return False


async def run(steps: list[dict], inside: Path) -> list[dict]:
    """Do these steps (see word_worker.py). `inside`: a folder for its own notes. One answer per step."""
    pid_file = inside / "word.pid"
    child = subprocess.Popen([sys.executable, "-I", str(_WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_QUIETLY)
    asked = json.dumps({"pid_file": str(pid_file), "steps": steps}).encode()
    try:
        out, err = await asyncio.wait_for(asyncio.to_thread(child.communicate, asked), _PATIENCE_S)
    except BaseException as e:   # too slow, or you stopped it
        _stop(child, pid_file)
        if isinstance(e, TimeoutError):
            raise Problem("Word is taking too long. Open it once to see if it's asking something",
                          "वर्ड बहुत देर लगा रहा है। उसे एक बार खोलकर देखो, शायद कुछ पूछ रहा है") from None
        raise
    if child.returncode:
        log.warning("Word failed: %s", err.decode("utf-8", "replace").strip()[-300:])
        raise Problem("Word couldn't work with that file", "वर्ड उस फ़ाइल के साथ काम नहीं कर पाया")
    return json.loads(out)


# --- a PDF's look, where Word's own conversion is a little off ------------------------------------------------

_POINT = 12700   # of Word's drawing units


def edges(pdf: Path) -> tuple[float, float]:
    """(top, bottom) margins of a PDF in points, from where its text really is."""
    import pypdf

    tops, bottoms = [], []
    for page in pypdf.PdfReader(str(pdf)).pages:
        rows: list[tuple[float, float]] = []

        def seen(text, cm, tm, font, size, rows=rows) -> None:
            if text.strip():
                rows.append((tm[4] * cm[1] + tm[5] * cm[3] + cm[5], abs(size * (tm[3] * cm[3] or tm[1] * cm[2])) or size))

        page.extract_text(visitor_text=seen)
        if rows:
            tops.append(float(page.mediabox.top) - max(y + 0.95 * size for y, size in rows))
            bottoms.append(min(y - 0.27 * size for y, size in rows) - float(page.mediabox.bottom))
    return (min(tops), min(bottoms)) if tops else (72, 72)


def straighten(doc, pdf: Path) -> None:
    """Three things Word gets wrong when it opens a PDF: it uses its standard margins at the top and bottom, it turns the line under a
    heading into a little picture with a gap above it, and a list with a single item becomes a bullet and a wide gap."""
    from docx.oxml.ns import qn
    from docx.shared import Pt

    top, bottom = edges(pdf)
    for section in doc.sections:
        section.top_margin = Pt(min(section.top_margin.pt, max(14, top)))
        section.bottom_margin = Pt(min(section.bottom_margin.pt, max(14, bottom)))
        section.header_distance, section.footer_distance = min(section.header_distance, section.top_margin), min(section.footer_distance, section.bottom_margin)
    paragraphs = list(doc.element.body.iter(qn("w:p")))
    listed = next((p.find(qn("w:pPr")) for p in paragraphs if p.find(f"{qn('w:pPr')}/{qn('w:numPr')}") is not None), None)
    for p in paragraphs:
        if line := _drawn_line(p):
            above = p.getprevious()
            if above is not None and above.tag == qn("w:p") and any((t.text or "").strip() for t in above.iter(qn("w:t"))):
                _underline(above, *line, gap=_after(p))
                p.getparent().remove(p)
        elif listed is not None:
            _into_list(p, listed)


def _drawn_line(p) -> tuple[str, float] | None:
    """(colour, thickness in points) if this paragraph is nothing but a thin horizontal line."""
    from docx.oxml.ns import qn

    if any((t.text or "").strip() for t in p.iter(qn("w:t"))):
        return None
    sizes = [(int(e.get("cx", 0)), int(e.get("cy", 0))) for e in p.iter(qn("wp:extent"))]
    if len(sizes) != 1 or sizes[0][0] < 100 * _POINT or sizes[0][1] > 4 * _POINT:
        return None
    seen = [c.get("val") for c in p.iter(qn("a:srgbClr")) if c.get("val") and not any(a.get("val") == "0" for a in c.iter(qn("a:alpha")))]   # 0 = invisible
    colour = seen[0] if seen else "000000"
    return colour, max(0.5, sizes[0][1] / _POINT)


def _after(p) -> str:
    from docx.oxml.ns import qn

    spacing = p.find(f"{qn('w:pPr')}/{qn('w:spacing')}")
    return spacing.get(qn("w:after"), "0") if spacing is not None else "0"


def _underline(p, colour: str, thick: float, gap: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    look = p.get_or_add_pPr()
    for old in look.findall(qn("w:pBdr")):
        look.remove(old)
    border, line = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", str(max(4, round(thick * 8)))), ("space", "1"), ("color", colour)):
        line.set(qn(f"w:{k}"), v)
    border.append(line)
    look._insert_pBdr(border) if hasattr(look, "_insert_pBdr") else look.insert_element_before(
        border, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap", "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi",
        "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc", "w:textDirection",
        "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange")
    look.get_or_add_spacing().set(qn("w:after"), gap)


def _into_list(p, listed) -> None:
    """A paragraph that begins with a bullet and a centred tab: make it an item of the list that the document already has."""
    from docx.oxml.ns import qn

    look = p.find(qn("w:pPr"))
    if look is None or look.find(qn("w:numPr")) is not None or not any(t.get(qn("w:val")) == "center" for t in look.iter(qn("w:tab"))):
        return
    runs, lead = p.findall(qn("w:r")), []
    for run in runs:
        text = "".join(t.text or "" for t in run.iter(qn("w:t"))).strip()
        if text not in ("", "•", "●", "▪", "\uf0b7", "-", "–"):
            break
        lead.append(run)
    if not lead or len(lead) == len(runs) or not any((t.text or "").strip() for r in lead for t in r.iter(qn("w:t"))):
        return
    new, gap = copy.deepcopy(listed), _after(p)
    p.replace(look, new)
    for run in lead:
        p.remove(run)
    if gap != "0":
        new.get_or_add_spacing().set(qn("w:after"), gap)


def _stop(child: subprocess.Popen, pid_file: Path) -> None:
    """End the helper and the Word that it started. Never a Word that you can see."""
    import psutil
    import win32gui
    import win32process

    child.kill()
    try:
        pids = {int(p) for p in pid_file.read_text(encoding="utf-8").split()}
    except (OSError, ValueError):
        return
    seen: set[int] = set()

    def look(hwnd, _) -> bool:
        if win32gui.IsWindowVisible(hwnd):
            seen.add(win32process.GetWindowThreadProcessId(hwnd)[1])
        return True

    win32gui.EnumWindows(look, None)
    for pid in pids - seen:
        try:
            if (p := psutil.Process(pid)).name().lower() == "winword.exe":
                p.kill()
        except psutil.Error:
            pass
