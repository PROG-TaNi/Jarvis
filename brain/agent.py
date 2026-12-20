"""From your words to actions and an answer.

Simple commands are understood right here. Everything else goes to the AI, which can use the tools, look at
what came back, and use more of them. What it may do is decided by core/gate.py, never by the AI.
"""
from __future__ import annotations

import logging
import re
from contextlib import aclosing
from typing import AsyncIterator

from brain import intents, toolbox
from brain.persona import SILENT, situation, system_prompt
from brain.router import BrainDown
from core.friend import Suggestions
from tools.base import TOOLS, Call, Result
from tts.feeling import untag

log = logging.getLogger("jarvis.brain")

_WRITING = re.compile(r"""\b(write|writing|poem|letter|essay|story|draft|article|code|script|create|make|translate|rewrite|paragraphs?|list
    |application|notes?|likh\w*|bana\w*|kavita|kahani|chitth?i)\b|लिख|बना|कविता|कहानी|चिट्ठी|पत्र|निबंध|अनुवाद""", re.I | re.X)
_WRITING_TOKENS = 2500


class NotForMe(Exception):
    """What was heard wasn't said to Jarvis."""


# These are only instant if you said Jarvis's name: the open microphone could have picked up a film.
_ONLY_IF_SURE = frozenset(("power", "look", "take_photo", "learn_face", "camera_feature", "look_up"))


class Agent:
    STEPS = 6   # AI requests per turn, so a confused AI can't go on for ever

    def __init__(self, cfg, brain, gate, chat):
        self._cfg, self._brain, self._gate, self._chat = cfg, brain, gate, chat
        self._ideas = Suggestions(cfg)

    async def reply(self, text: str, language: str = "en", uncertain: bool = False) -> AsyncIterator[str]:
        """Do what was asked, and yield the words to say. A line break ends a part that can be spoken on its own.

        Raises BrainDown if no AI could help, and NotForMe if this wasn't meant for Jarvis.
        """
        await self._gate.new_turn(text)
        self._gate.context.outside = self._chat.private   # strangers' words from your mail are still in the conversation
        calls = intents.match(text, self._gate.context)
        if calls and not (uncertain and any(c.name in _ONLY_IF_SURE for c in calls)):
            work = self._at_once(calls, language == "hi")
        else:
            work = self._think(text, language, uncertain, [] if uncertain else intents.first_look(text, self._gate.context))
        async with aclosing(work) as pieces:
            async for piece in pieces:
                yield piece

    async def _at_once(self, calls: list[Call], hindi: bool) -> AsyncIterator[str]:
        step, told = self._chat.used(calls), ""
        yield "\n"
        for call in calls:
            r = await self._gate.run(call, by="you")
            step.results[call.id] = _for_ai(r, "")
            told += f"{_line(r, hindi)}\n"
            yield f"{_line(r, hindi)}\n"
            if not r.ok:
                break
        self._chat.jarvis_said(told.strip())

    async def _think(self, text: str, language: str, uncertain: bool, first: list[Call] = ()) -> AsyncIterator[str]:
        """`first`: what is sure to be needed for the answer, so it's done before the AI is asked."""
        hindi = language == "hi"
        if first:
            step = self._chat.used(first)
            yield "\n"
            for call in first:
                r = await self._gate.run(call, by="you")
                step.results[call.id] = _for_ai(r, "")
                step.private |= r.private
                if not r.ok:
                    yield f"{_line(r, hindi)}\n"
                    self._chat.jarvis_said(_line(r, hindi).strip())
                    return
        groups = toolbox.groups_for(text) | toolbox.groups_of(self._chat.tools_used_lately())
        system, around = system_prompt(self._cfg, self._gate.context.notebook.contents()), situation(uncertain=uncertain, language=language, idea=not uncertain and not first and self._ideas.now())
        did: list[Call] = list(first)
        told = ""   # ready-made lines that you have heard this turn
        for n in range(self.STEPS):
            said, calls, undecided = "", [], uncertain and n == 0
            request = self._brain.reply(self._chat.messages(system, around), language, toolbox.schemas(groups), only_talk=n == self.STEPS - 1,
                                        max_tokens=_WRITING_TOKENS if _WRITING.search(text) else None, may_be_empty=bool(told))
            try:
                async with aclosing(request) as pieces:
                    async for piece in pieces:
                        if isinstance(piece, Call):
                            calls.append(piece)
                            continue
                        said += piece
                        if undecided:   # was this meant for Jarvis? If not, the answer is just the word [silent]
                            start = said.lstrip().lower()
                            if start.startswith(SILENT) or SILENT.startswith(start):
                                continue
                            undecided, piece = False, said
                        yield piece
            except BrainDown as e:
                if not told:
                    raise
                log.warning("the AI couldn't finish its answer (%s), but the work was done", e.why)
                break
            if undecided and (said or not calls):
                raise NotForMe
            said = said.replace(SILENT, "").strip()
            if not calls:
                told = f"{told}{said}"
                break
            yield "\n"
            for call in calls:   # how it feels belongs into what it says, not into your mail
                call.args = call.args and {k: untag(v) if isinstance(v, str) else v for k, v in call.args.items()}
            said = said if untag(said) else ""
            step, fine, finished, asks = self._chat.used(calls, said), True, not said, False
            for call in calls:
                if not fine:   # don't type into the wrong window because the right one didn't open
                    step.results[call.id] = ("Skipped, because the one before it didn't work.",) * 2
                    continue
                if call.name == toolbox.MORE["function"]["name"]:
                    groups |= {g for g in [(call.args or {}).get("group")] if g in toolbox.GROUPS}
                    step.results[call.id] = ("You have them now.",) * 2
                    finished = False
                    continue
                if _again(call, did):
                    step.results[call.id] = ("This was already done a moment ago.",) * 2
                    continue
                r, line = await self._gate.run(call), ""
                if r.end or r.asks or r.ok and not said and TOOLS[call.name].final:
                    line = _line(r, hindi)
                step.results[call.id] = _for_ai(r, line)
                step.private |= r.private
                if line:
                    told += f"{line}\n"
                    yield f"{line}\n"
                if r.end:
                    self._chat.jarvis_said(told.strip())
                    return
                if r.ok:
                    did.append(call)
                fine, finished, asks = r.ok, finished and bool(line), asks or r.asks
            if asks:   # the answer is yours, not the AI's
                break
            if fine and finished and toolbox.done(did) >= toolbox.parts(text, did):
                break   # everything has been done and said, so there's no need to ask the AI again
        self._chat.jarvis_said(told.strip())


def _line(r: Result, hindi: bool) -> str:
    return r.say[hindi] if r.say else r.data


def _for_ai(r: Result, line: str) -> tuple[str, str]:
    """A tool's result as the AI gets to see it: (now, in later turns)."""
    everything = r.data or (r.say[0] if r.say else "Done.")
    later = everything[:1500] if r.keep else (r.say[0] if r.say else everything[:150] + (" ..." if len(everything) > 150 else ""))
    return everything + (f"\n(The user has been told: \"{line}\")" if line else ""), later


def _again(call: Call, did: list[Call]) -> bool:
    """The AI sometimes repeats a call. "Louder" twice would be too loud."""
    t = TOOLS.get(call.name)
    return bool(t and t.acts) and any(c.name == call.name and c.args == call.args for c in did)
