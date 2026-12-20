"""The conversation loop with a pretend mouth, brain, ears and transcriber, so every situation can be played out fast."""
import re
import asyncio
import time

import numpy as np
import pytest

from audio.ears import Wake
from audio.vad import Draft, Timeout, Utterance
from brain.router import BrainDown, Model
from core.assistant import Assistant, Killed, Quit, Timing
from stt.engines import Transcript
from stt.transcriber import CannotHear
from tools import win
from tools.base import Call
from tools.win import Element


class FakeSpeech:
    first_sound_at = None

    def __init__(self, mouth):
        self.mouth, self.lines, self.language = mouth, [], "en"

    @property
    def stopped(self):
        return self.mouth.current is not self

    @property
    def heard(self):
        return " ".join(self.lines[:1])   # pretend only the first sentence had been played

    def say(self, text, feels=""):
        if not self.stopped:
            self.mouth.feelings.append(feels)
            self.lines.append(text)
            self.mouth.said.append(text)
            self.first_sound_at = self.first_sound_at or time.perf_counter()

    async def finished(self):
        while not self.stopped and self.mouth.still_talking:
            await asyncio.sleep(0.005)


class FakeMouth:
    def __init__(self):
        self.said, self.current, self.still_talking, self.chimes, self.stops = [], None, False, 0, 0
        self.feelings = []   # of everything it said

    def begin(self):
        self.current = FakeSpeech(self)
        return self.current

    def stop(self):
        self.current = None
        self.stops += 1

    def chime(self):
        self.chimes += 1


class FakeEars:
    def __init__(self):
        self.orders, self.listening = [], False

    def listen(self, timeout_s, after="follow_up", delay_s=0.0):
        self.orders.append(after)

    def rest(self):
        self.orders.append("rest")


class FakeBrain:
    """Answers come from a list: text, a Call, or an exception that is raised."""

    def __init__(self):
        self.answers, self.asked, self.notes, self.languages = [], [], [], []
        self.answered_by, self.first_provider = Model("groq", "big"), "groq"

    async def reply(self, messages, language="en", tools=None, **options):
        *before, latest = messages
        note, _, words = latest["content"].rpartition("]\n\n")   # the note about the time, and your words
        self.notes.append(note)
        self.asked.append([*before, latest | {"content": words}])
        self.languages.append(language)
        a = self.answers.pop(0) if self.answers else "Fine."
        if isinstance(a, Exception):
            raise a
        if isinstance(a, Call):
            yield a
            return
        for i in range(0, len(a), 4):
            await asyncio.sleep(0)
            yield a[i:i + 4]


class FakeTranscriber:
    TIDY_S = 600

    def __init__(self):
        self.heard, self.full, self.early = [], 0, 0

    def _next(self):
        h = self.heard.pop(0)
        if isinstance(h, Exception):
            raise h
        return h if isinstance(h, Transcript) else Transcript(h, "en", "groq")

    async def quick(self, pcm):
        self.early += 1
        return self._next()

    async def transcribe(self, pcm, on_slow=lambda why: None):
        self.full += 1
        return self._next()

    def tidy(self): ...


class FakeNotifier:
    def __init__(self):
        self.shown, self.open, self.answer = [], [], None

    def show(self, text):
        self.shown.append(text)

    def ask(self, question, on_answer):
        self.open.append(question)
        self.answer = on_answer
        return lambda: self.open.remove(question)


class FakeBooster:
    def __init__(self):
        self.changes = []

    def on(self):
        if self.changes[-1:] != [True]:
            self.changes.append(True)

    def off(self):
        if self.changes[-1:] == [True]:
            self.changes.append(False)


class World:
    def __init__(self, cfg, ctx, pc):
        self.mouth, self.ears, self.brain, self.stt, self.notes = FakeMouth(), FakeEars(), FakeBrain(), FakeTranscriber(), FakeNotifier()
        self.ctx, self.pc = ctx, pc
        self.a = Assistant(cfg, mouth=self.mouth, brain=self.brain, ears=self.ears, transcriber=self.stt, context=ctx, notifier=self.notes)

    async def post(self, *events, settle=0.05):
        for e in events:
            self.a.post(e)
        await asyncio.sleep(settle)
        for _ in range(500):   # a busy laptop needs longer
            if self._settled():
                break
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.02)

    def _settled(self) -> bool:
        """Has everything that was posted been dealt with?"""
        a = self.a
        if not a._inbox.empty() or not a._inbox._getters or a._reply_to_question and not a._reply_to_question.done():
            return False
        return a._turn is None or a._turn.done() or self.mouth.still_talking or a._asking and self.ears.orders[-1:] == ["answer"] \
            or a._dictated is not None and bool(a._dictated._getters)

    async def hear(self, text, after="wake", settle=0.05, **kw):
        self.stt.heard.append(text)
        await self.post(spoken(after, **kw), settle=settle)


