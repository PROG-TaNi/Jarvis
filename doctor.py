"""Jarvis health check.

    .venv\\Scripts\\python doctor.py            # quick: Python, packages, model files, devices, keys, disk
    .venv\\Scripts\\python doctor.py --brain    # + ask every AI model you have a key for one tiny question
    .venv\\Scripts\\python doctor.py --models   # + load the on-device models, time them and try them out
    .venv\\Scripts\\python doctor.py --speak    # + say a sentence in English and in Hindi
    .venv\\Scripts\\python doctor.py --mic      # + 3 s microphone level test (kept in memory, never saved)
    .venv\\Scripts\\python doctor.py --camera   # + look through the camera for a second (nothing is saved)
    .venv\\Scripts\\python doctor.py --mail     # + sign in to your Gmail and count the unread mails (shows none of them)

Options can be combined. Never prints API keys, only whether each one is set.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import importlib.metadata as md
import shutil
import sys
import time
import warnings

from core.config import apply_thread_limits, load_config
from core.paths import DATA, ROOT

OK, WARN, FAIL = " OK ", "WARN", "FAIL"
results: list[str] = []


def report(status: str, msg: str) -> None:
    results.append(status)
    print(f"[{status}] {msg}", flush=True)


def ms(since: float) -> str:
    return f"{(time.perf_counter() - since) * 1000:.0f} ms"


PACKAGES = [  # (distribution, import name)
    ("numpy", "numpy"), ("PyYAML", "yaml"), ("python-dotenv", "dotenv"), ("httpx2", "httpx2"), ("openai", "openai"),
    ("sounddevice", "sounddevice"), ("onnxruntime", "onnxruntime"), ("piper-tts", "piper"),
    ("faster-whisper", "faster_whisper"), ("ctranslate2", "ctranslate2"), ("openwakeword", "openwakeword"),
    ("pycaw", "pycaw"), ("psutil", "psutil"), ("pyautogui", "pyautogui"), ("pywinauto", "pywinauto"),
    ("screen-brightness-control", "screen_brightness_control"), ("pynput", "pynput"), ("pyperclip", "pyperclip"),
    ("mss", "mss"), ("opencv-contrib-python", "cv2"), ("mediapipe", "mediapipe"), ("APScheduler", "apscheduler"),
    ("PySide6-Essentials", "PySide6.QtQuick"), ("python-docx", "docx"), ("openpyxl", "openpyxl"), ("pypdf", "pypdf"),
    ("pywin32", "win32com.client"), ("Windows-Toasts", "windows_toasts"),
]


def check_python() -> None:
    v = sys.version_info
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    report(OK if (v.major, v.minor) == (3, 11) and in_venv else FAIL,
           f"Python {v.major}.{v.minor}.{v.micro}, venv={'yes' if in_venv else 'NO'} ({sys.executable})")


def check_packages() -> None:
    bad = []
    for dist, mod in PACKAGES:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                importlib.import_module(mod)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{dist} ({type(e).__name__}: {e})")
    for b in bad:
        report(FAIL, f"import failed: {b}")
    if not bad:
        report(OK, f"all {len(PACKAGES)} packages import ({', '.join(f'{d} {md.version(d)}' for d, _ in PACKAGES[:8])}, ...)")


def check_app() -> None:
    """The app's screens and pictures, the Start-menu entry, start-up, and whether Jarvis is running now."""
    import json

    from core.paths import DATA, ROOT

    missing = [p for p in ["ui/app/qml/Main.qml", "ui/assets/jarvis.ico", "ui/assets/tray-ready.ico", "ui/assets/orb/shell.png",
                           "ui/assets/hud/ring-ticks.png", "ui/assets/hud/backdrop.png"] if not (ROOT / p).exists()]
    report(FAIL if missing else OK, f"the app's files are missing: {', '.join(missing)} (pictures: scripts\\make_art.py)"
           if missing else "the app's screens and pictures are there")
    try:
        from ui.launch import menu_shortcut, starts_with_windows

        report(OK if menu_shortcut().exists() else WARN, "\"Jarvis\" is in the Start menu" if menu_shortcut().exists()
               else "\"Jarvis\" isn't in the Start menu yet: .venv\\Scripts\\python scripts\\install.py")
        report(OK, "Jarvis starts when you sign in" if starts_with_windows()
               else "Jarvis doesn't start when you sign in (switch: the app's Settings > General)")
    except Exception as e:  # noqa: BLE001
        report(WARN, f"couldn't check the shortcuts: {type(e).__name__}: {e}")
    try:
        import psutil

        link = json.loads((DATA / "link.json").read_text(encoding="utf-8"))
        running = psutil.pid_exists(int(link.get("pid", 0)))
    except (OSError, ValueError, TypeError):
        running = False
    report(OK, "Jarvis is running, and the app can connect to it" if running else "Jarvis isn't running right now")


