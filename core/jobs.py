"""Work that carries on after Jarvis has answered, such as writing a long document.

Each job shows up in the app as a task, with what it is doing and how far along it is. The kill switch
stops them too.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from tools.base import Problem

log = logging.getLogger("jarvis.jobs")


@dataclass
class Job:
    id: str
    kind: str                        # "document" or "recording"; later also "email"
    title: str
    status: str = "running"          # running, done, failed, stopped
    detail: str = ""                 # what it is doing now, or how it ended
    progress: float | None = None    # 0 to 1; None = can't tell
    files: list[str] = field(default_factory=list)
    started: float = field(default_factory=time.time)
    ended: float | None = None
    request: str | None = None       # the request (task) it belongs to
    _task: asyncio.Task | None = field(default=None, repr=False)

    @property
    def running(self) -> bool:
        return self.status == "running"


class Jobs:
    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._ids = itertools.count(1)
        self.listeners: list[Callable[[Job], None]] = []
        self.request: str | None = None   # set while a request is being handled, so a job can be linked to it

    def start(self, kind: str, title: str, work: Callable[[Job], Awaitable[None]]) -> Job:
        """Begin a job. Must be called from the event loop."""
        job = Job(f"job{next(self._ids)}", kind, title, request=self.request)
        self._jobs[job.id] = job
        job._task = asyncio.get_running_loop().create_task(self._run(job, work), name=f"job {job.id}")
        self._changed(job)
        return job

    async def _run(self, job: Job, work: Callable[[Job], Awaitable[None]]) -> None:
        try:
            await work(job)
            job.status = "done"
        except asyncio.CancelledError:
            job.status, job.detail = "stopped", "Stopped."
        except Problem as e:
            job.status, job.detail = "failed", e.words[0]
        except Exception:  # noqa: BLE001  (a broken job must not take Jarvis with it)
            log.exception("job %s failed", job.id)
            job.status, job.detail = "failed", "Something went wrong."
        finally:
            job.ended = time.time()
            self._changed(job)

    def update(self, job: Job, **changes) -> None:
        for k, v in changes.items():
            setattr(job, k, v)
        self._changed(job)

    def cancel(self, job_id: str | None = None) -> list[Job]:
        """Stop one running job, or all of them."""
        gone = [j for j in self._jobs.values() if j.running and (job_id is None or j.id == job_id)]
        for j in gone:
            if j._task:
                j._task.cancel()
        return gone

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def running(self) -> list[Job]:
        return [j for j in self._jobs.values() if j.running]

    def all(self) -> list[Job]:
        return list(self._jobs.values())

    def _changed(self, job: Job) -> None:
        for listener in self.listeners:
            try:
                listener(job)
            except Exception:  # noqa: BLE001
                log.exception("a job listener failed")
