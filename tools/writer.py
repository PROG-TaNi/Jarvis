"""Writing whole documents: reports, essays, letters, notes on a topic.

The writing is a request of its own to the AI, made in the background, so you can carry on talking.
It shows up in the app as a task with its progress, and the finished file is listed under Documents.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Literal

from stt.phrases import is_hinglish
from tools import documents, win
from tools.base import Problem, Result, tool
from tts.text import language_of

# words to aim for, and the most the AI may write (thinking included)
_LENGTHS = {"short": (400, 1400), "medium": (900, 2600), "long": (1800, 4600)}

_WRITER = """\
You are an excellent writer. Write the complete document that was asked for, ready to use as it is.
- First line: the title, as "# Title". Then sections with "## Heading", short paragraphs, and "- " or "1. " lists \
where they help. **Bold** for a few key terms. A table as "| a | b |" lines only if it really helps.
- About {words} words, in {language}.
- Be accurate. If you aren't sure of a fact, figure, name or quote, leave it out rather than invent it.
- Only the document itself: no note to the reader about how you wrote it, no offer of changes at the end."""


def folder() -> Path:
    return (win.folder("documents") or win.folder("home")) / "Jarvis"


def _language(ctx, asked: str) -> str:
    asked = asked.strip().lower()
    if asked.startswith(("hi", "हि")):
        return "Hindi"
    if asked.startswith("en") or asked == "":
        return "Hindi" if not asked and (language_of(ctx.said) == "hi" or is_hinglish(ctx.said)) else "English"
    return asked.title()


def _title(text: str, topic: str) -> str:
    m = re.search(r"^#\s+(.+)$", text, re.M)
    title = documents.plain(m[1]).strip() if m else topic.strip()
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    return " ".join(title.split())[:80].strip(" .") or "Document"


def new_file(title: str, kind: str) -> Path:
    inside = folder()
    path, n = inside / f"{title}.{kind}", 2
    while path.exists():
        path, n = inside / f"{title} ({n}).{kind}", n + 1
    return path


def _tidy(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:markdown|md)?\s*\n(.*?)\n```$", r"\1", text, flags=re.S)   # wrapped in a code block
    return re.sub(r"\n{3,}", "\n\n", text).strip()


@tool("Write a whole document, such as a report, essay, article, letter, story, speech, plan or study notes, and save it as "
      "a file in Documents\\Jarvis. It's written in the background and the user is told when it's ready, so just say it's "
      "being written. Don't write the text yourself: describe what's wanted.",
      final=True, timeout_s=10,
      wanted=r"write|draft|essay|report|article|document|doc\b|letter|story|speech|notes|plan|summary|likh|लिख|निबंध|लेख|रिपोर्ट|पत्र|चिट्ठी",
      ask=("Write a document about {topic}?", "{topic} पर डॉक्यूमेंट लिखूँ?"),
      topic="what it is about, in a few words", details="anything else asked for: who it's for, points to cover, tone",
      length="short: about 1 page; medium: 2 or 3 pages; long: about 5", kind="docx = Word; md or txt for plain text",
      language="English or Hindi; empty = the language the user spoke")
async def write_document(ctx, topic: str, details: str = "", length: Literal["short", "medium", "long"] = "medium",
                         kind: Literal["docx", "md", "txt"] = "docx", language: str = "") -> Result:
    if getattr(ctx, "brain", None) is None:
        raise Problem("I can't write documents in this mode", "इस मोड में डॉक्यूमेंट नहीं लिखे जा सकते")
    topic = " ".join(topic.split()).strip(" .")
    if not topic:
        raise Problem("What should the document be about?", "डॉक्यूमेंट किस बारे में हो?")
    words, tokens = _LENGTHS.get(length, _LENGTHS["medium"])
    lang = _language(ctx, language)
    said = ctx.said

    async def write(job) -> None:
        messages = [{"role": "system", "content": _WRITER.format(words=words, language=lang)},
                    {"role": "user", "content": f"Topic: {topic}" + (f"\nAlso: {details}" if details else "")
                     + (f"\nThe request, in the user's own words: {said}" if said else "")}]
        text, last = "", 0
        ctx.jobs.update(job, detail="Writing…", progress=0.02)
        async for piece in ctx.brain.reply(messages, "hi" if lang == "Hindi" else "en", max_tokens=tokens):
            if isinstance(piece, str):
                text += piece
                n = len(text.split())
                if n - last >= 30:
                    last = n
                    ctx.jobs.update(job, detail=f"{n:,} words so far", progress=min(0.05 + 0.9 * n / words, 0.95))
        text = _tidy(text)
        n = len(documents.plain(text).split())
        if n < 40:
            raise Problem("the writing came back almost empty. Try again in a minute", "लिखा हुआ लगभग ख़ाली आया। एक मिनट बाद फिर कोशिश करना")
        title = _title(text, topic)
        path = new_file(title, kind)
        body = text if kind != "txt" else documents.plain(text)
        await asyncio.to_thread(lambda: ctx.backups.change(path, lambda: documents.create(path, body)))
        ctx.library.add(path, "written", words=n, about=topic)
        ctx.remember(path)
        job.files.append(str(path))
        ctx.jobs.update(job, detail=f"{n:,} words · saved in Documents\\Jarvis", progress=1.0)
        ctx.announce((f"Your document is ready: {title}, {n:,} words. It's in Documents, in the Jarvis folder.",
                      f"डॉक्यूमेंट तैयार है: {title}, {n:,} शब्द। Documents के Jarvis फ़ोल्डर में रखा है।"))

    job = ctx.jobs.start("document", topic[:1].upper() + topic[1:], write)
    return Result(("I'm writing it now, and I'll tell you when it's ready.", "लिखना शुरू हो गया है। तैयार होते ही ख़बर मिल जाएगी।"),
                  data=f"The document is being written in the background (task {job.id}); the user will be told when it's ready.")
