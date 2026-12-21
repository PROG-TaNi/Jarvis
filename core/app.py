"""Puts the pieces together and runs Jarvis in voice or text mode."""
from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from brain.clients import Clients
from brain.limits import Usage
from brain.router import Brain
from core.assistant import Assistant, Console, Killed, Quit
from core.lines import hello
from core.logging_setup import ACTION_LOGGER, log_action
from core.paths import DATA, resolve
from core.perf import Booster
from core.windows import KillSwitch
from stt.engines import CloudflareWhisper, GroqWhisper, LocalWhisper
from stt.recordings import Listener
from tools import hardware, win
from tools.camera import FEATURE_OF
from tts.feeling import FEELINGS, SAMPLES
from ui.notify import Notifier

log = logging.getLogger("jarvis")


@dataclass
class Options:
    speak: bool = False                              # text mode: also say the answers aloud
    mute: bool = False                               # voice mode: no sound
    feed: list[Path] = field(default_factory=list)   # voice mode: hear these WAV files instead of the mic
    exit_after: float | None = None                  # seconds
    background: bool = False                         # started with Windows or by the app: no window, an icon by the clock
    tray: bool = True                                # the icon by the clock


async def run_voice(cfg, options: Options) -> int:
    started = time.perf_counter()
    if not _models_present(cfg):
        return 1
    print("Waking up ...", flush=True)
    from core.friend import Friend
    from core.hub import Hub
    from core.link import Link
    from core.lookout import Lookout
    from core.settings import Settings
    from vision.eyes import Eyes

    win.use_real_pixels()
    from audio.devices import AudioKeeper
    from audio.ears import Ears
    from audio.echo import EchoGuard
    from audio.mic import FileMic, Mic
    from audio.speaker import MuteSpeaker, Speaker
    from audio.vad import Endpointer, SileroVad
    from audio.wakeword import WakeWord
    from stt.transcriber import Transcriber
    from tts.mouth import Mouth

    booster = Booster(cfg.get("performance.boost_while_answering", True))
    booster.on()
    clients = Clients(cfg)
    brain = Brain(cfg, clients, Usage(DATA / "usage.json"))
    speaker = MuteSpeaker() if options.mute else Speaker(cfg.get("audio.output_device", "auto"))
    mouth = Mouth(cfg, speaker)
    mic = FileMic(options.feed) if options.feed else Mic(cfg.get("audio.input_device", "auto"), cfg.get("audio.raw_mic", True))
    notifier = Notifier(cfg.get("safety.notifications", True))
    settings = Settings(cfg, DATA / "settings.json")
    hub = Hub(cfg, echo=None if options.background else Console(), settings=settings)

    def tell(text: str) -> None:   # e.g. that the microphone sends only silence
        print(f"  {text}", flush=True)
        if options.background:
            notifier.show(text)
        loop.call_soon_threadsafe(hub.notice, text)
    loop = asyncio.get_running_loop()
    keeper = AudioKeeper(None if options.feed else mic, None if options.mute else speaker, tell)
    local = LocalWhisper(cfg) if cfg.get("stt.fallback", "local") == "local" else None
    engines = GroqWhisper.all(cfg, clients)
    assistant = Assistant(cfg, mouth=mouth, brain=brain, clients=clients, booster=booster, notifier=notifier, console=hub,
                          transcriber=Transcriber(cfg, [*engines, CloudflareWhisper(cfg, clients)], local))
    assistant.context.listener = Listener(cfg, engines, local)
    try:
        _, _, wake, vad, _ = await asyncio.gather(
            asyncio.to_thread(keeper.open), asyncio.to_thread(mouth.load),
            asyncio.to_thread(WakeWord.from_config, cfg), asyncio.to_thread(SileroVad, cfg.file("vad.model_file")),
            asyncio.to_thread(_prepare, clients, brain))
    except RuntimeError as e:
        print(f"\nCould not start: {e}.\nCheck Settings > Privacy & security > Microphone, and that a mic is connected.")
        keeper.close()
        return 1

    assistant.ears = ears = Ears(mic, wake, Endpointer.from_config(cfg, vad), assistant.post, masked=lambda: speaker.masked,
                                 without_echo=EchoGuard(speaker), talking=lambda: speaker.busy,
                                 threshold_while_talking=cfg.get("wake_word.threshold_while_talking", None),
                                 listen_timeout_s=float(cfg.get("assistant.listen_timeout_s", 6)))
    kill = KillSwitch(cfg.get("safety.kill_switch_hotkey"), lambda: assistant.post(Killed()))
    running = asyncio.create_task(assistant.run())
    await asyncio.sleep(0)   # let it pick up the event loop before events can arrive
    _get_ready(assistant, notifier)
    has_kill_switch = kill.begin()

    eyes = Eyes(cfg, booster=booster)
    assistant.context.eyes, assistant.context.settings = eyes, settings
    cloud = _phones(cfg, assistant, settings, notifier, hub)

    # the app and the icon by the clock
    hub.attach(assistant, brain=brain, ears=ears)
    activity = hub.log_handler()
    logging.getLogger(ACTION_LOGGER).addHandler(activity)
    link = Link(hub)
    await link.start()
    lookout = Lookout(eyes, assistant, notifier, hub)
    controls = _Controls(assistant, hub, link, keeper, ears, mouth, wake, notifier, booster)
    settings.listeners.append(controls.apply)
    hub.on_command.update(pause=lambda m: controls.pause(bool(m.get("on"))), talk=lambda m: assistant.talk(),
                          quit=lambda m: assistant.post(Quit()), preview=lambda m: controls.preview(str(m.get("voice", ""))),
                          try_feeling=lambda m: controls.try_feeling(str(m.get("feeling", ""))),
                          phone_invite=lambda m: _invite(cloud), phone_remove=lambda m: cloud.remove(str(m.get("id", ""))))
    assistant.context.show_app = controls.show_app
    tray = None
    if options.tray and not options.feed:
        from ui.tray import Tray

        assets = Path(__file__).resolve().parent.parent / "ui" / "assets"
        tray = Tray({s: assets / f"tray-{s}.ico" for s in ("ready", "busy", "paused")}, hotkey=kill.hotkey if has_kill_switch else "",
                    on_open=lambda: loop.call_soon_threadsafe(controls.show_app, True),
                    on_pause=lambda on: loop.call_soon_threadsafe(controls.pause, on),
                    on_stop=lambda: assistant.post(Killed()), on_quit=lambda: assistant.post(Quit()),
                    on_pet=lambda on: loop.call_soon_threadsafe(settings.change, "app.pet", on), pet_on=lambda: bool(cfg.get("app.pet", False)),
                    on_camera=lambda feature, on: loop.call_soon_threadsafe(controls.camera, feature, on), camera_on=eyes.is_on)
        if not await asyncio.to_thread(tray.begin):
            tray = None
    controls.tray = tray
    watching = [asyncio.create_task(hub.run()), asyncio.create_task(controls.watch()), asyncio.create_task(lookout.run()), asyncio.create_task(cloud.run())]
    if not options.feed:
        watching.append(asyncio.create_task(Friend(assistant, notifier, cfg, DATA / "friend.json", quiet=lambda: hub.paused).run()))

    ears.start()
    if not options.feed:
        eyes.begin()   # sleeps, unless one of the camera features is on
    warming = asyncio.create_task(clients.warm("groq"))
    _introduce(cfg, clients, brain, mic, speaker, kill.hotkey if has_kill_switch else None, time.perf_counter() - started)
    if options.background:
        notifier.show("I'm ready. Say \"Hey Jarvis\", or click my icon by the clock to open the app.")
        if cfg.get("app.open_with_jarvis", False):
            controls.show_app(True)
        if cfg.get("app.pet", False):
            controls.apply("app.pet", True)
    elif cfg.get("assistant.greet_on_start", True) and not options.feed:
        greeting = mouth.begin()
        greeting.say(hello())
        await greeting.finished()
    booster.off()
    if options.exit_after:
        asyncio.get_running_loop().call_later(options.exit_after, assistant.post, Quit())
    try:
        await running
    finally:
        hub.send({"type": "bye"})
        for task in (warming, *watching):
            task.cancel()
        await link.close()
        logging.getLogger(ACTION_LOGGER).removeHandler(activity)
        if tray:
            tray.close()
        ears.stop()
        kill.close()
        mouth.close()
        keeper.close()
        await asyncio.to_thread(eyes.close)
        booster.off()
        await clients.close()
        log_action("shutdown")
    return 0


