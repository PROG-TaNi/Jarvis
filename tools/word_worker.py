"""Microsoft Word at work, unseen. A small process of its own (started by word.py), so a Word that hangs can't hang Jarvis.

It gets a list of steps as JSON and can do only these two things:
  to_word   open a PDF (or an older document) and save it as .docx, which keeps its look
  finish    bring a .docx back to a number of pages if it has grown, save it, and make a PDF of it
Macros never run, and nothing but the files named in the steps is touched.
"""
import json
import sys
from pathlib import Path

_DOCX, _PDF, _PAGES, _NO_MACROS = 16, 17, 2, 3   # Word's own numbers for these
_SMALLEST_MARGIN = 20                            # points; printers need about that much


def _words() -> set[int]:
    import psutil

    return {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "winword.exe"}


def _pages(doc) -> int:
    doc.Repaginate()
    return doc.ComputeStatistics(_PAGES)


def _margins(doc, top: float, bottom: float) -> None:
    for section in doc.Sections:
        page = section.PageSetup
        page.TopMargin = min(page.TopMargin, max(_SMALLEST_MARGIN, page.TopMargin * top))
        page.BottomMargin = min(page.BottomMargin, max(_SMALLEST_MARGIN, page.BottomMargin * bottom))


def _gaps(doc, factor: float) -> None:
    for p in doc.Paragraphs:
        if p.SpaceBefore > 1:
            p.SpaceBefore = round(p.SpaceBefore * factor * 2) / 2
        if p.SpaceAfter > 1:
            p.SpaceAfter = round(p.SpaceAfter * factor * 2) / 2


def _fit(doc, pages: int) -> list[str]:
    """Back to `pages` pages, starting with the changes you'd notice least. Says which were needed."""
    done = []
    for name, change in (("bottom margin", lambda: _margins(doc, 1, 0.5)), ("gaps", lambda: _gaps(doc, 0.75)),
                         ("margins", lambda: _margins(doc, 0.75, 0.5)), ("gaps", lambda: _gaps(doc, 0.6)),
                         ("text size", doc.FitToPages), ("text size", doc.FitToPages)):
        if _pages(doc) <= pages:
            break
        try:
            change()
            done.append(name)
        except Exception:  # noqa: BLE001  (Word can't always shrink the text; the rest still counts)
            pass
    return list(dict.fromkeys(done))


def main() -> None:
    import win32com.client

    asked = json.load(sys.stdin)
    before = _words()
    word = win32com.client.DispatchEx("Word.Application")
    Path(asked["pid_file"]).write_text(" ".join(map(str, _words() - before)), encoding="utf-8")
    answers = []
    try:
        word.DisplayAlerts = 0
        word.AutomationSecurity = _NO_MACROS

        def pages_of(file: str) -> int:
            doc = word.Documents.Open(file, False, True, False)
            try:
                return _pages(doc)
            finally:
                doc.Close(0)

        for step in asked["steps"]:
            pages = step.get("pages") or (pages_of(step["like"]) if step.get("like") else 0)
            doc = word.Documents.Open(step["file"], False, step["do"] == "to_word", False)
            try:
                if step["do"] == "to_word":
                    doc.SaveAs2(step["to"], _DOCX)
                    answers.append({"pages": _pages(doc)})
                else:
                    shrunk = _fit(doc, pages) if pages else []
                    doc.Save()
                    doc.ExportAsFixedFormat(step["pdf"], _PDF)
                    answers.append({"pages": _pages(doc), "wanted": pages, "shrunk": shrunk})
            finally:
                doc.Close(0)
    finally:
        if word.Documents.Count:   # you opened something meanwhile, and Windows put it in here: it's yours now
            word.Visible = True
        else:
            word.Quit(0)
    json.dump(answers, sys.stdout)


if __name__ == "__main__":
    main()