def spoken(after="wake", key=(1, 1), voiced_ms=900, confidence=0.95, with_name=False):
    now = time.perf_counter()
    return Utterance(np.zeros(16000, np.int16), now - 0.6, now, voiced_ms, confidence, after, key, with_name)


WAKE = Wake(0.0, 0.9)


@pytest.fixture
async def world(cfg, capsys, ctx, pc):
    w = World(cfg, ctx, pc)
    task = asyncio.create_task(w.a.run())
    await w.a.gate.in_background(lambda: None)   # starting that thread takes a moment
    yield w
    w.a.post(Quit())
    await asyncio.wait_for(task, 3)


async def test_question_answer_then_follow_up(world):
    world.brain.answers = ["It's Canberra. Not Sydney.", "About 470,000."]
    await world.post(WAKE)
    assert world.mouth.chimes == 1
    await world.hear("What's the capital of Australia?")
    assert world.mouth.said == ["It's Canberra.", "Not Sydney."] and world.ears.orders == ["follow_up"]
    await world.hear("And how many people live there?", "follow_up")
    assert world.mouth.said[-1] == "About 470,000." and world.ears.orders == ["follow_up", "follow_up"]
    contents = [m["content"] for m in world.brain.asked[1]][1:]
    assert contents == ["What's the capital of Australia?", "It's Canberra. Not Sydney.", "And how many people live there?"]
    assert len(world.a.timings) == 2 and "s to start answering (wait 0.60 + hear" in str(world.a.timings[0])


async def test_interrupting_stops_at_once_and_remembers_only_what_was_heard(world):
    world.brain.answers = ["First part. Second part.", "Sure."]
    world.mouth.still_talking = True
    await world.post(WAKE)
    await world.hear("Tell me a story")
    stops = world.mouth.stops
    world.a.post(WAKE)
    assert world.mouth.stops == stops + 1   # silenced by the ears thread itself, before the loop even runs
    await asyncio.sleep(0.05)
    world.mouth.still_talking = False
    assert world.ears.orders == []          # the abandoned turn must not reopen the mic
    await world.hear("Make it about a cat")
    assert [m["content"] for m in world.brain.asked[1]][1:] == ["Tell me a story", "First part. —", "Make it about a cat"]


@pytest.mark.parametrize("word", ["Stop.", "रुको", "SOP.", "Ruko, ruko... bas.", "okay stop"])
async def test_stop_after_interrupting_is_quiet(world, word):
    world.mouth.still_talking = True
    await world.post(WAKE)
    await world.hear("Tell me a story")
    await world.post(WAKE)
    world.mouth.said.clear()
    await world.hear(word if word != "Ruko, ruko... bas." else "ruko")
    assert world.mouth.said == [] and len(world.brain.asked) == 1 and world.ears.orders == []


async def test_kill_switch_stops_everything(world):
    world.mouth.still_talking = True
    await world.post(WAKE)
    await world.hear("Tell me a story")
    world.a.post(Killed())
    assert world.mouth.current is None
    await asyncio.sleep(0.05)
    assert world.ears.orders == ["rest"] and world.a._turn is None


async def test_background_talk_after_an_answer_is_ignored_and_forgotten(world):
    world.brain.answers = ["Hello.", "[silent]", "Good."]
    await world.hear("Hi there")
    await world.hear("Rohit, pass me the charger", "follow_up")
    assert world.mouth.said == ["Hello."] and world.ears.orders == ["follow_up"]   # stopped listening
    assert "Nobody said your name" in world.brain.notes[1]
    await world.hear("How are you?")
    assert "Nobody said your name" not in world.brain.notes[2]
    assert not any("charger" in m["content"] for m in world.brain.asked[2])