def check_model_files(cfg) -> None:
    for name, file in cfg.model_files().items():
        if file.exists():
            report(OK, f"{name}: {file.relative_to(ROOT)} ({file.stat().st_size / 1e6:.1f} MB)")
        else:
            report(FAIL, f"{name}: {file.name} is missing. Run scripts\\download_models.py --yes")


def check_devices(cfg) -> None:
    import sounddevice as sd

    from audio.devices import choose, speakers_muted

    for kind, label in (("input", "microphone"), ("output", "speaker")):
        try:
            picked = choose(kind, cfg.get(f"audio.{kind}_device", "auto"))
            report(OK, f"{label}: {picked[1] if picked else sd.query_devices(kind=kind)['name']}")
        except Exception as e:  # noqa: BLE001
            report(FAIL, f"no {label}: {e}")
    try:
        if speakers_muted():
            report(WARN, "the speakers are muted, so you won't hear Jarvis")
    except Exception as e:  # noqa: BLE001
        report(WARN, f"could not read the speaker volume ({type(e).__name__})")


def check_keys(cfg) -> None:
    if not (ROOT / ".env").exists():
        report(WARN, ".env not found: copy .env.example to .env and add your keys")
    names = cfg.secret_env_names()
    for env in names:
        backup = "" if cfg.secret(env) or not any(map(cfg.secret, names)) else " (optional: more free answers a day)"
        report(OK if cfg.secret(env) else WARN, f"{env}: {'set' if cfg.secret(env) else 'not set'}{backup}")
    report(OK if cfg.mail_login() else WARN, "Gmail: address and app password are set (try them with --mail)" if cfg.mail_login()
           else "Gmail: not connected (optional: lets Jarvis search and read your mail)")


def check_mail(cfg) -> None:
    from tools.base import Problem
    from tools.mailbox import Mailbox

    box = Mailbox(cfg)
    try:
        started = time.perf_counter()
        _, unread = box.search("is:unread", 0)
        report(OK, f"Gmail: signed in and searched in {time.perf_counter() - started:.1f} s, {unread:,} unread in the inbox")
    except Problem as e:
        report(FAIL if box.ready else WARN, f"Gmail: {e.words[0]}")
    finally:
        box.close()


def check_disk() -> None:
    free = shutil.disk_usage(ROOT).free / 1e9
    report(OK if free > 5 else WARN, f"free space on this drive: {free:.0f} GB")


# --- optional, slower checks -----------------------------------------------------------

def voices(cfg) -> dict:
    """{language: function that turns text into 16 kHz samples}"""
    import numpy as np

    from audio.speaker import to_rate
    from tts.piper_loader import load_voice

    def speaker_of(lang):
        voice = load_voice(cfg.file(f"tts.voices.{lang}.model_file"), int(cfg.get("performance.onnx_threads", 2)))
        list(voice.synthesize("ok"))   # the first sentence is always slow

        def say(text):
            parts = list(voice.synthesize(text))
            return to_rate(np.concatenate([p.audio_int16_array for p in parts]), parts[0].sample_rate, 16000)
        return say
    return {lang: speaker_of(lang) for lang in cfg.get("tts.voices")}


PHRASES = {"en": "Hello, I am Jarvis. All systems are ready.", "hi": "नमस्ते, मैं जार्विस हूँ। सब कुछ तैयार है।"}


