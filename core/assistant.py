"""The conversation: wake up, listen, understand, think and act, speak, then keep listening for a moment.

Everything here runs on one event loop. The ears, the voice, the actions and the kill switch
have their own threads and talk to it through post().
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from contextlib import aclosing
from dataclasses import dataclass
from typing import Awaitable, Callable

from audio.ears import SpeechStarted, Wake
from audio.vad import Draft, Timeout, Utterance
from brain.agent import Agent, NotForMe
from brain.conversation import Conversation
from brain.persona import SILENT
from brain.router import BrainDown
from core.gate import Gate
from core.lines import line
from core.logging_setup import log_action
from stt.phrases import dictation_command, is_hinglish, is_made_up, is_stop, normalise, split_name, yes_or_no
from stt.transcriber import CannotHear
from tools import win
from tools.base import Both, Call
from tools.context import Context
from tts import feeling
from tts.text import SentenceStream, language_of
from ui.notify import NoNotifier

log = logging.getLogger("jarvis.assistant")

_ECHO_S = 0.25        # let the room go quiet before listening again, so Jarvis doesn't hear itself
_DICTATION_S = 60     # this much silence ends dictation


@dataclass
class Killed:
    """The kill switch was pressed."""


@dataclass
class Quit:
    """Shut down."""


@dataclass
class Typed:
    """A request typed in the app."""
    text: str


@dataclass
class FromPhone:
    """A request from a paired phone. It is answered there: the laptop stays silent."""
    text: str
    device: str
    said: Callable[[str, str], None]
    ask: Callable[[str], Awaitable[bool]]
    done: asyncio.Future
    language: str = ""


class _Relay:
    """Takes the place of the voice while a phone is being answered: the words go to the phone."""

    first_sound_at = None
    stopped = False

    def __init__(self, said: Callable[[str, str], None]):
        self._said, self.heard, self.language = said, "", "en"

    def say(self, text: str, feels: str = "") -> None:
        self.heard = f"{self.heard} {text}".strip()
        try:
            self._said(text, feels)
        except Exception:  # noqa: BLE001  (the line to the phone is not a reason to stop working)
            log.exception("the phone couldn't be told")

    async def finished(self) -> None:
        return None


@dataclass
class Timing:
    """Where the time went between your last word and Jarvis's first. All in perf_counter seconds."""
    stopped: float | None = None       # you stopped talking
    sure: float | None = None          # Jarvis was sure you had finished
    understood: float | None = None    # your words as text
    first_word: float | None = None    # the AI's first word, or the first action that was finished
    first_sound: float | None = None   # Jarvis's first sound

    def stages(self) -> dict[str, float]:
        marks = [("wait", self.sure), ("hear", self.understood), ("think", self.first_word), ("speak", self.first_sound)]
        out, last = {}, self.stopped
        for name, at in marks:
            if at is not None and last is not None:
                out[name] = max(at - last, 0.0)
            last = at if at is not None else last
        return out

    @property
    def total(self) -> float | None:
        return self.first_sound - self.stopped if self.first_sound and self.stopped else None

    def __str__(self) -> str:
        parts = " + ".join(f"{name} {s:.2f}" for name, s in self.stages().items())
        return f"{self.total:.2f} s to start answering ({parts})" if self.total else parts


class Console:
    """What you see in the window. Nothing here is written to disk."""

    def __init__(self):
        self._answering = False
        self._gap = " "

    def _print(self, text: str = "", end: str = "\n") -> None:
        if self._answering and end == "\n":
            print(flush=True)
            self._answering = False
        print(text, end=end, flush=True)

    def you(self, text: str) -> None:
        self._print(f"\n   You: {text}")

    def jarvis(self, text: str, feels: str = "") -> None:
        self._print(f"{self._gap}{text}" if self._answering else f"Jarvis: {text}", end="")
        self._answering, self._gap = True, "" if text.endswith("—") else " "

    def note(self, text: str) -> None:
        self._print(f"        ({text})")

    def end_answer(self) -> None:
        if self._answering:
            self._answering = False
            print(flush=True)

    # The app (core/hub.py) also wants to know about these; the window doesn't.
    def request_started(self, text: str) -> None: ...

    def request_ended(self, outcome: str) -> None: ...

    def asking(self, question: str, seconds: float) -> None: ...

    def asked(self) -> None: ...


