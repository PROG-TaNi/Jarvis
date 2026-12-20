"""Small Windows notifications. They make no sound: Jarvis does the talking."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Callable

log = logging.getLogger("jarvis.notify")


class Notifier:
    def __init__(self, enabled: bool = True):
        self._enabled = enabled
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="notify")   # Windows can take its time
        self._toaster = None

    def load(self) -> None:
        """Loading this takes about a second, so it's done ahead of time, in the background."""
        self._do(self._prepare)

    def show(self, text: str) -> None:
        self._do(lambda: self._pop_up(text))

    def ask(self, question: str, on_answer: Callable[[bool], None]) -> Callable[[], None]:
        """Show a question with Yes and No buttons. `on_answer` is called from another thread.
        Returns a function that takes the question away again."""
        toast = self._do(lambda: self._pop_up(question, on_answer))
        return lambda: self._do(lambda: self._take_away(toast.result())) and None

    def _do(self, work: Callable):
        def run():
            if not self._enabled:
                return None
            try:
                return work()
            except Exception as e:  # noqa: BLE001  (a missing notification is no reason to stop)
                log.warning("notification failed: %s: %s", type(e).__name__, e)
                return None
        return self._thread.submit(run)

    def _prepare(self) -> None:
        if self._toaster is None:
            from windows_toasts import InteractableWindowsToaster

            self._toaster = InteractableWindowsToaster("Jarvis")

    def _pop_up(self, text: str, on_answer: Callable[[bool], None] | None = None):
        from windows_toasts import Toast, ToastAudio, ToastButton, ToastScenario

        self._prepare()
        toast = Toast(["Jarvis", text], audio=ToastAudio(silent=True), expiration_time=datetime.now() + timedelta(minutes=2 if on_answer else 60))
        if on_answer:
            toast.scenario = ToastScenario.Reminder   # stays on the screen until it's answered or taken away
            toast.AddAction(ToastButton("Yes", "yes"))
            toast.AddAction(ToastButton("No", "no"))
            toast.on_activated = lambda e: on_answer(e.arguments == "yes") if e.arguments in ("yes", "no") else None
        self._toaster.show_toast(toast)
        return toast

    def _take_away(self, toast) -> None:
        if toast is not None:
            self._toaster.remove_toast(toast)


class NoNotifier:
    """Stands in for notifications in --text mode and in the tests."""

    def load(self) -> None: ...

    def show(self, text: str) -> None: ...

    def ask(self, question: str, on_answer) -> Callable[[], None]:
        return lambda: None
