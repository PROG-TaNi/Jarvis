"""Reading and changing the text inside files: plain text and code, Word, Excel, PowerPoint and PDF."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

from stt.recordings import FILM, SOUND
from tools.base import Problem

MAX_BYTES = 20_000_000
_PICTURE = frozenset(".jpg .jpeg .png .gif .webp .heic .bmp".split())


# --- reading --------------------------------------------------------------------------------

def read(file: Path) -> str:
    if file.stat().st_size > MAX_BYTES:
        raise Problem(f"{file.name} is too big for me to read", f"{file.name} बहुत बड़ी फ़ाइल है")
    kind = file.suffix.lower()
    try:
        if kind in (".docx", ".docm"):
            return _word(file)
        if kind in (".xlsx", ".xlsm"):
            return _excel(file)
        if kind == ".pptx":
            return _slides(file)
        if kind == ".pdf":
            return _pdf(file)
    except Problem:
        raise
    except PermissionError:
        raise _in_use(file) from None
    except Exception as e:  # noqa: BLE001  (damaged or password-protected)
        raise Problem(f"I can't read {file.name}. It may be damaged or protected with a password",
                      f"{file.name} पढ़ी नहीं जा रही। शायद ख़राब है या पासवर्ड लगा है") from e
    if kind in SOUND | FILM:
        raise Problem(f"{file.name} is a recording, not a text", f"{file.name} रिकॉर्डिंग है, टेक्स्ट नहीं", data="Use listen_to to find out what is said in it.")
    if kind in _PICTURE:
        raise Problem(f"{file.name} has no text in it that I can read", f"{file.name} में पढ़ने लायक टेक्स्ट नहीं है")
    return _decode(file)[0]


def _word(file: Path) -> str:
    import docx
    from docx.table import Table

    out = []
    for block in docx.Document(str(file)).iter_inner_content():
        if isinstance(block, Table):
            out += [" | ".join(cell.text.strip() for cell in row.cells) for row in block.rows]
        else:
            out.append(block.text)
    return "\n".join(out)


def _excel(file: Path) -> str:
    import openpyxl

    book = openpyxl.load_workbook(file, read_only=True, data_only=True)
    try:
        out = []
        for sheet in book.worksheets:
            out.append(f"[Sheet: {sheet.title}]")
            for row in sheet.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    out.append(" | ".join("" if v is None else str(v) for v in row).rstrip(" |"))
        return "\n".join(out)
    finally:
        book.close()


def _slides(file: Path) -> str:
    """A .pptx is a zip of XML files; each text run is in an <a:t>."""
    from xml.etree import ElementTree

    space = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    with zipfile.ZipFile(file) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n)[0]))
        out = []
        for number, name in enumerate(names, 1):
            root = ElementTree.fromstring(z.read(name))
            out.append(f"[Slide {number}]")
            out += filter(None, ("".join(t.text or "" for t in p.iter(f"{space}t")) for p in root.iter(f"{space}p")))
    return "\n".join(out)


def _pdf(file: Path) -> str:
    import logging

    import pypdf

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader, out, length = pypdf.PdfReader(str(file)), [], 0
    for number, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        out.append(f"[Page {number}]\n{text}")
        length += len(text)
        if length > 200_000:
            break
    if not length:
        raise Problem(f"{file.name} is a scan: pictures of pages, without text", f"{file.name} स्कैन है, उसमें टेक्स्ट नहीं है")
    return "\n".join(out)


def _decode(file: Path) -> tuple[str, str]:
    """(text, encoding). Keeps line endings as they are."""
    raw = file.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "utf-16"
    if b"\0" in raw[:4096]:
        raise Problem(f"{file.name} isn't a text file, so I can't read it", f"{file.name} टेक्स्ट फ़ाइल नहीं है")
    encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        return raw.decode(encoding), encoding
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), "cp1252"


# --- changing -----------------------------------------------------------------------------------

def replace(file: Path, find: str, text: str) -> int:
    """Replace `find` with `text`. Returns how many places changed; 0 = `find` isn't there."""
    kind = file.suffix.lower()
    if kind == ".docx":
        return _save_word(file, lambda doc: sum(_replace_in_paragraph(p, find, text) for p in _paragraphs(doc)))
    if kind in (".xlsx", ".xlsm"):
        return _save_excel(file, lambda book: _replace_in_cells(book, find, text))
    content, encoding = _decode_for_change(file)
    newline = "\r\n" if "\r\n" in content else "\n"
    find, text = (t.replace("\r\n", "\n").replace("\n", newline) for t in (find, text))
    count = content.count(find)
    if not count:   # the AI may have seen it with slightly different spacing or capitals
        loose = re.compile(r"\s+".join(map(re.escape, find.split())), re.I) if find.split() else None
        hits = list(loose.finditer(content)) if loose else []
        if len(hits) != 1:
            return 0
        find, count = hits[0][0], 1
    _write(file, content.replace(find, text), encoding)
    return count