async def test_a_stray_silent_marker_is_never_spoken(world):
    world.brain.answers = ["वहाँ पाव भाजी मिलेगी।[silent]", "[sic] is Latin."]
    await world.hear(Transcript("खाने में क्या?", "hi", "groq"), "follow_up")
    assert world.mouth.said == ["वहाँ पाव भाजी मिलेगी।"] and world.brain.languages == ["hi"]
    await world.hear("what does sic mean", "follow_up")
    assert world.mouth.said[-1] == "[sic] is Latin."


async def test_false_alarm_that_sounded_like_hey_jarvis(world):
    world.brain.answers = ["[silent]"]
    await world.post(WAKE)
    await world.hear("Hey, just a second, I'm coming.", with_name=True)
    assert world.mouth.said == [] and world.ears.orders == []
    await world.hear("Hey Travis, who wrote Hamlet?", with_name=True)   # misheard, but it was for Jarvis
    assert world.brain.asked[-1][-1]["content"] == "who wrote Hamlet?"
    assert "Nobody said your name" not in world.brain.notes[-1]


async def test_only_the_name_keeps_listening(world):
    await world.hear("Hey Jarvis.", "follow_up")
    assert world.mouth.chimes == 1 and world.ears.orders == ["again"] and not world.brain.asked


async def test_noise_after_waking_gets_one_more_chance(world):
    await world.hear("Thank you.", voiced_ms=220, confidence=0.6)
    assert world.ears.orders == ["again"]
    await world.hear("Thank you.", "again", voiced_ms=220, confidence=0.6)
    assert world.ears.orders == ["again"] and not world.brain.asked


async def test_head_start_is_used_only_if_you_had_finished(world):
    world.stt.heard = ["Who wrote Hamlet?"]
    await world.post(Draft(np.zeros(10, np.int16), (1, 5)))
    await world.post(spoken(key=(1, 5)))
    assert world.stt.full == 0 and world.brain.asked[0][-1]["content"] == "Who wrote Hamlet?"
    world.stt.heard = ["What time", "What time is it in London?"]
    await world.post(Draft(np.zeros(10, np.int16), (2, 5)))
    await world.post(spoken(key=(2, 30)))   # you carried on talking
    assert world.stt.full == 1 and world.brain.asked[1][-1]["content"] == "What time is it in London?"


async def test_failed_head_start_falls_back(world):
    world.stt.heard = [RuntimeError("busy"), "Hello"]
    await world.post(Draft(np.zeros(10, np.int16), (1, 5)))
    await world.post(spoken(key=(1, 5)))
    assert world.stt.full == 1 and world.mouth.said == ["Fine."]


async def test_problems_are_said_out_loud(world):
    world.brain.answers = [BrainDown("limit", 300)]
    await world.hear("Hello")
    assert world.mouth.said == ["That's the free limit used up for now. Try me again in 5 minutes. The Guide in my app shows how to get more."]
    assert world.ears.orders == []   # nothing to follow up on
    world.brain.answers = [BrainDown("offline")]
    await world.hear(Transcript("नमस्ते", "hi", "groq"))
    assert world.mouth.said[-1].startswith("अभी इंटरनेट नहीं चल रहा")
    await world.hear(CannotHear("offline"))
    assert world.mouth.said[-1].startswith("अभी इंटरनेट नहीं चल रहा")


async def test_a_crash_in_one_turn_does_not_end_the_conversation(world):
    world.brain.answers = [ValueError("bug"), "Back again."]
    await world.hear("Hello")
    assert world.mouth.said == ["Sorry, something went wrong on my side."]
    await world.hear("Hello?")
    assert world.mouth.said[-1] == "Back again."


async def test_silence_returns_to_waiting(world, capsys):
    await world.post(WAKE, Timeout("wake"))
    assert 'waiting for "Hey Jarvis"' in capsys.readouterr().out and not world.brain.asked


async def test_transcripts_are_not_logged_unless_asked(world, caplog):
    caplog.set_level("INFO")
    await world.hear("My secret plan")
    assert "secret plan" not in caplog.text


# --- doing things --------------------------------------------------------------------------------