def check_models(cfg, say: dict) -> None:
    import numpy as np

    from audio.vad import SileroVad
    from audio.wakeword import WakeWord
    from stt.engines import LocalWhisper

    wake = WakeWord.from_config(cfg)
    quiet = np.zeros(16000, np.int16)
    audio = np.concatenate([quiet, say["en"]("Hey Jarvis!") if "en" in say else quiet, quiet])
    frames = [audio[i:i + wake.CHUNK] for i in range(0, len(audio) - wake.CHUNK, wake.CHUNK)]
    t = time.perf_counter()
    best = max(map(wake.score, frames))
    each = (time.perf_counter() - t) * 1000 / len(frames)
    report(OK if best >= wake.threshold else FAIL,
           f"wake word: scored {best:.2f} for \"Hey Jarvis\" (needs {wake.threshold}); {each:.1f} ms of work per 80 ms of sound")

    vad = SileroVad(cfg.file("vad.model_file"))
    speech = [vad(audio[i:i + 512]) for i in range(0, len(audio) - 512, 512)]
    report(OK if max(speech) > 0.8 > 0.3 > speech[10] else FAIL,
           f"speech detector: {speech[10]:.2f} in silence, {max(speech):.2f} in speech")

    spoken = {}
    for lang, speak in say.items():
        t = time.perf_counter()
        spoken[lang] = speak(PHRASES.get(lang, PHRASES["en"]))
        report(OK, f"voice {lang}: {ms(t)} to prepare {len(spoken[lang]) / 16000:.1f} s of speech")

    local = LocalWhisper(cfg)
    if not local.ready:
        return

    async def listen():
        for lang, pcm in spoken.items():
            t = time.perf_counter()
            heard = await local.transcribe(pcm)
            report(OK if heard.language == lang else WARN,
                   f"local speech-to-text (backup): {ms(t)}, {heard.language}: {heard.text}")
    asyncio.run(listen())


def check_brain(cfg, say: dict) -> None:
    from brain.clients import Clients
    from brain.limits import Usage
    from brain.persona import situation, system_prompt
    from brain.router import Brain
    from stt.engines import CloudflareWhisper, GroqWhisper

    def problem(e: Exception) -> str:   # never the full message: it can contain part of the key
        status = getattr(e, "status_code", None)
        hints = {401: "the key was rejected", 403: "not available to your account", 404: "no such model any more: run "
                 "scripts\\list_models.py", 429: "over the free limit for now"}
        return f"{type(e).__name__}{f' (HTTP {status})' if status else ''}{f': {hints[status]}' if status in hints else ''}"

    async def ask():
        clients = Clients(cfg)
        brain = Brain(cfg, clients, Usage(DATA / "usage.json"))
        question = [{"role": "system", "content": system_prompt(cfg)},
                    {"role": "user", "content": f"[{situation(language='en')}]\n\nQuick sound check: say you're here, in five words or so."}]
        await clients.warm("groq")
        for whisper in (*GroqWhisper.all(cfg, clients), CloudflareWhisper(cfg, clients)) if "en" in say else ():
            if not whisper.ready:
                continue
            t = time.perf_counter()
            try:
                heard = await whisper.transcribe(say["en"]("What's the weather like today?"))
                report(OK, f"cloud speech-to-text ({whisper.model}): {ms(t)}, {heard.language}: {heard.text} "
                           + (f" ({whisper.left} of {whisper.allowed} left today)" if whisper.allowed else ""))
            except Exception as e:  # noqa: BLE001
                report(WARN if getattr(e, "status_code", None) == 429 else FAIL, f"cloud speech-to-text ({whisper.model}): {problem(e)}")
        for m in brain.models:
            if not clients.has_key(m.provider):
                continue
            await clients.warm(m.provider)
            t, first, text = time.perf_counter(), None, ""
            try:
                async with asyncio.timeout(20):
                    async for piece in brain.stream(m, question):
                        first, text = first or ms(t), text + piece
                report(OK if text else FAIL, f"{m.key}: first word after {first}: {' '.join(text.split())}" if text
                       else f"{m.key}: gave an empty answer")
            except Exception as e:  # noqa: BLE001
                report(WARN if getattr(e, "status_code", None) == 429 else FAIL, f"{m.key}: {problem(e)}")
        await clients.close()
    asyncio.run(ask())


def check_speech(say: dict) -> None:
    import sounddevice as sd

    for lang, speak in say.items():
        print(f"       speaking {lang} ...", flush=True)
        sd.play(speak(PHRASES.get(lang, PHRASES["en"])), 16000)
        sd.wait()