def add(file: Path, text: str) -> None:
    """Add to the end. In a spreadsheet, each line is a row, with | between the cells."""
    kind = file.suffix.lower()
    if kind == ".docx":
        _save_word(file, lambda doc: len([_add_paragraph(doc, line) for line in text.splitlines() or [""]]))
    elif kind in (".xlsx", ".xlsm"):
        _save_excel(file, lambda book: len([book.active.append([_value(c) for c in _cells(line)]) for line in text.splitlines()]))
    else:
        content, encoding = _decode_for_change(file)
        newline = "\r\n" if "\r\n" in content else "\n"
        if kind == ".csv" and "|" in text:
            out = io.StringIO()
            csv.writer(out, lineterminator="\n").writerows(_cells(line) for line in text.splitlines())
            text = out.getvalue().rstrip("\n")
        gap = "" if not content or content.endswith("\n") else newline
        _write(file, content + gap + text.replace("\r\n", "\n").replace("\n", newline) + newline, encoding)


def create(file: Path, text: str) -> None:
    kind = file.suffix.lower()
    file.parent.mkdir(parents=True, exist_ok=True)
    if kind == ".docx":
        _word_from_markdown(file, text)
    elif kind == ".xlsx":
        import openpyxl

        book = openpyxl.Workbook()
        for line in text.splitlines():
            book.active.append([_value(c) for c in _cells(line)])
        book.save(file)
    elif kind in ("", ".txt", ".md", ".csv", ".html", ".css", ".json", ".yaml", ".yml", ".xml", ".log", ".sql", ".tex", ".ini"):
        if kind == ".csv" and "|" in text:
            with open(file, "w", encoding="utf-8-sig", newline="") as f:   # the mark at the start lets Excel read Hindi
                csv.writer(f).writerows(_cells(line) for line in text.splitlines())
        else:
            file.write_text(text.rstrip() + "\n", encoding="utf-8")
    else:
        file.write_text(text.rstrip() + "\n", encoding="utf-8")


_INLINE = re.compile(r"\*\*(?P<b>.+?)\*\*|__(?P<b2>.+?)__|(?<![\w*])\*(?P<i>[^*\s](?:[^*]*?[^*\s])?)\*(?![\w*])|`(?P<c>[^`]+)`")
_TABLE_LINE = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")


def plain(text: str) -> str:
    """Markdown without its marks: for headings, and for plain-text files."""
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.M)
    return _INLINE.sub(lambda m: m["b"] or m["b2"] or m["i"] or m["c"], text)


def _runs(paragraph, text: str) -> None:
    """Add text to a Word paragraph, with **bold**, *italic* and `code` turned into real formatting."""
    at = 0
    for m in _INLINE.finditer(text):
        if m.start() > at:
            paragraph.add_run(text[at:m.start()])
        run = paragraph.add_run(m["b"] or m["b2"] or m["i"] or m["c"])
        run.bold, run.italic = bool(m["b"] or m["b2"]) or None, bool(m["i"]) or None
        if m["c"]:
            run.font.name = "Consolas"
        at = m.end()
    if at < len(text):
        paragraph.add_run(text[at:])


def _word_from_markdown(file: Path, text: str) -> None:
    """A Word document from simple Markdown: # headings, - and 1. lists, | tables |, > quotes, **bold** and *italic*.
    Every other line becomes a paragraph of its own, so letters keep their shape."""
    import docx

    doc = docx.Document()
    lines, i, titled = text.splitlines(), 0, False
    while i < len(lines):
        line = lines[i].rstrip()
        bare = line.strip()
        i += 1
        if not bare or re.fullmatch(r"[-*_]{3,}", bare):
            continue
        if heading := re.match(r"^(#{1,6})\s+(.+)", bare):
            level, words = len(heading[1]), plain(heading[2].strip(" #"))
            if level == 1 and not titled:
                doc.add_heading(words, 0)
                doc.core_properties.title, titled = words, True
            else:
                doc.add_heading(words, min(max(level - 1, 1), 3))
            continue
        if bare.startswith("|") and i < len(lines) and _TABLE_LINE.match(lines[i].strip()):
            rows, i = [_cells(bare)], i + 1
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i].strip()))
                i += 1
            table = doc.add_table(rows=len(rows), cols=max(map(len, rows)))
            try:
                table.style = "Light Grid Accent 1"
            except (KeyError, ValueError):
                table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    _runs(table.cell(r, c).paragraphs[0], cell)
            continue
        if m := re.match(r"^(\s*)[-*•]\s+(.+)", line):
            _runs(doc.add_paragraph(style="List Bullet 2" if len(m[1].expandtabs(4)) >= 2 else "List Bullet"), m[2])
        elif m := re.match(r"^\s*\d{1,3}[.)]\s+(.+)", line):
            _runs(doc.add_paragraph(style="List Number"), m[1])
        elif m := re.match(r"^>\s?(.*)", bare):
            _runs(doc.add_paragraph(style="Quote"), m[1])
        else:
            _runs(doc.add_paragraph(), bare)
    doc.core_properties.author = "Jarvis"
    doc.save(str(file))


