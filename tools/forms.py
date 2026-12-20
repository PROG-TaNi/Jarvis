"""The design of a resume: which lines it has, putting new words into them, and making the files.

Word files are changed directly. A PDF is turned into a Word file first, by Word on this laptop (word.py). A web page is changed
directly too, and printed to a PDF by Edge, which draws it just like the browser it was made with.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from tools import documents, win, word
from tools.base import Problem

log = logging.getLogger("jarvis.resume")
WORD, WEB = (".docx", ".pdf", ".doc", ".odt", ".rtf"), (".html", ".htm")

# --- what a line of a resume is ---------------------------------------------------------------------

_LEAD = re.compile(r"^(?:[\s•●▪■◦○·‣➢➤✓✔❖*§\uf0b7\uf0a7\uf0d8\u2010-\u2015-]|o\s)+")
_CONTACT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:https?://|www\.)\S+"
                      r"|\b(?:[\w-]+\.)*(?:linkedin|github|gitlab|leetcode|kaggle|behance|medium)\.(?:com|in|io)\S*|\+?\(?\d[\d ()-]{8,}\d", re.I)
_DATED = re.compile(r"\b(?:19|20)\d\d\b|\bpresent\b|\bsem(?:ester)?\b|\bc?gpa\b", re.I)
_LEFT_ALONE = re.compile(r"educat|academ|qualificat|certif|course|award|achievement|honou?r|declarat|personal|referen|hobb|interest|^languages?$"
                         r"|contact|publication", re.I)
_WHOLE = re.compile(r"summary|objective|profile|about|skill|competenc|expertise|strength|tools|technolog", re.I)
_WORK = re.compile(r"experience|project|work|employment|intern", re.I)


@dataclass
class Line:
    number: int
    text: str                       # with ** around bold words, without the bullet
    free: bool = False              # may be reworded
    block: int = 0                  # lines under the same employer, project or heading
    whole: bool = False             # sums up the whole resume, such as the skills: the rest of it counts as proof
    lead: str = ""                  # the bullet and the space after it
    marked: bool = False            # has both bold and normal words
    places: list = field(default_factory=list, repr=False)   # the paragraph, and its twin for old programs if there is one


def plain(text: str) -> str:
    return text.replace("**", "")


def is_contact(text: str) -> bool:
    return any(re.search(r"[@a-z]", m[0], re.I) or len(re.sub(r"\D", "", m[0])) >= 10 for m in _CONTACT.finditer(text))


def without_contact(text: str, name: str = "") -> str:
    text = _CONTACT.sub(lambda m: "[…]" if is_contact(m[0]) else m[0], text)
    return re.sub(re.escape(name), "[name]", text, flags=re.I) if len(name) > 3 else text


def _tag(element) -> str:
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


_AS_TEXT = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-", "sym": "•", "rPr": "", "lastRenderedPageBreak": "", "softHyphen": ""}


def _runs(p) -> list[tuple] | None:
    """[(run, text)] of a paragraph. None if it has anything but plain text in it, like a link, a field or a picture: then it's left alone."""
    out = []
    for child in p:
        if _tag(child) in ("pPr", "proofErr", "bookmarkStart", "bookmarkEnd"):
            continue
        if _tag(child) != "r" or any(_tag(x) != "t" and _tag(x) not in _AS_TEXT for x in child):
            return None
        out.append((child, "".join((x.text or "") if _tag(x) == "t" else _AS_TEXT[_tag(x)] for x in child)))
    return out


def _bold(run, normally: bool) -> bool:
    from docx.oxml.ns import qn

    b = run.find(f"{qn('w:rPr')}/{qn('w:b')}")
    return normally if b is None else b.get(qn("w:val"), "1") not in ("0", "false", "off")