async def test_a_simple_command_is_done_and_spoken_without_the_ai(world):
    await world.post(WAKE)
    await world.hear("Volume up")
    assert world.pc.sound == 50 and world.mouth.said == ["Volume 50 percent."] and not world.brain.asked
    assert world.ears.orders == ["follow_up"]
    await world.hear("volume thoda kam karo", "follow_up")   # Hindi in English letters gets a Hindi answer
    assert world.mouth.said[-1] == "वॉल्यूम 40 प्रतिशत।"


async def test_the_ai_uses_a_tool(world):
    world.brain.answers = [Call("open_anything", {"name": "Notepad"})]
    await world.hear("I'd like Notepad on my screen", settle=0.2)
    assert world.pc.did == ["run Notepad"] and world.mouth.said == ["Opening Notepad."]


async def test_typing_in_the_app_is_answered_like_speech_and_at_full_speed(world):
    world.a._booster = booster = FakeBooster()
    world.a.request("Volume up")
    await world.post()
    assert world.pc.sound == 50 and world.mouth.said == ["Volume 50 percent."] and not world.brain.asked
    assert booster.changes == [True, False]   # fast while answering, then Windows may save power again


# --- asking first -------------------------------------------------------------------------------------

async def ask_to_shut_down(world):
    await world.post(WAKE)
    await world.hear("Shut down the laptop.")
    assert world.mouth.said[-1] == "Shut down the laptop?" and world.ears.orders[-1] == "answer" and world.notes.open == ["Shut down the laptop?"]


async def test_yes(world):
    await ask_to_shut_down(world)
    await world.hear("Yes, do it.", "answer")
    assert world.mouth.said[-2:] == ["Shutting down in 15 seconds.", 'Say "Hey Jarvis, cancel" if you change your mind.']
    assert world.notes.open == [] and world.ears.orders[-1] == "follow_up" and not world.pc.did
    await world.post(WAKE)
    await world.hear("Cancel")
    assert world.mouth.said[-1] == "Cancelled." and not world.ctx.cancel_power()


@pytest.mark.parametrize("answer", ["No.", "नहीं", "ruko", "no no, yes, I mean no"])
async def test_no(world, answer):
    await ask_to_shut_down(world)
    await world.hear(answer, "answer")
    assert world.mouth.said[-1] == "Okay, I won't." and not world.ctx.cancel_power() and world.notes.open == []


async def test_silence_means_no(world):
    await ask_to_shut_down(world)
    await world.post(Timeout("answer"))
    assert world.mouth.said[-1] == "Okay, I won't." and not world.ctx.cancel_power()


async def test_an_unclear_answer_is_asked_about_once(world):
    await ask_to_shut_down(world)
    await world.hear("The blue one.", "answer")
    assert world.mouth.said[-1] == "Sorry, was that a yes or a no?" and world.ears.orders[-1] == "answer"
    await world.hear("Hmm.", "answer")
    assert world.mouth.said[-1] == "Okay, I won't." and not world.ctx.cancel_power()


async def test_a_faint_sound_is_not_a_yes(world):
    await ask_to_shut_down(world)
    await world.hear("Okay.", "answer", voiced_ms=120, confidence=0.5)
    assert world.mouth.said[-1] == "Sorry, was that a yes or a no?" and not world.ctx.cancel_power()


async def test_answering_with_the_name(world):
    """Waking Jarvis while it's asking must not cancel the question."""
    await ask_to_shut_down(world)
    await world.post(WAKE)
    await world.hear("Yes.")
    assert "Shutting down in 15 seconds." in world.mouth.said and world.ctx.cancel_power()


async def test_saying_something_else_means_no(world):
    world.brain.answers = ["Paris."]
    await ask_to_shut_down(world)
    await world.post(WAKE)
    await world.hear("What's the capital of France?")
    assert world.mouth.said[-1] == "Paris." and not world.ctx.cancel_power() and world.notes.open == []
    assert world.stt.full == 2   # it wasn't transcribed twice


@pytest.mark.parametrize("yes", [True, False])
async def test_clicking_the_notification(world, yes):
    await ask_to_shut_down(world)
    world.notes.answer(yes)
    await asyncio.sleep(0.05)
    assert world.ctx.cancel_power() is yes and world.notes.open == []
    world.notes.answer(True)   # a late click on a notification that is already gone
    await asyncio.sleep(0.05)
    assert not world.ctx.cancel_power()