def _in_use(file: Path) -> Problem:
    return Problem(f"{file.name} is open in another program. Close it there and ask me again",
                   f"{file.name} किसी और प्रोग्राम में खुली है। वहाँ बंद करके फिर बोलना")


def _decode_for_change(file: Path) -> tuple[str, str]:
    if file.suffix.lower() in (".pdf", ".doc", ".xls", ".ppt", ".pptx", ".odt", ".ods") or file.suffix.lower() in _PICTURE | SOUND | FILM:
        raise Problem(f"I can't change {file.suffix[1:].upper()} files", f"{file.suffix[1:].upper()} फ़ाइलें बदली नहीं जा सकतीं")
    if file.stat().st_size > 2_000_000:
        raise Problem(f"{file.name} is too big for me to change safely", f"{file.name} बहुत बड़ी है")
    return _decode(file)


def _write(file: Path, content: str, encoding: str) -> None:
    try:
        data = content.encode(encoding)
    except UnicodeEncodeError:   # an old-style file that can't hold Hindi: make it a modern one
        data = content.encode("utf-8-sig")
    try:
        file.write_bytes(data)
    except PermissionError:
        raise _in_use(file) from None


def _save_word(file: Path, work) -> int:
    import docx

    try:
        doc = docx.Document(str(file))
        if changed := work(doc):
            doc.save(str(file))
        return changed
    except PermissionError:
        raise _in_use(file) from None


def _paragraphs(doc):
    from docx.table import Table

    def inside(container):
        for block in container.iter_inner_content():
            if isinstance(block, Table):
                for row in block.rows:
                    for cell in row.cells:
                        yield from inside(cell)
            else:
                yield block
    yield from inside(doc)


def _replace_in_paragraph(p, find: str, text: str) -> int:
    """Word splits a sentence into pieces with their own formatting. Change only the pieces involved."""
    count, start = 0, 0
    while (at := p.text.find(find, start)) >= 0:
        position, first = 0, True
        for run in p.runs:
            begin, end = max(at - position, 0), min(at + len(find) - position, len(run.text))
            size = len(run.text)
            if begin < end:
                run.text = run.text[:begin] + (text if first else "") + run.text[end:]
                first = False
            position += size
        if first:   # the words sit in a link or a field, which python-docx doesn't give us as text pieces
            return count
        count, start = count + 1, at + len(text)
    return count


def _add_paragraph(doc, line: str) -> None:
    """In the style of the last paragraph, so a new list item becomes part of the list."""
    last = next((p for p in reversed(doc.paragraphs) if p.text.strip()), None)
    doc.add_paragraph(line, style=last.style if last is not None and not last.style.name.startswith(("Heading", "Title")) else None)


_LOST_ON_SAVE = re.compile(r"^xl/(charts|drawings|media|pivotTables|slicers|embeddings|activeX|ctrlProps|model|threadedComments)/|vbaProject")


def _save_excel(file: Path, work) -> int:
    import openpyxl

    with zipfile.ZipFile(file) as z:
        if any(_LOST_ON_SAVE.search(n) for n in z.namelist()):
            raise Problem(f"{file.name} has charts, pictures or macros that would be lost if I changed it, so I left it alone",
                          f"{file.name} में चार्ट, तस्वीरें या मैक्रो हैं जो बदलने से उड़ जाते, इसलिए उसे नहीं छेड़ा")
    try:
        book = openpyxl.load_workbook(file)
        if changed := work(book):
            book.save(file)
        return changed
    except PermissionError:
        raise _in_use(file) from None


def _replace_in_cells(book, find: str, text: str) -> int:
    count = 0
    for sheet in book.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is None or cell.data_type == "f":   # leave formulas alone
                    continue
                if find == str(cell.value):
                    cell.value, count = _value(text), count + 1
                elif isinstance(cell.value, str) and find in cell.value:
                    cell.value, count = cell.value.replace(find, text), count + 1
    return count


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|" if "|" in line else "\t")]


_REACHES_OUT = re.compile(r"webservice|hyperlink|import|call|register|exec|rtd|\||://|\[", re.I)


def _value(text: str):
    """Numbers as numbers, so Excel can add them up."""
    if text.startswith("=") and _REACHES_OUT.search(text):
        raise Problem("that formula reaches outside the file, so I won't put it in", "यह फ़ॉर्मूला फ़ाइल के बाहर पहुँचता है, इसलिए नहीं डाला")
    if re.fullmatch(r"-?\d{1,15}(\.\d+)?", text) and not re.match(r"-?0\d", text):
        return float(text) if "." in text else int(text)
    return text
