"""The speech-to-text engines: Groq, Cloudflare, and this laptop. All keep audio in memory only."""
from __future__ import annotations

import asyncio
import base64
import gc
import io
import logging
import threading
import time
import wave
from dataclasses import dataclass

import numpy as np

from brain.clients import with_retry

log = logging.getLogger("jarvis.stt")

RATE = 16000
RECORDING_TIMEOUT_S = 120.0   # uploading 2 MB over a slow connection takes a while
_CODES = {"english": "en", "hindi": "hi"}


@dataclass
class Transcript:
    text: str
    language: str   # "en", "hi", or whatever the engine called it
    engine: str


def to_wav(pcm: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.astype(np.int16).tobytes())
    return buf.getvalue()


class GroqWhisper:
    """One of Groq's Whisper models: about 0.3 s per command. Each has a free allowance of its own."""

    name = "groq"

    def __init__(self, cfg, clients, model: str = ""):
        self._clients = clients
        self.model = model or cfg.get("stt.groq.models")[0]
        self._timeout = float(cfg.get("stt.groq.timeout_s", 6))
        self.left: int | None = None      # how many more requests Groq allows today, and out of how many
        self.allowed: int | None = None

    @classmethod
    def all(cls, cfg, clients) -> list["GroqWhisper"]:
        """The models of config.yaml, best first."""
        return [cls(cfg, clients, model) for model in cfg.get("stt.groq.models")]

    @property
    def ready(self) -> bool:
        return self._clients.has_key("groq")

    async def transcribe(self, pcm: np.ndarray, language: str | None = None) -> Transcript:
        extra = {"language": language} if language else {}
        async with asyncio.timeout(self._timeout):
            reply = await with_retry(lambda: self._clients.get("groq").audio.transcriptions.with_raw_response.create(
                model=self.model, file=("speech.wav", to_wav(pcm), "audio/wav"),
                response_format="verbose_json", temperature=0, **extra))
        r = reply.parse()
        self.left, self.allowed = (_number(reply.headers.get(f"x-ratelimit-{which}-requests")) for which in ("remaining", "limit"))
        heard = (language or getattr(r, "language", None) or "").lower()
        return Transcript((r.text or "").strip(), _CODES.get(heard, heard), self.name)


    async def recording(self, ogg: bytes, language: str | None = None) -> tuple[list[tuple[float, str]], str]:
        """Up to ten minutes of a recording, as an Ogg file -> ([(second, words), ...], language). Takes a few seconds."""
        async with asyncio.timeout(RECORDING_TIMEOUT_S):
            r = await with_retry(lambda: self._clients.get("groq").audio.transcriptions.create(
                model=self.model, file=("recording.ogg", ogg, "audio/ogg"), response_format="verbose_json", temperature=0,
                timeout=RECORDING_TIMEOUT_S, **({"language": language} if language else {})))
        lines: list[tuple[float, str]] = []
        for s in getattr(r, "segments", None) or []:
            words = (s.text or "").strip()
            made_up = (s.no_speech_prob or 0) > 0.6 and (s.avg_logprob or 0) < -0.8   # in silence, Whisper likes to hear "Thank you."
            if words and not made_up and words not in [w for _, w in lines[-2:]]:      # and sometimes it gets stuck on a line
                lines.append((float(s.start or 0), words))
        if not lines and not getattr(r, "segments", None) and (r.text or "").strip():
            lines = [(0.0, r.text.strip())]
        heard = (language or getattr(r, "language", None) or "").lower()
        return lines, _CODES.get(heard, heard)


class CloudflareWhisper:
    """Takes over your commands when Groq's share of the day is used up. Recordings never go here."""

    name = "cloudflare"
    left = allowed = None   # it shares one allowance with the brain, and doesn't say how much is left

    def __init__(self, cfg, clients):
        self._clients = clients
        self.model = cfg.get("stt.cloudflare.model", "")
        self._timeout = float(cfg.get("stt.cloudflare.timeout_s", 6))

    @property
    def ready(self) -> bool:
        return bool(self.model) and self._clients.has_key("cloudflare")

    async def transcribe(self, pcm: np.ndarray, language: str | None = None) -> Transcript:
        client = self._clients.get("cloudflare")
        address = f"{str(client.base_url).rstrip('/').removesuffix('/v1')}/run/{self.model}"
        body = {"audio": base64.b64encode(to_wav(pcm)).decode(), "condition_on_previous_text": False, **({"language": language} if language else {})}
        async with asyncio.timeout(self._timeout):
            reply = await with_retry(lambda: client.post(address, cast_to=object, body=body))
        r = reply.get("result") or {}
        heard = (language or (r.get("transcription_info") or {}).get("language") or "").lower()
        return Transcript((r.get("text") or "").strip(), _CODES.get(heard, heard), self.name)


def _number(text: str | None) -> int | None:
    return int(text) if text and text.isdigit() else None


class LocalWhisper:
    """Whisper small on this laptop: 4-12 s per command, so only a backup.

    It is a speech model, not a language model. It uses no memory until the first time it is
    needed, and lets go of it again after ten quiet minutes.
    """

    name = "local"
    KEEP_S = 600

    def __init__(self, cfg):
        self._cfg = cfg
        self._model = None
        self._used = 0.0
        self._lock = threading.Lock()

    @property
    def ready(self) -> bool:
        return (self._cfg.file("stt.local.model_dir") / "model.bin").exists()

    async def transcribe(self, pcm: np.ndarray, language: str | None = None) -> Transcript:
        return await asyncio.to_thread(self._transcribe, pcm, language)

    def _transcribe(self, pcm: np.ndarray, language: str | None) -> Transcript:
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                log.info("loading the local speech-to-text model")
                self._model = WhisperModel(
                    str(self._cfg.file("stt.local.model_dir")), device="cpu", num_workers=1,
                    compute_type=self._cfg.get("performance.whisper_compute_type", "int8"),
                    cpu_threads=int(self._cfg.get("performance.whisper_threads", 4)))
            segments, info = self._model.transcribe(
                pcm.astype(np.float32) / 32768.0, language=language,
                beam_size=int(self._cfg.get("stt.local.beam_size", 1)), condition_on_previous_text=False)
            text = " ".join(s.text.strip() for s in segments)
            self._used = time.monotonic()
        return Transcript(text.strip(), info.language, self.name)

    def unload_if_idle(self) -> None:
        if self._model is not None and time.monotonic() - self._used > self.KEEP_S and self._lock.acquire(blocking=False):
            try:
                self._model = None
            finally:
                self._lock.release()
            gc.collect()