def check_mic(cfg) -> None:
    import numpy as np

    from audio.mic import Mic

    mic = Mic(cfg.get("audio.input_device", "auto"), cfg.get("audio.raw_mic", True))
    mic.open()
    print("       Say something for 3 seconds ...", flush=True)
    try:
        frames = [f[0] for _ in range(38) if (f := mic.read())]
    finally:
        mic.close()
    if not frames or not any(f.any() for f in frames):
        return report(FAIL, "the microphone sends nothing but silence. Is it muted, or blocked in Settings > Privacy & "
                            "security > Microphone?")
    loudness = sorted(float(np.sqrt(np.mean(f.astype(np.float32) ** 2))) for f in frames)
    quiet, loud = loudness[len(loudness) // 10], loudness[-3]
    good = loud > 300 and loud > quiet * 3
    report(OK if good else WARN, f"microphone level: background {quiet:.0f}, loudest {loud:.0f} "
                                 f"({'good' if good else 'no clear speech: did you say something?'})")


def check_camera(cfg) -> None:
    """Open the camera for a moment. The picture stays in memory: only its brightness and the number of faces are shown."""
    from vision.camera import Camera, NoPicture, brightness, too_dark
    from vision.faces import FaceFinder

    camera, t = Camera(int(cfg.get("camera.index", 0))), time.perf_counter()
    try:
        camera.open((640, 480))
        opened = ms(t)
        for _ in range(15):   # the first pictures are darker than the rest
            picture = camera.read()
    except NoPicture as e:
        return report(WARN, f"camera: {e.words[0]}")
    finally:
        camera.close()
    if why := too_dark(picture):
        return report(WARN, f"the camera works (on after {opened}), but it only sees {'black: is its little cover closed?' if why == 'black' else 'a very dark room'}")
    try:
        faces = len(FaceFinder(cfg.file("camera.face_finder")).find(picture))
    except NoPicture as e:
        return report(WARN, f"camera: {e.words[0]}")
    report(OK, f"the camera works (on after {opened}, brightness {brightness(picture):.0f} of 255, {faces} face{'' if faces == 1 else 's'})")


def check_camera_models(cfg) -> None:
    """These are optional: without them, only the camera features don't work."""
    for what, key in (("face finder", "face_finder"), ("face recogniser", "face_recogniser"), ("hand tracker", "hand_tracker")):
        file = cfg.file(f"camera.{key}")
        report(OK if file.exists() else WARN, f"{what}: {file.relative_to(ROOT)} ({file.stat().st_size / 1e6:.1f} MB)" if file.exists()
               else f"{what}: {file.name} is missing, so that camera feature won't work. Run scripts\\download_models.py --yes")


def main() -> int:
    ap = argparse.ArgumentParser(description="Jarvis health check")
    ap.add_argument("--brain", action="store_true", help="ask every AI model you have a key for one tiny question")
    ap.add_argument("--models", action="store_true", help="load, time and try the on-device models")
    ap.add_argument("--speak", action="store_true", help="say a sentence in each language")
    ap.add_argument("--mic", action="store_true", help="3 s microphone level test")
    ap.add_argument("--camera", action="store_true", help="look through the camera for a second")
    ap.add_argument("--mail", action="store_true", help="sign in to your Gmail and count the unread mails")
    args = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # so Hindi can be printed to a file too
    cfg = load_config()
    apply_thread_limits(cfg)
    print("Jarvis health check\n")
    check_python()
    check_packages()
    check_model_files(cfg)
    check_camera_models(cfg)
    check_devices(cfg)
    check_keys(cfg)
    check_disk()
    check_app()
    if FAIL not in results:
        if args.models or args.brain or args.speak:
            from core.perf import Booster

            Booster().on()
            say = voices(cfg)
            if args.models:
                check_models(cfg, say)
            if args.brain:
                check_brain(cfg, say)
            if args.speak:
                check_speech(say)
        if args.mic:
            check_mic(cfg)
        if args.camera:
            check_camera(cfg)
        if args.mail:
            check_mail(cfg)
    fails, warns = results.count(FAIL), results.count(WARN)
    print(f"\n{len(results)} checks: {fails} failed, {warns} warning{'' if warns == 1 else 's'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