class _Controls:
    """What the app and the icon by the clock can do besides talking."""

    def __init__(self, assistant, hub, link, keeper, ears, mouth, wake, notifier, booster=None):
        self._a, self._hub, self._link, self._keeper, self._booster = assistant, hub, link, keeper, booster
        self._ears, self._mouth, self._wake, self._notifier = ears, mouth, wake, notifier
        self.tray = None
        self._background: set[asyncio.Task] = set()

    def show_app(self, show: bool = True) -> None:
        if not show:
            self._hub.send({"type": "hide"})
        elif self._link.clients:
            self._hub.send({"type": "show"})
        else:
            from ui.launch import start_app

            start_app()

    def pause(self, on: bool) -> None:
        """Turn the microphone off, or on again."""
        if on == self._hub.paused:
            return
        self._hub.paused = on
        if on:
            self._ears.rest()
        self._keeper.pause_mic(on)
        if self.tray:
            self.tray.paused = on
        log_action("microphone", on=not on)

    def camera(self, feature: str, on: bool) -> None:
        """Switched in the menu by the clock. The answer comes as a notification, because the app may not be open."""
        async def switch():
            self._notifier.show((await self._hub.camera(feature, on)).say[0])
        self._later(switch())

    def preview(self, name: str) -> None:
        from core.settings import voices

        voice = next((v for v in voices() if v["name"] == name), None)
        if voice:
            self._later(self._try(voice))

    def try_feeling(self, feels: str) -> None:
        """The buttons in the settings: hear how Jarvis sounds when it feels like this."""
        if feels in FEELINGS:
            self._later(self._feel(feels))

    async def _feel(self, feels: str) -> None:
        if self._booster:
            self._booster.on()
        try:
            await self._mouth.try_feeling(feels, SAMPLES[feels]).finished()
        finally:
            if self._booster and not self._a._busy:
                self._booster.off()

    async def _try(self, voice: dict) -> None:
        if self._booster:
            self._booster.on()
        try:
            loaded = await asyncio.to_thread(self._mouth.load_voice, resolve(voice["file"]))
            speech = self._mouth.try_voice(loaded, "नमस्ते, मैं जार्विस हूँ। मेरी आवाज़ कुछ ऐसी है।" if voice["language"] == "hi"
                                           else "Hello, I'm Jarvis. This is how I sound. Shall we get started?")
            await speech.finished()
        finally:
            if self._booster and not self._a._busy:
                self._booster.off()

    def apply(self, key: str, value) -> None:
        """A setting changed in the app: use it at once."""
        if key.startswith("tts.voices."):
            language = key.rsplit(".", 1)[1]
            self._later(self._switch(language, value["model_file"]))
        elif key == "tts.length_scale":
            self._mouth.set_speed(value)
        elif key == "tts.feelings":
            self._mouth.strength = float(value)
        elif key == "wake_word.threshold":
            self._wake.threshold = float(value)
        elif key == "assistant.follow_up_seconds":
            self._a._follow_up_s = float(value)
        elif key == "audio.chime":
            self._mouth.chime_on(bool(value))
        elif key == "safety.notifications":
            self._notifier._enabled = bool(value)
        elif key == "app.pet":
            if value:   # when it's switched off, it sees that itself, and leaves
                from ui.launch import start_pet

                start_pet()
        elif key == "camera.lock_after_s":
            self._a.context.eyes.set_limit(value)
        elif key in FEATURE_OF:
            self._a.context.eyes.set(FEATURE_OF[key], value)

    async def _switch(self, language: str, model_file: str) -> None:
        voice = await asyncio.to_thread(self._mouth.load_voice, resolve(model_file))
        self._mouth.use_voice(language, voice)

    def _later(self, work) -> None:
        task = asyncio.create_task(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def watch(self) -> None:
        """Keep the icon by the clock showing what Jarvis is doing."""
        tips = {"paused": "Jarvis: not listening", "ready": "Jarvis: say \"Hey Jarvis\""}
        while True:
            if self.tray:
                state = self._hub._status()[0]
                look = "paused" if state == "paused" else "ready" if state == "idle" else "busy"
                camera = self._a.context.eyes.status["reason"]
                self.tray.show(look, tips.get(look, f"Jarvis: {state}") + (f"\nCamera on: {camera}" if camera else ""))
            await asyncio.sleep(0.3)


async def run_text(cfg, options: Options) -> int:
    """Type to Jarvis. Same brain, tools and memory as voice mode, without the microphone."""
    if options.speak and not _models_present(cfg):
        return 1
    win.use_real_pixels()
    booster = Booster(cfg.get("performance.boost_while_answering", True))
    booster.on()   # waiting for you to type costs nothing, so there is no need to slow down again
    clients = Clients(cfg)
    brain = Brain(cfg, clients, Usage(DATA / "usage.json"))
    keeper = None
    if options.speak:
        from audio.devices import AudioKeeper
        from audio.speaker import MuteSpeaker, Speaker
        from tts.mouth import Mouth

        speaker = MuteSpeaker() if options.mute else Speaker(cfg.get("audio.output_device", "auto"))
        mouth = Mouth(cfg, speaker)
        keeper = AudioKeeper(None, None if options.mute else speaker)
        await asyncio.gather(asyncio.to_thread(keeper.open), asyncio.to_thread(mouth.load))
    else:
        from tts.mouth import NoMouth

        mouth = NoMouth()
    lines = _typed_lines()
    assistant = Assistant(cfg, mouth=mouth, brain=brain, clients=clients, typed=lines.get)
    assistant.context.listener = Listener(cfg, GroqWhisper.all(cfg, clients), LocalWhisper(cfg))
    eyes = _eyes_for_text(cfg, assistant, booster)
    watching = asyncio.create_task(eyes[1].run())
    running = asyncio.create_task(assistant.run())
    await asyncio.sleep(0)
    _get_ready(assistant)
    kill = KillSwitch(cfg.get("safety.kill_switch_hotkey"), lambda: assistant.post(Killed()))
    has_kill_switch = kill.begin()
    await asyncio.to_thread(_prepare, clients, brain)
    await clients.warm("groq")
    print(f"Type to Jarvis. An empty line or \"exit\" quits."
          f"{f' {kill.hotkey.title()} stops whatever it is doing.' if has_kill_switch else ''}")
    try:
        while True:
            print("\n> ", end="", flush=True)
            text = await lines.get()
            if text is None or text.strip().lower() in ("", "exit", "quit", "bye"):
                break
            await assistant.typed(text.strip())
    finally:
        assistant.post(Quit())
        await asyncio.wait([running], timeout=3)
        kill.close()
        watching.cancel()
        await asyncio.to_thread(eyes[0].close)
        mouth.close()
        if keeper:
            keeper.close()
        await clients.close()
    return 0


def _eyes_for_text(cfg, assistant, booster):
    """The camera in --text mode. Features that work by themselves start switched off: the Jarvis in the background has those."""
    from core.lookout import Lookout
    from core.settings import Settings
    from ui.notify import NoNotifier
    from vision.eyes import Eyes

    class Notes(NoNotifier):
        def show(self, text: str) -> None:
            print(f"        ({text})", flush=True)

    for key in FEATURE_OF:
        cfg.set(key, False)
    eyes = Eyes(cfg, booster=booster)
    assistant.context.eyes, assistant.context.settings = eyes, Settings(cfg, DATA / "settings.json")
    return eyes, Lookout(eyes, assistant, Notes())


def _phones(cfg, assistant, settings, notifier, hub):
    """The line to your phones, and reminders, which ring here and there."""
    from core.cloud import Cloud
    from tools.reminders import ring_words

    cloud = Cloud(cfg, assistant, DATA, settings, notifier)
    cloud.watch()
    cloud.tidy()

    def ring(item: dict) -> None:
        words = ring_words(item)
        assistant.announce(words)
        notifier.show(words[0])
    assistant.context.ring = ring
    assistant.context.reminders.plan()
    hub.cloud = cloud
    cloud.listeners.append(lambda: hub.send({"type": "phone", "item": cloud.status()}))
    return cloud


async def _invite(cloud) -> dict:
    return {"type": "phone_code", "item": await cloud.invite()}


def _models_present(cfg) -> bool:
    missing = [name for name, file in cfg.model_files().items() if not file.exists()]
    if missing:
        print(f"Some of Jarvis's model files are missing ({', '.join(missing)}). Download them with:\n"
              f"  .venv\\Scripts\\python scripts\\download_models.py --yes")
    return not missing


def _prepare(clients: Clients, brain: Brain) -> None:
    """Load the AI client library now: it takes a second, which the first answer shouldn't have to wait for."""
    for provider in {m.provider for m in brain.models}:
        if clients.has_key(provider):
            clients.get(provider)
            clients.went_cold(provider)


def _get_ready(assistant: Assistant, notifier: Notifier | None = None) -> None:
    """The first time, these take a second or two each. Do them in the background now."""
    context = assistant.context
    assistant.gate.prepare(context.apps.load, hardware.volume, hardware.brightness, win.focused_element, context.backups.tidy)
    if notifier:
        notifier.load()


def _typed_lines() -> asyncio.Queue:
    """Lines typed in the window, then None at the end. Reading happens on its own thread, so it can't block Jarvis."""
    lines: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def read() -> None:
        for text in sys.stdin:
            loop.call_soon_threadsafe(lines.put_nowait, text)
        loop.call_soon_threadsafe(lines.put_nowait, None)

    threading.Thread(target=read, name="keyboard", daemon=True).start()
    return lines


def _introduce(cfg, clients, brain, mic, speaker, hotkey: str | None, seconds: float) -> None:
    ready = [m for m in brain.models if clients.has_key(m.provider)]
    missing = [p for p in cfg.get("brain.order") if not clients.has_key(p)]
    print(f"\nJarvis is ready ({seconds:.1f} s). Say \"Hey Jarvis\".\n"
          f"  Microphone: {mic.name}\n  Speaker:    {speaker.name}\n"
          f"  Brain:      {ready[0].id if ready else 'NO API KEY YET: add GROQ_API_KEY to .env'}"
          f"{f', with {len(ready) - 1} backups' if len(ready) > 1 else ''}"
          f"{f' (no key yet for {chr(32).join(missing)})' if missing and ready else ''}\n"
          f"  {hotkey.title() if hotkey else 'THE KILL SWITCH HOTKEY IS TAKEN BY ANOTHER PROGRAM. Ctrl+C'}"
          f" stops Jarvis at once. Ctrl+C here quits.\n", flush=True)
    log_action("startup", mode="voice", mic=mic.name, speaker=speaker.name, kill_switch=bool(hotkey))
