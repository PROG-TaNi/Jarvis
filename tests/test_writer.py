"""Writing whole documents: in the background, saved in Documents\\Jarvis, listed in the app, announced when ready."""
import asyncio
from pathlib import Path

import pytest
from docx import Document

from tools import writer
from tools.base import Problem

REPORT = ("# Solar Energy in India\n\n" + "India gets plenty of sunshine all year round. " * 50
          + "\n\n## Costs\n\n| Item | Cost |\n|---|---|\n| Panel | 100 |\n")


class FakeBrain:
    def __init__(self, text):
        self.text, self.asked = text, []

    async def reply(self, messages, language="en", tools=None, **kw):
        self.asked.append((messages, language, kw.get("max_tokens")))
        for piece in self.text.split(" "):
            yield piece + " "
            await asyncio.sleep(0)


async def finish(job):
    for _ in range(300):
        if not job.running:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the job didn't finish")


async def test_a_document_is_written_in_the_background_saved_listed_and_announced(ctx):
    ctx.brain = FakeBrain(REPORT)
    heard, progress = [], []
    ctx.announce = heard.append
    ctx.jobs.listeners.append(lambda j: progress.append(j.progress))
    ctx.new_turn("write a short report on solar energy in India")
    result = await writer.write_document(ctx, " solar energy in India. ", length="short")
    assert "writing it now" in result.say[0]
    [job] = ctx.jobs.all()
    assert (job.title, job.kind) == ("Solar energy in India", "document")
    await finish(job)
    assert job.status == "done", job.detail
    path = Path(job.files[0])
    assert path == writer.folder() / "Solar Energy in India.docx"
    doc = Document(str(path))
    assert doc.paragraphs[0].text == "Solar Energy in India" and len(doc.tables) == 1
    entry = ctx.library.all()[0]
    assert (entry["how"], entry["about"]) == ("written", "solar energy in India") and entry["words"] > 300
    assert heard[0][0].startswith("Your document is ready: Solar Energy in India")
    assert len([p for p in progress if p and 0.05 < p < 1]) >= 5   # the app saw it grow
    messages, language, max_tokens = ctx.brain.asked[0]
    assert (language, max_tokens) == ("en", 1400) and "About 400 words, in English" in messages[0]["content"]
    assert "write a short report" in messages[1]["content"]


async def test_hindi_when_asked_in_hindi_and_the_same_title_twice_gets_a_new_file(ctx):
    ctx.brain = FakeBrain("# सौर ऊर्जा\n\n" + "भारत में साल भर खूब धूप रहती है। " * 30)
    ctx.new_turn("सौर ऊर्जा पर एक छोटा लेख लिखो")
    for _ in range(2):
        await writer.write_document(ctx, "सौर ऊर्जा", length="short", kind="md")
        await finish(ctx.jobs.all()[-1])
    assert sorted(Path(j.files[0]).name for j in ctx.jobs.all()) == ["सौर ऊर्जा (2).md", "सौर ऊर्जा.md"]
    assert ctx.brain.asked[0][1] == "hi" and "in Hindi" in ctx.brain.asked[0][0][0]["content"]
    assert (writer.folder() / "सौर ऊर्जा.md").read_text(encoding="utf-8").startswith("# सौर ऊर्जा")


async def test_an_almost_empty_answer_is_a_failed_task_not_an_empty_file(ctx):
    ctx.brain = FakeBrain("Sorry, I can't.")
    await writer.write_document(ctx, "tea")
    [job] = ctx.jobs.all()
    await finish(job)
    assert job.status == "failed" and "almost empty" in job.detail
    assert not writer.folder().exists() or not any(writer.folder().iterdir())


async def test_it_needs_an_ai_and_a_topic(ctx):
    ctx.brain = None
    with pytest.raises(Problem):
        await writer.write_document(ctx, "tea")
    ctx.brain = FakeBrain(REPORT)
    with pytest.raises(Problem):
        await writer.write_document(ctx, "  .  ")
    assert ctx.jobs.all() == []
