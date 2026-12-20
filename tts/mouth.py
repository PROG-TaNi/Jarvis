"""Jarvis's voice: turns sentences into speech one by one, and can be silenced instantly.

Piper runs on this laptop, so nothing Jarvis says is sent anywhere to be spoken.
"""
from __future__ import annotations

import asyncio
import logging
import queue
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from stt.phrases import NAME
from tts import feeling
from tts.text import clean, language_of

log = logging.getLogger("jarvis.voice")

_PAUSE_S = 0.15   # added after each sentence; Piper itself leaves about 0.17 s


class Speech:
    """One answer being spoken. Once the mouth is stopped it stays silent for good."""

    def __init__(self, mouth: "Mouth"):
        self._mouth = mouth
        self._waiting = 0
        self._said: list[str] = []
        self.language = "en"
        self.voice = None   # a particular voice, e.g. to try one out; None = the voice for the language
        self.strength = None   # how strongly it shows its feelings, to try that out; None = as it's set

    @property
    def stopped(self) -> bool:
        return self._mouth._current is not self

    def say(self, text: str, feels: str = "") -> None:
        """`feels`: one of tts.feeling.NAMES. Without it, the words themselves decide."""
        self._mouth._enqueue(self, text, feels)

    @property
    def heard(self) -> str:
        """The sentences that have started playing: what you actually heard."""
        return " ".join(self._said)

    @property
    def first_sound_at(self) -> float | None:
        return self._mouth.speaker.first_at

    async def finished(self) -> None:
        """Wait until everything has been spoken (or stopped)."""
        while not self.stopped and (self._waiting or self._mouth.speaker.busy):
            await asyncio.sleep(0.03)


class Mouth:
    def __init__(self, cfg, speaker):
        self._cfg = cfg
        self.speaker = speaker
        self._voices: dict[str, object] = {}
        self._pace = 1.0
        self.strength = 1.0   # how clearly you hear feelings: 0 = not at all
        self._queue: queue.SimpleQueue[tuple[Speech, str, str] | None] = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._current: Speech | None = None
        self._chime = None
        self._thread = threading.Thread(target=self._work, name="voice", daemon=True)

    def load(self) -> None:
        """Load the voices and start the voice thread. Takes a few seconds; call it once, at startup."""
        from audio.chime import wake_chime
        from tts.piper_loader import load_voice

        threads = int(self._cfg.get("performance.onnx_threads", 2))
        languages = list(self._cfg.get("tts.voices"))
        with ThreadPoolExecutor(len(languages)) as pool:
            models = pool.map(lambda lang: load_voice(self._cfg.file(f"tts.voices.{lang}.model_file"), threads), languages)
            self._voices = dict(zip(languages, models))
        self.set_speed(self._cfg.get("tts.length_scale", 1.0))
        self.strength = float(self._cfg.get("tts.feelings", 1.0))
        for voice in self._voices.values():   # one at a time: the pronunciation library isn't thread-safe
            list(voice.synthesize("ok"))
        if self._cfg.get("audio.chime", True):
            self._chime = wake_chime()
        self._thread.start()

    # --- safe to call from any thread ------------------------------------------

    def begin(self) -> Speech:
        """Start a new answer. Anything still playing is cut off."""
        with self._lock:
            self.speaker.clear()
            self.speaker.mark()
            self._current = Speech(self)
            return self._current

    def stop(self) -> None:
        """Silence, now."""
        with self._lock:
            self._current = None
            self.speaker.clear()

    def chime(self) -> None:
        if self._chime is not None:
            self.speaker.play(self._chime)

    def chime_on(self, on: bool) -> None:
        from audio.chime import wake_chime

        self._chime = wake_chime() if on else None

    def set_speed(self, length_scale: float) -> None:
        self._pace = float(length_scale)

    def load_voice(self, model_file):
        """Load another voice (takes a second or two). Call from a worker thread, then use_voice() or try_voice()."""
        from tts.piper_loader import load_voice

        return load_voice(model_file, int(self._cfg.get("performance.onnx_threads", 2)))

    def use_voice(self, language: str, voice) -> None:
        """Speak this language with another voice from now on. The switch happens between sentences."""
        self._queue.put(("swap", language, voice))

    def try_voice(self, voice, text: str) -> Speech:
        """Say something with a voice that isn't in use, to hear how it sounds."""
        speech = self.begin()
        speech.voice = voice
        speech.say(text, "calm")
        return speech

    def try_feeling(self, feels: str, text: str, strength: float | None = None) -> Speech:
        speech = self.begin()
        speech.strength = strength
        speech.say(text, feels)
        return speech

    def close(self) -> None:
        self.stop()
        self._queue.put(None)

    # --- the voice thread ---------------------------------------------------------

    def _enqueue(self, speech: Speech, text: str, feels: str = "") -> None:
        with self._lock:
            if self._current is not speech:
                return
            speech._waiting += 1
        self._queue.put((speech, text, feels))

    def _work(self) -> None:
        while (item := self._queue.get()) is not None:
            if item[0] == "swap":   # on this thread, because the pronunciation library isn't thread-safe
                _, language, voice = item
                try:
                    list(voice.synthesize("ok"))
                    self._voices[language] = voice
                except Exception:  # noqa: BLE001
                    log.exception("could not switch to the new voice")
                continue
            speech, text, feels = item
            try:
                if not speech.stopped:
                    self._speak(speech, text, feels)
            except Exception:  # noqa: BLE001  (one unpronounceable sentence must not end the voice)
                log.exception("could not speak a sentence")
            finally:
                with self._lock:
                    speech._waiting -= 1

    def _speak(self, speech: Speech, text: str, feels: str = "") -> None:
        from piper.config import SynthesisConfig

        speech.language = language_of(text, speech.language)
        words = clean(text, speech.language)
        voice = speech.voice or self._voices.get(speech.language) or next(iter(self._voices.values()))
        if not words:
            return
        f = feeling.how(feeling.of(text, feels), self.strength if speech.strength is None else speech.strength)
        options = SynthesisConfig(length_scale=self._pace * f.pace, noise_scale=voice.config.noise_scale * f.lively, noise_w_scale=voice.config.noise_w_scale * f.lively)
        first = lambda: speech._said.append(text)   # noqa: E731
        for part in voice.synthesize(words, options):
            pcm = feeling.put_into(part.audio_int16_array, part.sample_rate, f)
            if words[-1] in ".!?।":
                pcm = np.concatenate([pcm, np.zeros(int(part.sample_rate * _PAUSE_S * f.pause), np.int16)])
            with self._lock:
                if self._current is not speech:
                    return
                self.speaker.play(pcm, part.sample_rate, on_start=first, mask=bool(NAME.search(words)))
            first = None


class NoMouth:
    """Stands in for the voice in --text mode."""

    class _Speech:
        heard, language, first_sound_at, stopped = "", "en", None, False

        def say(self, text: str, feels: str = "") -> None: ...

        async def finished(self) -> None: ...

    def load(self) -> None: ...

    def begin(self) -> "NoMouth._Speech":
        return self._Speech()

    def stop(self) -> None: ...

    def chime(self) -> None: ...

    def close(self) -> None: ...
