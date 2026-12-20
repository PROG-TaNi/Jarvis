"""Background jobs (e.g. writing a document): they run while you carry on, and report every change."""
import asyncio

from core.jobs import Jobs
from tools.base import Problem


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


async def test_a_job_runs_in_the_background_and_reports_each_change():
    jobs = Jobs()
    seen = []
    jobs.listeners.append(lambda j: seen.append((j.status, j.detail, j.progress)))

    async def work(job):
        jobs.update(job, detail="half way", progress=0.5)

    job = jobs.start("document", "Tea", work)
    assert job.running and jobs.running() == [job] and jobs.get(job.id) is job
    await settle()
    assert job.status == "done" and job.ended and jobs.running() == []
    assert seen == [("running", "", None), ("running", "half way", 0.5), ("done", "half way", 0.5)]


async def test_a_job_can_be_stopped():
    jobs = Jobs()

    async def work(job):
        await asyncio.sleep(30)

    a, b = jobs.start("document", "A", work), jobs.start("document", "B", work)
    await settle()
    assert jobs.cancel(a.id) == [a]
    await settle()
    assert (a.status, a.detail) == ("stopped", "Stopped.") and b.running
    assert jobs.cancel() == [b]
    await settle()
    assert b.status == "stopped" and jobs.cancel() == []


async def test_a_problem_is_told_in_plain_words_and_a_crash_does_not_spread():
    jobs = Jobs()

    async def problem(job):
        raise Problem("the AI is busy, try again in a minute", "AI अभी व्यस्त है")

    async def crash(job):
        raise RuntimeError("a bug")

    a, b = jobs.start("document", "A", problem), jobs.start("document", "B", crash)
    await settle()
    assert (a.status, a.detail) == ("failed", "The AI is busy, try again in a minute.")
    assert (b.status, b.detail) == ("failed", "Something went wrong.")


async def test_a_job_belongs_to_the_request_it_was_started_in_and_a_broken_listener_is_harmless():
    jobs = Jobs()
    jobs.listeners.append(lambda j: 1 / 0)

    async def work(job):
        pass

    jobs.request = "t1"
    job = jobs.start("document", "Tea", work)
    await settle()
    assert job.request == "t1" and job.status == "done"