class _Reader:
    """Goes through a resume from top to bottom and decides about every line what may be done with it."""

    def __init__(self):
        self.lines: list[Line] = []
        self._block, self._section, self._after_free = 0, "", False

    def add(self, whole: str, place, *, simple: bool, weights: set[bool], listed: bool, style: str, marked: str) -> None:
        """`simple`: nothing but text. `weights`: bold, normal or both. `style`: of a Word file, or Heading. `marked`: the text with ** in it."""
        if not whole.strip():
            return
        lead = m[0] if (m := _LEAD.match(whole)) else ""
        line = Line(len(self.lines) + 1, " ".join(whole[len(lead):].split()), lead=lead, places=[place])
        bare, listed = line.text.strip(" :"), listed or bool(lead.strip()) or style.startswith("List")
        titled = style.startswith(("Heading", "Title"))
        heading = not listed and len(bare) <= 45 and not re.search(r"[.\d]$|,", bare) and (titled or bare.isupper() or weights == {True})
        if heading and self.lines and (bare.isupper() or titled or any(r.search(bare) for r in (_LEFT_ALONE, _WHOLE, _WORK))):
            if any(r.search(bare) for r in (_LEFT_ALONE, _WHOLE, _WORK)) or not self._section:   # not the name of an employer
                self._section = bare
        useful = len(bare) >= 25 or ":" in line.text or line.text.count(",") >= 2
        dated = _DATED.search(bare) and len(bare) < 130 and not (listed and len(bare) > 60)
        line.free = bool(simple and self._section and not heading and useful and not dated and not is_contact(whole)
                         and not re.search(r"[\t\n]", whole[len(lead):].strip()) and not _LEFT_ALONE.search(self._section))
        if heading or self._after_free and not line.free:
            self._block += 1
        line.block, line.whole, self._after_free = self._block, bool(_WHOLE.search(self._section)), line.free
        if line.free and weights == {True, False}:
            line.marked, line.text = True, " ".join(marked[len(lead):].split() if lead and marked.startswith(lead) else marked.split())
        self.lines.append(line)


def lines_of(doc) -> list[Line]:
    """Every paragraph of a Word file that has text, also in tables and text boxes."""
    from docx.oxml.ns import qn

    styles, reader = {s.style_id: s for s in doc.styles}, _Reader()
    for p in doc.element.body.iter(qn("w:p")):
        if any(_tag(a) == "Fallback" for a in p.iterancestors()):   # the copy of a text box for old programs: change it along
            words = "".join(t for _, t in _runs(p) or [])
            if twin := next((x for x in reader.lines if words and _whole_text(x.places[0]) == words), None):
                twin.places.append(p)
            continue
        named = p.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
        style = styles.get(named.get(qn("w:val"))) if named is not None else None
        normally = bool(style is not None and getattr(style, "font", None) is not None and style.font.bold)
        runs, whole = _runs(p), _whole_text(p)
        lead = m[0] if (m := _LEAD.match(whole)) else ""
        reader.add(whole, p, simple=runs is not None, weights={_bold(r, normally) for r, t in runs or [] if t.strip()},
                   listed=p.find(f"{qn('w:pPr')}/{qn('w:numPr')}") is not None, style=style.name if style is not None else "",
                   marked=_with_marks(runs, lead, normally) if runs else "")
    return reader.lines


def _whole_text(p) -> str:
    from docx.oxml.ns import qn

    runs = _runs(p)
    return "".join(t for _, t in runs) if runs is not None else "".join(
        t.text or "" for t in p.iter(qn("w:t")) if next(a for a in t.iterancestors() if _tag(a) == "p") is p)


def _with_marks(runs, lead: str, normally: bool) -> str:
    parts, skip = [], len(lead)
    for run, text in runs:
        cut, skip = min(skip, len(text)), max(0, skip - len(text))
        if text := text[cut:]:
            bold = _bold(run, normally) if text.strip() else parts[-1][0] if parts else False
            if parts and parts[-1][0] == bold:
                parts[-1][1] += text
            else:
                parts.append([bold, text])
    marked = "".join(re.sub(r"^(\s*)(.*?)(\s*)$", r"\1**\2**\3", t, flags=re.S) if bold and t.strip() else t for bold, t in parts)
    return " ".join(marked.split())