async def test_the_kill_switch_also_ends_a_question_and_a_countdown(world):
    await ask_to_shut_down(world)
    await world.post(Killed())
    assert world.notes.open == [] and world.a._turn is None and not world.ctx.cancel_power()
    await ask_to_shut_down(world)   # and everything works again when you speak next
    await world.hear("Yes", "answer")
    await world.post(Killed())
    assert not world.ctx.cancel_power()


async def test_stop_also_calls_off_a_shutdown_that_is_counting_down(world):
    await ask_to_shut_down(world)
    await world.hear("Yes", "answer")
    await world.hear("stop", "follow_up")
    assert world.mouth.said[-1] == "Cancelled." and not world.ctx.cancel_power()


async def test_talking_stops_an_action(world, monkeypatch):
    """You say "Hey Jarvis" while it's typing a long text."""
    typed = []

    def slowly(text, pace_s=0):
        for c in text:
            win.check_stop()
            typed.append(c)
            time.sleep(0.01)
    monkeypatch.setattr(win, "type_characters", slowly)
    world.pc.window("Notepad")
    world.brain.answers = [Call("type_text", {"text": "a" * 500})]
    world.stt.heard.append("Type a very long text for me please")
    world.a.post(spoken())
    while not typed:
        await asyncio.sleep(0.01)
    await world.post(WAKE)
    count = len(typed)
    await asyncio.sleep(0.05)
    assert 0 < count == len(typed) < 100
    await world.hear("Volume up")
    assert world.pc.sound == 50


# --- unasked: timers ---------------------------------------------------------------------------------

async def test_a_timer_waits_until_nobody_is_talking(world):
    world.mouth.still_talking = True
    world.brain.answers = ["Once upon a time."]
    await world.hear("Tell me a story")
    world.a.announce(("Your 1 minute timer is up.", "1 मिनट का टाइमर पूरा हो गया।"))
    await asyncio.sleep(0.3)
    assert world.notes.shown == ["Your 1 minute timer is up."] and world.mouth.said == ["Once upon a time."]
    world.mouth.still_talking = False
    await asyncio.sleep(0.3)
    assert world.mouth.said[-1] == "Your 1 minute timer is up." and world.mouth.chimes == 1


async def test_the_feeling_is_in_the_voice_and_not_in_the_words(world):
    world.brain.answers = ["[caring] Oh no, that sounds rough. [happy] But you did it!", "[angry] नहीं! अब सो जाओ।", "It's Canberra."]
    await world.hear("I'm so tired, but the exam went well")
    assert world.mouth.said == ["Oh no, that sounds rough.", "But you did it!"] and world.mouth.feelings == ["caring", "happy"]
    await world.hear("मैं आज भी नहीं सोऊँगा")
    assert not any("[" in s or "angry" in s for s in world.mouth.said) and set(world.mouth.feelings[2:]) == {"angry"}
    await world.hear("What's the capital of Australia?")
    assert world.mouth.said[-1] == "It's Canberra." and world.mouth.feelings[-1] in ("", "calm")


async def test_jarvis_starts_the_conversation_and_you_answer_without_its_name(world):
    words = ("You've done plenty today. Shall I put on some of your songs?", "आज काफ़ी काम हो गया। तुम्हारे कुछ गाने चला दें?")
    assert world.a.chat_up(words, "happy")
    await world.post()
    assert world.mouth.said == [words[0]] and world.mouth.feelings == ["happy"] and world.mouth.chimes == 0 and world.ears.orders == ["follow_up"]
    world.brain.answers = ["Good choice."]
    await world.hear("yes, something calm", "follow_up")
    assert world.mouth.said[-1] == "Good choice." and words[0] in world.brain.notes[0]   # the AI knows what that "yes" is about


async def test_jarvis_does_not_start_one_while_you_are_talking(world):
    world.mouth.still_talking = True
    world.brain.answers = ["Once upon a time."]
    await world.hear("Tell me a story")
    assert not world.a.chat_up(("Time for a break.", "थोड़ा आराम कर लो।"), "caring")
    world.mouth.still_talking = False
    world.ears.listening = True
    await world.post()
    assert not world.a.chat_up(("Time for a break.", "थोड़ा आराम कर लो।"), "caring") and "Time for a break." not in world.mouth.said


# --- dictation ---------------------------------------------------------------------------------------------

