"""What has been said and done lately, so "and tomorrow?" and "now close it" make sense. Kept in memory only."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Callable

from tools.base import Call


@dataclass
class Step:
    """Tools that were used together, and what came back."""
    calls: list[Call]
    said: str = ""                                                          # what the AI said along with them
    results: dict[str, tuple[str, str]] = field(default_factory=dict)       # by call id: (everything, the short version)
    private: bool = False                                                   # your mail is in there


@dataclass
class _Turn:
    said: str
    steps: list[Step] = field(default_factory=list)
    answer: str | None = None
    before: str = ""      # what Jarvis had said of its own accord just before, if that's what began the conversation

    def size(self) -> int:
        return len(self.said) + len(self.answer or "") + sum(len(short) + 60 for s in self.steps for _, short in s.results.values())


class Conversation:
    MAX_CHARS = 6000       # keeps a chatty session inside the free tokens-per-minute limit
    STEPS_FOR_TURNS = 3    # this many turns back, the AI still sees which tools were used

    def __init__(self, max_turns: int = 8, reset_after_s: float = 600, clock: Callable[[], float] = time.monotonic):
        self._max_turns, self._reset_after, self._clock = max_turns, reset_after_s, clock
        self._turns: list[_Turn] = []
        self._last = clock()
        self._count = 0
        self._opened = ""     # Jarvis began, and you haven't said anything yet

    @classmethod
    def from_config(cls, cfg) -> "Conversation":
        return cls(int(cfg.get("assistant.max_history_turns", 8)),
                   float(cfg.get("assistant.history_reset_min", 10)) * 60)

    def you_said(self, text: str) -> None:
        if self._clock() - self._last > self._reset_after:
            self._turns.clear()
            self._opened = ""
        self._last = self._clock()
        self._turns.append(_Turn(text, before=self._opened))
        self._opened = ""
        del self._turns[:-self._max_turns - 1]
        while len(self._turns) > 1 and sum(t.size() for t in self._turns) > self.MAX_CHARS:
            del self._turns[0]

    def elsewhere(self, said: str, answer: str, device: str) -> None:
        """A turn on another of your devices a moment ago, so "and tomorrow?" makes sense here too."""
        if said.strip():
            self.you_said(f"[Said on their {device} a moment ago.]\n\n{said}")
            self.jarvis_said(answer)

    def used(self, calls: list[Call], said: str = "") -> Step:
        """Tools are about to be used. Fill in the results of the Step this returns."""
        for call in calls:
            self._count += 1
            call.id = call.id or f"call_{self._count}"
        step = Step(calls, said)
        self._turns[-1].steps.append(step)
        return step

    def jarvis_said(self, text: str, interrupted: bool = False) -> None:
        """After an interruption, pass only the part that was actually heard."""
        self._last = self._clock()
        if self._turns:
            self._turns[-1].answer = (f"{text} —" if interrupted else text) if text else None

    def jarvis_added(self, text: str) -> None:
        """Said later on its own, such as that a recording has been listened to."""
        self._last = self._clock()
        if self._turns:
            self._turns[-1].answer = f"{self._turns[-1].answer or ''}\n{text}".strip()
        else:
            self._opened = text

    @property
    def ended_with_a_question(self) -> bool:
        return ((self._turns[-1].answer or "") if self._turns else self._opened).rstrip().endswith("?")

    def forget_everything(self) -> None:
        """Someone else may be talking from here on."""
        self._turns.clear()
        self._opened = ""

    def forget_last(self) -> None:
        """The last thing heard wasn't meant for Jarvis."""
        if self._turns:
            self._turns.pop()

    @property
    def private(self) -> bool:
        """Is something as private as your mail still part of this? It stays so until that has dropped out of the memory."""
        return any(step.private for turn in self._turns for step in turn.steps)

    def tools_used_lately(self) -> set[str]:
        """The tools that messages() still mentions. The AI needs to have those: it may want to use them again."""
        return {c.name for t in self._turns[-self.STEPS_FOR_TURNS:] for s in t.steps for c in s.calls}

    def messages(self, system: str, situation: str = "") -> list[dict]:
        """`situation` is true right now only, such as the time, so it goes with the latest message."""
        out = [{"role": "system", "content": system}]
        for back, turn in zip(range(len(self._turns) - 1, -1, -1), self._turns):
            notes = [f'Just before this, you said to them of your own accord: "{turn.before}"'] * bool(turn.before) + [situation] * bool(situation and not back)
            out.append({"role": "user", "content": f"[{' '.join(notes)}]\n\n{turn.said}" if notes else turn.said})
            # Without the tool calls, the AI would see itself answering "Opened Notepad." and learn to just say so.
            steps = turn.steps if back < self.STEPS_FOR_TURNS else []
            for step in steps:
                out.append({"role": "assistant", **({"content": step.said} if step.said else {}), "tool_calls": [
                    {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.args or {}, ensure_ascii=False)},
                     **({"extra_content": c.extra} if c.extra else {})} for c in step.calls]})
                for c in step.calls:   # every call needs an answer, even if it was interrupted
                    everything, short = step.results.get(c.id, ("It was interrupted.",) * 2)
                    out.append({"role": "tool", "tool_call_id": c.id, "content": (short if back else everything) or "Done."})
            if turn.answer or (steps and back):
                out.append({"role": "assistant", "content": turn.answer or "(interrupted)"})
        return out