class Assistant:
    def __init__(self, cfg, *, mouth, brain, clients=None, transcriber=None, ears=None, booster=None, console=None, context=None,
                 notifier=None, typed: Callable[[], Awaitable[str | None]] | None = None):
        """`typed` gives the next line you type. It is only used in --text mode, where there are no ears."""
        self._cfg = cfg
        self._mouth, self._brain, self._clients = mouth, brain, clients
        self._transcriber, self.ears, self._booster = transcriber, ears, booster
        self._console, self._notifier, self._typed = console or Console(), notifier or NoNotifier(), typed
        self.chat = Conversation.from_config(cfg)
        self.context = context or Context(cfg)
        self.context.announce, self.context.meanwhile = self.announce, self.meanwhile
        self.context.can_listen = typed is None
        self.context.brain = brain
        brain.private = lambda: self.chat.private
        self.gate = Gate(self.context, self.confirm, tuple(cfg.get("safety.always_ask", ()) or ()))
        self._agent = Agent(cfg, brain, self.gate, self.chat)
        self._listen_s = float(cfg.get("assistant.listen_timeout_s", 6))
        self._follow_up_s = float(cfg.get("assistant.follow_up_seconds", 5))
        self._answer_s = float(cfg.get("safety.answer_timeout_s", 10))
        self._inbox: asyncio.Queue = asyncio.Queue()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._turn: asyncio.Task | None = None
        self._speech = None                                # the answer that is being spoken
        self._question: asyncio.Future | None = None       # a question that is waiting for your yes or no
        self._reply_to_question: asyncio.Task | None = None
        self._dictated: asyncio.Queue | None = None        # what you said while dictating, waiting to be typed
        self._early: tuple[tuple[int, int], asyncio.Task] | None = None
        self._background: set[asyncio.Task] = set()
        self._unasked = asyncio.Lock()                     # things Jarvis says unasked come one after the other
        self._spoke = False                                # has this answer begun?
        self._was_locked = False
        self._interrupting = False
        self._language = "en"
        self._relay: _Relay | None = None                  # a phone is being answered
        self._phone_ask: Callable[[str], Awaitable[bool]] | None = None
        self.on_turn: Callable[[str, str, str], None] = lambda said, answer, device: None   # for the phones: a turn ended
        self.stage = ""   # "hearing" while your words are turned into text, "thinking" while the answer is worked out
        self.timings: deque[Timing] = deque(maxlen=200)

    # --- from other threads -----------------------------------------------------

    def post(self, event) -> None:
        """Hand over an event. Being told to stop takes effect right here, before the event loop hears of it."""
        if isinstance(event, Killed):
            win.halt.set()
            if self.context.eyes:
                self.context.eyes.stop()   # hand control
        if isinstance(event, (Wake, Killed)):
            self._mouth.stop()
        if isinstance(event, Wake):
            if not self._asking:   # "Hey Jarvis, yes" must not stop the very thing you are saying yes to
                self.gate.interrupt()
            if self._booster:
                self._booster.on()
            self._mouth.chime()
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._inbox.put_nowait, event)

    def request(self, text: str) -> None:
        """Something typed in the app. It's answered aloud, like a spoken request."""
        self.post(Typed(text))

    def talk(self) -> None:
        """The app's microphone button: listen now, as if you had said "Hey Jarvis"."""
        if self.ears is not None:
            self.ears.listen(self._listen_s, "wake")
            self.post(Wake(time.perf_counter(), 1.0))

    async def do(self, call: Call):
        """Something you clicked in the app or in the menu by the clock, instead of saying it."""
        await self.gate.lift_stop()
        return await self.gate.run(call, by="you")

    async def from_phone(self, text: str, device: str, said: Callable[[str, str], None], ask: Callable[[str], Awaitable[bool]], language: str = "") -> str:
        """A request from a paired phone (core/cloud.py). `said` gets the answer piece by piece; `ask` puts a question on the phone."""
        done = asyncio.get_running_loop().create_future()
        self.post(FromPhone(text, device, said, ask, done, language))
        return await done

    def answer_question(self, yes: bool) -> None:
        """The app's Yes or No button."""
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._clicked, yes)

    # --- the loop -----------------------------------------------------------------

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        try:
            while not isinstance(event := await self._inbox.get(), Quit):
                try:
                    await self._handle(event)
                except Exception:  # noqa: BLE001  (whatever went wrong, keep listening)
                    log.exception("could not handle %r", type(event).__name__)
        finally:
            self.context.cancel_power()
            await self._cancel_turn()
            self.gate.close()

    async def _handle(self, event) -> None:
        if isinstance(event, Wake):
            self._drop_early()
            self.context.hold_power()
            if not self._asking:
                self._interrupting = await self._cancel_turn()
            self._console.note("interrupted, listening" if self._interrupting else "listening")
            log.info("woken (score %.2f%s)", event.score, ", interrupting" if self._interrupting else "")
            self._warm_up()
        elif isinstance(event, Draft):
            if self._dictated is None:   # every head start is a request, and dictation already makes many
                self._start_early(event)
        elif isinstance(event, (Utterance, Timeout)) and event.after == "dictation":
            if self._dictated is not None:
                if isinstance(event, Utterance):
                    self.ears.listen(_DICTATION_S, "dictation")   # at once, so nothing you say gets lost
                self._dictated.put_nowait(event)
        elif isinstance(event, Utterance):
            if self._asking:
                self._reply_to_question = asyncio.create_task(self._hear_answer(event))
            elif event.after != "answer":   # an answer that came after the question had gone
                await self._cancel_turn()
                self._turn = asyncio.create_task(self._guarded(self._take_turn(event)))
        elif isinstance(event, Timeout):
            if self._asking:
                self._answered(False)   # silence is not a yes
            elif event.after != "answer":
                self._rest()
        elif isinstance(event, Typed):
            await self._from_app(event.text)
        elif isinstance(event, FromPhone):
            self._drop_early()
            await self._cancel_turn()
            self._turn = asyncio.create_task(self._guarded(self._phone_turn(event)))
        elif isinstance(event, Killed):
            self._drop_early()
            if self._reply_to_question:
                self._reply_to_question.cancel()
            await self._cancel_turn()
            self.context.cancel_power()
            self.context.jobs.cancel()
            if self.ears:
                self.ears.rest()
            self._rest("stopped")
            log_action("kill_switch")
        elif not isinstance(event, SpeechStarted):
            log.warning("unexpected event %r", event)

    async def _cancel_turn(self) -> bool:
        """Abandon whatever Jarvis is thinking, doing or saying. Returns True if there was something to abandon."""
        turn, self._turn = self._turn, None
        if turn is None or turn.done():
            return False
        turn.cancel()
        await asyncio.wait([turn], timeout=2)
        return True

    async def _guarded(self, turn) -> None:
        try:
            await turn
        except Exception:  # noqa: BLE001  (one bad turn must not end the conversation)
            log.exception("this turn failed")
            await self._excuse("error")
            self._rest()

    def _rest(self, why: str = "") -> None:
        """Back to waiting for the wake word."""
        self._interrupting = False
        if self.ears is None:
            return self._console.note(why) if why else None
        self._console.note(f"{why}, waiting for \"Hey Jarvis\"" if why else "waiting for \"Hey Jarvis\"")
        if self._booster:
            self._booster.off()
        if self._transcriber and self._loop:
            self._loop.call_later(self._transcriber.TIDY_S, self._transcriber.tidy)

    def _warm_up(self) -> None:
        """Reopen cold connections while you are still talking."""
        if self._clients:
            for provider in {"groq", self._brain.first_provider} - {None}:
                self._in_background(self._clients.warm(provider))

    def _in_background(self, work) -> None:
        task = asyncio.create_task(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    # --- one turn -------------------------------------------------------------------

    async def _from_app(self, text: str) -> None:
        """A request typed in the app. While Jarvis is asking something, "yes" or "no" answers it."""
        if self._asking and (yes := yes_or_no(text)) is not None:
            self._console.you(text)
            return self._clicked(yes)
        self._drop_early()
        await self._cancel_turn()
        if self._booster:
            self._booster.on()   # as after "Hey Jarvis": on battery, Windows would slow a background program down
        if self.ears:
            self.ears.rest()   # it may have been waiting for a follow-up
        self._console.you(text)
        self._turn = asyncio.create_task(self._guarded(self._typed_turn(text)))

    async def _phone_turn(self, e: FromPhone) -> None:
        self._relay, self._phone_ask, self.context.remote = _Relay(e.said), e.ask, e.device
        self._console.you(f"({e.device}) {e.text}")
        answer = ""
        try:
            await self.answer(e.text, e.language or language_of(e.text), Timing(stopped=time.perf_counter()))
            answer = self._relay.heard
        finally:
            self._relay, self._phone_ask, self.context.remote = None, None, ""
            if not e.done.done():
                e.done.set_result(answer)

    async def _typed_turn(self, text: str) -> None:
        await self.answer(text, language_of(text), Timing(stopped=time.perf_counter()))
        if self.context.dictating and self.ears:
            await self._take_dictation()
        else:
            self._rest()

    async def typed(self, text: str) -> None:
        """One turn in --text mode."""
        self._turn = asyncio.create_task(self._guarded(self.answer(text, language_of(text), Timing(stopped=time.perf_counter()))))
        await asyncio.wait([self._turn])

    async def _take_turn(self, u: Utterance, heard=None) -> None:
        timing = Timing(stopped=u.speech_end, sure=u.decided_at)
        self.stage = "hearing"
        try:
            heard = heard or await self._hear(u)
        except CannotHear as e:
            if u.after != "follow_up":
                await self._excuse(e.why)
            return self._rest()
        timing.understood = time.perf_counter()
        named, text = split_name(heard.text, u.with_name)
        if is_made_up(text, u.voiced_ms, u.confidence):
            only_name = named and not normalise(text)
            if only_name:
                self._mouth.chime()
            if only_name or u.after == "wake":   # you may still be about to ask something
                self._console.note("listening")
                return self.ears.listen(self._listen_s, "again")
            return self._rest()
        if is_stop(text, self._interrupting):
            if self.context.cancel_power():   # "cancel", while a shutdown is counting down
                await self._tell(("Cancelled.", "रद्द कर दिया।"))
            return self._rest("okay")
        # Without Jarvis's name on it, it may be meant for someone else: the AI decides. That covers
        # follow-ups, and anything that merely sounded like "Hey Jarvis".
        uncertain = not named and (u.after == "follow_up" or u.with_name)
        if not uncertain:
            self._console.you(text)
        outcome = await self.answer(text, heard.language, timing, uncertain)
        self._interrupting = False
        if self.context.dictating:
            await self._take_dictation()
        elif outcome == "answered" and self._follow_up_s > 0:
            wait = max(self._follow_up_s, self._answer_s) if self.chat.ended_with_a_question else self._follow_up_s   # time to think
            self.ears.listen(wait, "follow_up", delay_s=_ECHO_S)
        else:
            self._rest("heard something, but not for me" if outcome == "not for me" else "")

    def _start_early(self, draft: Draft) -> None:
        """Transcribe during the pause. If you carry on talking, the result is simply dropped."""
        self._drop_early()
        task = asyncio.create_task(self._transcriber.quick(draft.audio))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        self._early = (draft.key, task)

    def _drop_early(self) -> None:
        if self._early:
            self._early[1].cancel()
            self._early = None

    async def _hear(self, u: Utterance):
        early, self._early = self._early, None
        if early and early[0] == u.key:
            try:
                return await early[1]
            except Exception as e:  # noqa: BLE001
                log.info("the head start failed (%s), transcribing normally", type(e).__name__)
        elif early:
            early[1].cancel()

        def on_slow(why: str) -> None:
            self._console.note("Groq can't transcribe right now, so this laptop does it; that takes a few seconds")
            if u.after != "dictation":
                self._mouth.begin().say(line("slow_offline" if why == "offline" else "slow", self._language))

        return await self._transcriber.transcribe(u.audio, on_slow)

    async def answer(self, text: str, language: str = "en", timing: Timing | None = None,
                     uncertain: bool = False) -> str:
        """Think, act and speak. Returns "answered", "failed", or "not for me" if you were talking to someone else."""
        self.stage = "thinking"
        self._console.request_started(text)
        outcome = "stopped"
        try:
            outcome = await self._answer(text, language, timing, uncertain)
            return outcome
        finally:
            self.stage = ""
            self._console.request_ended(outcome)

    async def _answer(self, text: str, language: str, timing: Timing | None, uncertain: bool) -> str:
        timing = timing or Timing()
        self._language = "hi" if language == "hi" or is_hinglish(text) else "en"
        if not self._relay and (locked := win.locked()) != self._was_locked:   # behind the lock screen, anybody could be asking what you talked about
            self._was_locked = locked
            self.chat.forget_everything()
        self.chat.you_said(f"[Said on their {self.context.remote}, away from the laptop: they can't see its screen or hear it. Answer for the phone.]\n\n{text}"
                           if self._relay else text)
        self._begin_speech()
        self._spoke = False
        sentences, reply, outcome, model = SentenceStream(), "", "answered", None
        undecided = uncertain   # was that meant for Jarvis?
        named = ""   # how the AI says it feels, like "[caring]"; without that, the words themselves tell
        self._brain.answered_by = None

        def speak(pieces: list[str]) -> None:
            nonlocal named
            for piece in pieces:
                piece, tag = feeling.take_tag(piece.replace(SILENT, ""))
                named = tag or named
                if piece := piece.strip():
                    self._spoke = True
                    feels = feeling.of(piece, named)
                    self._speech.say(piece, feels)
                    self._console.jarvis(piece, feels)

        try:
            try:
                async with aclosing(self._agent.reply(text, self._language, uncertain)) as pieces:
                    async for piece in pieces:
                        if undecided:
                            undecided = False
                            self._console.you(text)
                        if piece.strip():
                            timing.first_word = timing.first_word or time.perf_counter()
                        reply += piece
                        speak(sentences.feed(piece))
                speak(sentences.flush())
            except NotForMe:
                self.chat.forget_last()
                return "not for me"
            except BrainDown as e:
                outcome = "failed"
                if undecided:
                    self._console.you(text)
                speak(sentences.flush())
                await self._excuse(e.why, self._speech, e.wait_s)
            await self._speech.finished()
        except asyncio.CancelledError:
            self.chat.jarvis_said(self._speech.heard, interrupted=True)
            raise
        timing.first_sound = timing.first_sound or self._speech.first_sound_at
        self._report(timing, text, reply)
        return outcome

    def _begin_speech(self):
        self._speech = self._relay or self._mouth.begin()
        self._speech.language = self._language
        return self._speech

    def meanwhile(self, words: Both) -> None:
        """Say something while a tool is at work, unless the AI has just announced it in its own words."""
        if not self._spoke and self._speech is not None:
            self._spoke = True
            self._speech.say(words[self._language == "hi"])
            self._console.jarvis(words[self._language == "hi"])

    async def _tell(self, words: Both, chime: bool = False, feels: str = "") -> None:
        """Say a ready-made line, outside of an answer."""
        speech = self._begin_speech()
        if chime:
            self._mouth.chime()
        speech.say(words[self._language == "hi"], feels)
        self._console.jarvis(words[self._language == "hi"], feels)
        self._console.end_answer()
        await speech.finished()

    async def _excuse(self, why: str, speech=None, wait_s: float | None = None) -> None:
        """Say what went wrong, without the AI."""
        speech = speech or self._begin_speech()
        words = line(why, self._language, wait_s)
        speech.say(words)
        self._console.jarvis(words)
        self._console.end_answer()
        await speech.finished()

    def _report(self, timing: Timing, text: str, reply: str) -> None:
        self._console.end_answer()
        model = self._brain.answered_by
        if timing.stages():
            self.timings.append(timing)
            self._console.note(f"{timing}, {model.id if model else 'no AI needed'}")
        log.info("answered by %s: %s", model.key if model else "Jarvis itself", timing)
        log_action("answered", model=model.key if model else None, **({"seconds": round(timing.total, 2)} if timing.total else {}))
        if not self.chat.private:   # your mail never goes to the phones this way
            try:
                self.on_turn(text, feeling.take_tag(reply)[0].strip(), self.context.remote)
            except Exception:  # noqa: BLE001
                log.exception("the turn couldn't be shared")
        if self._cfg.get("privacy.log_transcripts", False):
            log.info("you: %s | jarvis: %s", text, feeling.take_tag(reply)[0])

    # --- asking before doing something ------------------------------------------------

    @property
    def _asking(self) -> bool:
        return self._question is not None and not self._question.done()

    async def confirm(self, words: Both) -> bool:
        """Ask out loud, in the window and in a notification. Only a clear yes counts; silence means no."""
        question = words[self._language == "hi"]
        if self._phone_ask:   # asked from the phone: the question goes there, and silence still means no
            self._console.asking(question, 120)
            try:
                return await self._phone_ask(question)
            finally:
                self._console.asked()
        take_away = self._notifier.ask(question, lambda yes: self._loop and self._loop.call_soon_threadsafe(self._clicked, yes))
        try:
            for attempt in (question, line("yes_or_no", self._language)):
                self._console.asking(attempt, self._answer_s)
                answer = await (self._ask_typed(attempt) if self._typed else self._ask_aloud(attempt))
                if answer is not None:
                    return answer
            return False
        finally:
            take_away()
            self._console.asked()
            self._question = None
            if not self._typed and self._speech.stopped:
                self._begin_speech()   # you said "Hey Jarvis", which silenced it, but the answer goes on

    async def _ask_aloud(self, question: str) -> bool | None:
        """True, False, or None if your answer wasn't clear."""
        self._question = asyncio.get_running_loop().create_future()
        if self._speech.stopped:
            self._begin_speech()
        self._speech.say(question, "calm")
        self._console.jarvis(question, "calm")
        self._console.note("say yes or no")
        await asyncio.wait([self._question, talking := asyncio.ensure_future(self._speech.finished())], return_when=asyncio.FIRST_COMPLETED)
        talking.cancel()
        if self._asking and not self._speech.stopped:   # stopped = you said "Hey Jarvis", so the ears are already listening
            self.ears.listen(self._answer_s, "answer", delay_s=_ECHO_S)
        return await self._question

    async def _ask_typed(self, question: str) -> bool | None:
        self._speech.say(question)
        self._console.jarvis(f"{question} (yes/no) ")
        self._console.end_answer()
        return yes_or_no(await self._typed() or "no")

    def _answered(self, answer: bool | None) -> None:
        if self._asking:
            self._question.set_result(answer)

    def _clicked(self, yes: bool) -> None:
        """A button of the notification."""
        if self._asking:
            self._mouth.stop()
            if self.ears:
                self.ears.rest()
            self._answered(yes)

    async def _hear_answer(self, u: Utterance) -> None:
        try:
            heard = await self._hear(u)
        except CannotHear:
            return self._answered(False)
        named, text = split_name(heard.text, u.with_name)
        answer = yes_or_no(text)
        # One faint word could be anything, so it doesn't count as a yes.
        if answer and is_made_up(text, u.voiced_ms, u.confidence):
            answer = None
        if answer is None and normalise(text) and (named or u.after == "wake") and not is_made_up(text, u.voiced_ms, u.confidence):
            # You've moved on to something else. That's a no, and the next request.
            await self._cancel_turn()
            self._turn = asyncio.create_task(self._guarded(self._take_turn(u, heard)))
            return
        if self._asking and normalise(text):
            self._console.you(text)
        self._answered(answer)

    # --- things Jarvis says unasked ------------------------------------------------------

    def announce(self, words: Both) -> None:
        """For example that a timer has ended. Waits until nobody is talking."""
        self._in_background(self._announce(words))

    def greet(self, words: Both) -> bool:
        """Say something that only fits this very moment. If someone is talking already, it's left out. Returns whether it's said."""
        if self._busy or self.context.dictating or self._unasked.locked():
            return False
        self._in_background(self._say_unasked(words))
        return True

    def chat_up(self, words: Both, feels: str = "") -> bool:
        """Start a conversation, as a friend would, and listen for what you say to it. Left out if it's a bad moment. Returns whether it's said."""
        if self._busy or self._asking or self.context.dictating or self._unasked.locked():
            return False
        self._in_background(self._chat_up(words, feels))
        return True

    @property
    def speaks_hindi(self) -> bool:
        return self._language == "hi"

    async def _chat_up(self, words: Both, feels: str) -> None:
        await self._say_unasked(words, feels=feels)
        self.chat.jarvis_added(words[self.speaks_hindi])
        if self.ears and self._follow_up_s > 0 and not self._busy:
            if self._booster:
                self._booster.on()
            self.ears.listen(max(self._follow_up_s, self._answer_s) if self.chat.ended_with_a_question else self._follow_up_s, "follow_up", delay_s=_ECHO_S)

    async def _announce(self, words: Both) -> None:
        self._notifier.show(words[self._language == "hi"])
        await self._say_unasked(words, chime=True)
        self.chat.jarvis_added(words[self._language == "hi"])   # so "tell me more about that" makes sense

    async def _say_unasked(self, words: Both, chime: bool = False, feels: str = "") -> None:
        async with self._unasked:
            while self._busy:
                await asyncio.sleep(0.2)
            if self._booster:
                self._booster.on()
            await self._tell(words, chime, feels)
            if self._booster and self.ears and not self._busy:
                self._booster.off()

    @property
    def _busy(self) -> bool:
        return bool(self._turn and not self._turn.done() or self.ears and self.ears.listening)

    # --- dictation ---------------------------------------------------------------------------

    async def _take_dictation(self) -> None:
        """Type what you say into the window in front, until you say "stop dictation"."""
        self._dictated, typed, rest = asyncio.Queue(), [], None
        self._console.note("dictation: everything you say is typed. \"Stop dictation\" ends it")
        self.ears.listen(_DICTATION_S, "dictation", delay_s=_ECHO_S)
        try:
            while self.context.dictating:
                u = await self._dictated.get()
                if isinstance(u, Timeout):
                    break
                try:
                    heard = await self._hear(u)
                except CannotHear as e:
                    await self._excuse(e.why)
                    break
                named, text = split_name(heard.text)
                command = dictation_command(text)
                if command == "stop" or named and normalise(heard.text).startswith(("hey", "हे", "ok", "ओके")):
                    rest = text if command is None else None
                    break
                if is_made_up(heard.text, u.voiced_ms, u.confidence):
                    continue
                if command == "take back":
                    if typed:
                        await self.gate.run(Call("take_back", {"characters": len(typed.pop())}), by="you")
                    continue
                new = {"line": "\n", "paragraph": "\n\n"}.get(command or "") or \
                    (" " if typed and not typed[-1].endswith("\n") else "") + heard.text.strip()
                result = await self.gate.run(Call("take_down", {"text": new}), by="you")
                if not result.ok:
                    await self._tell(result.say)
                    break
                typed.append(new)
        finally:
            self._dictated, self.context.dictating = None, False
        self.ears.rest()
        if rest:
            self._console.you(rest)
            await self.answer(rest, language_of(rest))
        else:
            await self._tell(("Dictation is off.", "डिक्टेशन बंद।"))
        self._rest()