# --- putting new words in ----------------------------------------------------------------------------

def put(line: Line, new: str, from_pdf: bool) -> None:
    for p in line.places:
        _fill(p, line, new, from_pdf)


def _fill(p, line: Line, new: str, from_pdf: bool) -> None:
    """Replace the words of a paragraph. Its bullet stays, and the new words get the look of the old ones."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    skip, after = len(line.lead), None
    looks: dict[bool, tuple[int, object]] = {}
    for run, text in _runs(p):
        if skip and skip >= len(text):
            skip, after = skip - len(text), run
            continue
        rest, bold = text[skip:], _bold(run, False)
        if rest.strip() and len(rest) > looks.get(bold, (0, None))[0]:
            looks[bold] = (len(rest), copy.deepcopy(run.find(qn("w:rPr"))))
        if skip:   # the bullet and the first words are one piece: keep the bullet
            _write(run, text[:skip])
            skip, after = 0, run
        else:
            p.remove(run)
    if after is None:
        after = p.find(qn("w:pPr"))
    usual = max(looks.values(), key=lambda v: v[0])[1] if looks else None
    for text, bold in [(t, i % 2 == 1) for i, t in enumerate(new.split("**"))] if line.marked else [(plain(new), None)]:
        if not text:
            continue
        look = copy.deepcopy(looks[bold][1] if bold in looks else usual)
        if bold is not None and bold not in looks:
            look = look if look is not None else OxmlElement("w:rPr")
            for b in look.findall(qn("w:b")):
                look.remove(b)
            if bold:
                look.insert(1 if look.find(qn("w:rFonts")) is not None else 0, OxmlElement("w:b"))
        if look is not None and from_pdf:   # Word squeezed or stretched the old words to exactly their old width
            for name in ("w:spacing", "w:w", "w:kern", "w:fitText"):
                for x in look.findall(qn(name)):
                    look.remove(x)
        run = OxmlElement("w:r")
        if look is not None:
            run.append(look)
        _write(run, text)
        if after is None:
            p.insert(0, run)
        else:
            after.addnext(run)
        after = run


def _write(run, text: str) -> None:
    from docx.oxml import OxmlElement

    symbol = any(_tag(x) == "sym" for x in run)
    for x in [x for x in run if _tag(x) not in ("rPr", "sym")]:
        run.remove(x)
    for i, part in enumerate((text.replace("•", "") if symbol else text).split("\t")):
        if i:
            run.append(OxmlElement("w:tab"))
        if part:
            t = OxmlElement("w:t")
            t.text = part
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            run.append(t)


# --- web pages ------------------------------------------------------------------------------------------

_INLINE = frozenset("b strong i em span u small code mark sup sub a br font".split())
_STRONG = frozenset(("b", "strong"))


def lines_of_page(page) -> list[Line]:
    """The same for a web page: every element that holds text and no other blocks."""
    reader, done = _Reader(), set()
    body = page.find(".//body")
    for e in (body if body is not None else page).iter():
        if not isinstance(e.tag, str) or e.tag in _INLINE or e.tag in ("script", "style", "title", "svg") or any(a in done for a in e.iterancestors()):
            continue
        inside = [x for x in e.iterdescendants() if isinstance(x.tag, str)]
        own = (e.text or "") + "".join(c.tail or "" for c in e)
        if any(x.tag not in _INLINE for x in inside):
            if own.strip():   # text next to blocks: shown to the AI by those blocks only, and never changed
                continue
            continue
        if not "".join(e.itertext()).strip():
            continue
        done.add(e)
        looks = {_look(x) for x in inside}
        simple = len(looks) <= 1 and "a" not in {x.tag for x in inside} and "br" not in {x.tag for x in inside} and all(len(x) == 0 for x in inside)
        row = not own.strip() and len(inside) > 1   # "Company" and "2024" at the two ends of a line
        parts = [(False, e.text or "")] + [y for c in e for y in ((True, "".join(c.itertext()) if isinstance(c.tag, str) else ""), (False, c.tail or ""))]
        whole = ("\t" if row else "").join(" ".join(t.split(" ")) for _, t in parts if t.strip() or not row)
        reader.add(re.sub(r"\s*\n\s*", " ", whole), e, simple=simple and not row, weights={strong for strong, t in parts if t.strip()}, listed=e.tag == "li",
                   style="Heading" if re.fullmatch("h[1-6]", e.tag) else "", marked="".join(
                       re.sub(r"^(\s*)(.*?)(\s*)$", r"\1**\2**\3", t, flags=re.S) if strong and t.strip() else t for strong, t in parts))
    return reader.lines


def _look(e) -> tuple:
    return e.tag, e.get("class", ""), e.get("style", "")


def put_in_page(line: Line, new: str) -> None:
    from lxml import etree

    [e] = line.places
    mark = next((c for c in e if isinstance(c.tag, str)), None)
    everything = mark is not None and not line.marked   # all of it is bold
    for c in list(e):
        e.remove(c)
    e.text, last = line.lead, None
    for i, text in enumerate(new.split("**") if line.marked else [plain(new)]):
        if not text:
            continue
        if mark is not None and (i % 2 or everything):
            last = etree.SubElement(e, mark.tag, dict(mark.attrib))
            last.text = text
        elif last is None:
            e.text += text
        else:
            last.tail = (last.tail or "") + text


# --- from the resume to the new files ------------------------------------------------------------------------

def original_of(path: Path) -> Path:
    """The file that this PDF was made from, if it's still next to it: changing that keeps the design exactly."""
    if path.suffix.lower() != ".pdf":
        return path
    try:
        words = _words(documents.read(path))
        beside = [f for f in path.parent.iterdir() if f.suffix.lower() in (".docx", *WEB) and f.stat().st_size < 3_000_000 and not f.name.startswith("~$")]
        beside.sort(key=lambda f: (f.stem.lower() != path.stem.lower(), f.name))
        for f in beside[:12]:
            if f.stem.lower()[:5] == path.stem.lower()[:5] or len(beside) <= 3:
                other = _words(documents.read(f) if f.suffix.lower() == ".docx" else " ".join(x.text for x in lines_of_page(_open_page(f))))
                if len(words & other) >= 0.9 * max(len(words), len(other), 1):
                    return f
    except (OSError, ValueError, Problem) as e:
        log.info("no original found: %s", type(e).__name__)
    return path


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{4,}|\d{2,}", plain(text).lower()))