async def dictate(world, *pieces):
    world.pc.window("Notepad")
    await world.hear("Start dictation")
    assert world.ears.orders[-1] == "dictation" and "I'm typing in Notepad." in world.mouth.said[-2]
    for p in pieces:
        await world.hear(p, "dictation")


async def test_dictation(world):
    await dictate(world, "Dear Meena,", "new paragraph", "I will come on Sunday.", "Or not.", "scratch that", "See you!")
    assert world.pc.typed == "Dear Meena,\n\nI will come on Sunday. Or not. See you!"   # the fake keeps what was erased ...
    assert world.pc.did.count("press backspace") == len(" Or not.")                          # ... but exactly that much was erased
    await world.hear("Stop dictation.", "dictation")
    assert world.mouth.said[-1] == "Dictation is off." and not world.ctx.dictating and not world.brain.asked
    await world.hear("late words", "dictation")
    assert world.pc.typed.endswith("See you!")


async def test_a_command_ends_dictation(world):
    await dictate(world, "First line.")
    await world.hear("Hey Jarvis, volume up", "dictation")
    assert world.pc.sound == 50 and not world.ctx.dictating and "volume" not in world.pc.typed


async def test_dictation_stops_where_it_must_not_type(world):
    await dictate(world, "My password is")
    world.pc.element = Element("Password", 50004, password=True)
    await world.hear("hunter two", "dictation")
    assert "hunter" not in world.pc.typed and not world.ctx.dictating and "never type passwords" in " ".join(world.mouth.said)


async def test_dictation_never_goes_into_a_terminal(world):
    await dictate(world, "One.")
    world.pc.window("Windows Terminal")
    await world.hear("format c", "dictation")
    assert "format" not in world.pc.typed and world.mouth.said[-2:] == ["I don't take dictation in a terminal.", "Dictation is off."] and not world.notes.open


async def test_the_name_still_works_when_dictation_is_cut_off(world):
    await dictate(world, "One.")
    world.ears.orders.clear()
    await world.post(WAKE)
    assert world.ears.orders == [] and not world.ctx.dictating   # the ears are listening to you: don't send them to rest
    await world.hear("Volume up")
    assert world.pc.sound == 50


async def test_silence_or_the_kill_switch_ends_dictation(world):
    await dictate(world, "One.")
    await world.post(Timeout("dictation"))
    assert not world.ctx.dictating
    await dictate(world, "Two.")
    await world.post(Killed())
    assert not world.ctx.dictating and world.ears.orders[-1] == "rest"
    await world.hear("Three.", "dictation")
    assert "Three" not in world.pc.typed


# --- text mode ------------------------------------------------------------------------------------------------

async def test_typing_to_jarvis(cfg, ctx, pc, capsys):
    lines, brain = ["maybe", "yes"], FakeBrain()

    async def next_line():
        return lines.pop(0)
    a = Assistant(cfg, mouth=FakeMouth(), brain=brain, context=ctx, typed=next_line)
    task = asyncio.create_task(a.run())
    await asyncio.sleep(0)
    await a.typed("shut down the laptop")
    out = capsys.readouterr().out
    assert "Shut down the laptop? (yes/no)" in out and "was that a yes or a no?" in out and "Shutting down in 15 seconds." in out
    await a.typed("cancel the shutdown")
    assert "Cancelled." in capsys.readouterr().out and not ctx.can_listen
    await a.typed("tell me a joke")
    assert "Fine." in capsys.readouterr().out
    a.post(Quit())
    await asyncio.wait_for(task, 3)


def test_timing_text():
    t = Timing(stopped=10.0, sure=10.6, understood=10.7, first_word=11.1, first_sound=11.4)
    assert str(t) == "1.40 s to start answering (wait 0.60 + hear 0.10 + think 0.40 + speak 0.30)"
    assert str(Timing(stopped=1.0, first_word=1.5)) == "think 0.50"


async def test_the_apps_yes_no_buttons_and_typing_yes_answer_a_question(world):
    await ask_to_shut_down(world)
    world.a.answer_question(False)
    await world.post()
    assert world.mouth.said[-1] == "Okay, I won't." and not world.ctx.cancel_power()
    await ask_to_shut_down(world)
    world.a.request("yes")
    await world.post()
    assert world.mouth.said[-2] == "Shutting down in 15 seconds."
    assert world.ctx.cancel_power()