def _open_page(file: Path):
    import lxml.html

    return lxml.html.document_fromstring(file.read_bytes())


def pages_of(pdf: Path) -> int:
    import pypdf

    return len(pypdf.PdfReader(str(pdf)).pages)


def _end(pid: int) -> None:
    """Stop the browser that was started for printing, with all its helpers."""
    import psutil

    try:
        first = psutil.Process(pid)
        for p in [*first.children(recursive=True), first]:
            p.kill()
    except psutil.Error:
        pass


class Form:
    """A copy of a resume that is being filled in, inside the folder `tmp`. `path` itself is never changed."""

    def __init__(self, path: Path, tmp: Path):
        self.path, self.source, self._tmp = path, path, tmp
        self.lines: list[Line] = []
        self._doc, self._pages = None, 0

    @property
    def is_page(self) -> bool:
        return self.source.suffix.lower() in WEB

    async def open(self) -> None:
        import docx

        self.source = await asyncio.to_thread(original_of, self.path)
        kind = self.source.suffix.lower()
        self._start, self._draft, self._pdf = self._tmp / f"start{kind}", self._tmp / f"draft{kind if self.is_page else '.docx'}", self._tmp / "draft.pdf"
        try:
            await asyncio.to_thread(shutil.copyfile, self.source, self._start)
            self._pages = await asyncio.to_thread(pages_of, self.path) if self.path.suffix.lower() == ".pdf" else 0
        except PermissionError:
            raise documents._in_use(self.source) from None
        if self.is_page:
            self._doc = await asyncio.to_thread(_open_page, self._start)
            self.lines = lines_of_page(self._doc)
            if not self._pages:
                self._pages = await self._print(self._doc, self._tmp / "start.pdf")
            return
        if kind != ".docx":
            [done] = await word.run([{"do": "to_word", "file": str(self._start), "to": str(self._draft)}], self._tmp)
            self._pages = self._pages or done["pages"]
        self._doc = await asyncio.to_thread(docx.Document, str(self._start if kind == ".docx" else self._draft))
        if kind == ".pdf":
            await asyncio.to_thread(word.straighten, self._doc, self._start)
        self.lines = await asyncio.to_thread(lines_of, self._doc)

    def put(self, line: Line, new: str) -> None:
        if self.is_page:
            put_in_page(line, new)
        else:
            put(line, new, self.source.suffix.lower() != ".docx")

    async def finish(self) -> tuple[list[Path], bool]:
        """(the files, has it more pages than before?). The first one is the one that can be changed further."""
        if self.is_page:
            pages = await self._print(self._doc, self._pdf)
            for zoom in (0.98, 0.96, 0.94, 0.92, 0.9):   # a line too much: everything a touch smaller
                if pages <= self._pages:
                    break
                pages = await self._print(self._doc, self._pdf, zoom)
            return [self._draft, self._pdf], pages > self._pages
        self._doc.save(str(self._draft))
        if not word.is_there():
            return [self._draft], False
        step = {"do": "finish", "file": str(self._draft), "pdf": str(self._pdf)}
        step |= {"pages": self._pages} if self._pages else {"like": str(self._start)}
        [done] = await word.run([step], self._tmp)
        return [self._draft, self._pdf], done["pages"] > done["wanted"]

    async def _print(self, page, pdf: Path, zoom: float = 1) -> int:
        """The page as a PDF, made by Edge without a window and with a profile of its own. Returns its number of pages."""
        import lxml.html
        from lxml import etree

        edge = win.browser_exe("microsoft edge") or win.browser_exe("google chrome")
        if not edge:
            raise Problem("I need Microsoft Edge to print that resume", "उस रिज़्यूमे को प्रिंट करने के लिए एज चाहिए")
        for old in page.xpath("//style[@id='jarvis']"):
            old.getparent().remove(old)
        if zoom != 1 and (head := page.find("head")) is not None:
            etree.SubElement(head, "style", id="jarvis").text = f"@media print {{ body {{ zoom: {zoom} }} }}"
        doctype = page.getroottree().docinfo.doctype or "<!DOCTYPE html>"
        self._draft.write_bytes(lxml.html.tostring(page, encoding="utf-8", doctype=doctype))
        pdf.unlink(missing_ok=True)
        child = subprocess.Popen([edge, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", "--no-pdf-header-footer",
                                  f"--user-data-dir={self._tmp / 'edge'}", f"--print-to-pdf={pdf}", self._draft.as_uri()],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=word._QUIETLY)
        try:
            await asyncio.wait_for(asyncio.to_thread(child.wait), 40)
        except BaseException as e:
            _end(child.pid)
            if isinstance(e, TimeoutError):
                raise Problem("Printing the resume took too long", "रिज़्यूमे प्रिंट होने में बहुत देर लगी") from None
            raise
        if not pdf.exists():
            raise Problem("The resume couldn't be printed", "रिज़्यूमे प्रिंट नहीं हो पाया")
        return await asyncio.to_thread(pages_of, pdf)
