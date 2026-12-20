"""Choosing the microphone and speaker, and keeping them alive.

Windows' default device changes whenever headphones are plugged in or a
Bluetooth speaker connects, and streams die when the laptop sleeps. AudioKeeper
notices both and reopens the streams, so Jarvis never goes quietly deaf.

Windows audio is fussy about threads, so one thread (the keeper) loads the audio
library and does all the opening and closing.
"""
from __future__ import annotations

import logging
import re
import sys
import threading
import time

log = logging.getLogger("jarvis.audio")

_BLUETOOTH = re.compile(r"hands-free|^headset \(|bluetooth", re.I)
_BUILT_IN = re.compile(r"microphone array|digital microphone|internal microphone", re.I)
_RAW = 1   # PortAudio's eStreamOptionRaw


def wasapi(raw: bool = False):
    """Low-latency Windows audio, shared with other apps, at whatever sample rate we ask for."""
    import sounddevice as sd

    settings = sd.WasapiSettings(auto_convert=True)
    if raw:
        try:
            settings._streaminfo.streamOption = _RAW   # no public option for this in sounddevice yet
        except (AttributeError, TypeError):
            log.info("raw microphone mode is not available in this sounddevice version")
    return settings


def _wasapi_devices(kind: str) -> tuple[list[tuple[int, str]], int]:
    """([(index, name)], default index or -1) for 'input' or 'output'."""
    import sounddevice as sd

    for n, api in enumerate(sd.query_hostapis()):
        if api["name"] == "Windows WASAPI":
            found = [(i, d["name"]) for i, d in enumerate(sd.query_devices())
                     if d["hostapi"] == n and d[f"max_{kind}_channels"] > 0]
            return found, api[f"default_{kind}_device"]
    return [], -1


def choose(kind: str, wanted: str | None) -> tuple[int, str] | None:
    """Pick a device: part of a name, or "auto". Returns (index, name), or None for PortAudio's default."""
    devices, default = _wasapi_devices(kind)
    wanted = (wanted or "auto").strip()
    if wanted.lower() != "auto":
        for i, name in devices:
            if wanted.lower() in name.lower():
                return i, name
        log.warning("%s device %r is not connected; using the Windows default", kind, wanted)
    current = next(((i, n) for i, n in devices if i == default), None)
    if kind == "input" and current and _BLUETOOTH.search(current[1]):
        built_in = next(((i, n) for i, n in devices if _BUILT_IN.search(n)), None)
        if built_in:
            log.info("using the laptop's own mic, so %s keeps its music quality", current[1])
            return built_in
    return current


def speakers_muted() -> bool:
    from pycaw.pycaw import AudioUtilities

    volume = AudioUtilities.GetSpeakers().EndpointVolume
    return bool(volume.GetMute()) or volume.GetMasterVolumeLevelScalar() < 0.02


def _use_shared_com() -> None:
    """Set up this thread's Windows COM so that other threads may use the audio streams it opens."""
    if "comtypes" in sys.modules:
        sys.modules["comtypes"].CoInitializeEx(0)
    else:
        sys.coinit_flags = 0   # comtypes does it while being imported, in the mode given here (0 = multithreaded)
        import comtypes  # noqa: F401


class AudioKeeper(threading.Thread):
    """Opens the mic and speaker, then reopens them when Windows' defaults change or the mic stalls."""

    STALL_S = 3.0
    DEAD_S = 10.0

    def __init__(self, mic=None, speaker=None, tell=lambda text: None):
        super().__init__(name="audio-keeper", daemon=True)
        self._mic, self._speaker = mic, speaker
        self._tell = tell   # shows a message to the user
        self._streams = [s for s in (speaker, mic) if s]
        self._changed = threading.Event()
        self._opened = threading.Event()
        self._error: Exception | None = None
        self._quit = False
        self._paused = self._mic_off = False

    def open(self) -> None:
        """Start, and wait until both are open. Raises if one of them can't be."""
        self.start()
        if not self._opened.wait(20):
            raise RuntimeError("Windows audio did not respond")
        if self._error:
            raise self._error

    def close(self) -> None:
        self._quit = True
        self._changed.set()
        if self.is_alive():
            self.join(3)

    def pause_mic(self, paused: bool) -> None:
        """Close the microphone (Windows then shows it isn't in use), or open it again."""
        self._paused = paused
        self._changed.set()

    def run(self) -> None:
        try:
            _use_shared_com()
            for s in self._streams:
                s.open()
        except Exception as e:  # noqa: BLE001
            self._error = e
        self._opened.set()
        if not self._error:
            if self._speaker:
                self._warn_if_muted()
            watcher = self._watch_defaults()
            try:
                self._keep()
            finally:
                if watcher:
                    watcher[0].UnregisterEndpointNotificationCallback(watcher[1])
        for s in self._streams:
            s.close()

    def _keep(self) -> None:
        wait, dead = 1.0, 0   # dead: 0 = the mic is fine, 1 = reopened it in case that helps, 2 = told you
        while not self._quit:
            changed = self._changed.wait(wait)
            if self._quit:
                return
            if self._mic and self._paused != self._mic_off:
                self._changed.clear()
                self._mic_off = self._paused
                try:
                    self._mic.close() if self._paused else self._mic.open()
                    log.info("microphone %s", "paused" if self._paused else "on again")
                except Exception as e:  # noqa: BLE001
                    log.warning("could not open the microphone again: %s", e)
                    self._mic_off, wait = True, 2.0   # try again shortly
                continue
            why = ""
            if self._mic_off:
                if changed:
                    time.sleep(0.8)
                    self._changed.clear()
                    if self._speaker:
                        self._reopen(only=self._speaker)
                wait = 1.0
                continue
            if changed:
                time.sleep(0.8)   # Windows sends a burst of these while a headset connects
                self._changed.clear()
                why = "device change"
            elif self._mic and self._mic.silent_for() > self.STALL_S:
                why = "the mic stopped sending"
            elif self._mic and self._mic.dead_for() > self.DEAD_S and dead < 2:
                dead += 1
                if dead == 1:
                    why = "the mic is sending pure silence"
                else:
                    self._tell("I can't hear anything: your microphone is sending pure silence. Is it muted, or blocked "
                               "in Settings > Privacy & security > Microphone?")
            elif dead and self._mic.hearing():
                if dead == 2:
                    self._tell("I can hear again.")
                dead = 0
            if why:
                log.info("reopening audio (%s)", why)
                wait = 1.0 if self._reopen() else min(wait * 2, 30)
            else:
                wait = 1.0

    def _reopen(self, only=None) -> bool:
        import sounddevice as sd

        streams = [only] if only else self._streams
        for s in streams:
            s.close()
        try:
            sd._terminate()    # PortAudio only looks for new devices when it starts up
            sd._initialize()
        except Exception as e:  # noqa: BLE001
            log.warning("could not rescan audio devices: %s", e)
        ok = True
        for s in streams:
            try:
                s.open()
            except Exception as e:  # noqa: BLE001
                ok = False
                log.warning("could not open the %s, will retry: %s", s.kind, e)
        return ok

    def _warn_if_muted(self) -> None:
        try:
            if speakers_muted():
                self._tell("Your speakers are muted, so you won't hear me until you turn them up.")
        except Exception as e:  # noqa: BLE001
            log.debug("could not check the speaker volume: %s", e)

    def _watch_defaults(self):
        """Ask Windows to tell us when a default device changes. Returns what must be kept alive."""
        try:
            from pycaw.callbacks import MMNotificationClient
            from pycaw.pycaw import AudioUtilities

            changed = self._changed

            class Watcher(MMNotificationClient):
                def on_default_device_changed(self, flow, flow_id, role, role_id, default_device_id):
                    if role_id != 2:   # 2 = the "communications" default, which we don't use
                        changed.set()

            enumerator, client = AudioUtilities.GetDeviceEnumerator(), Watcher()
            enumerator.RegisterEndpointNotificationCallback(client)
            return enumerator, client
        except Exception as e:  # noqa: BLE001
            log.warning("can't watch for audio device changes: %s", e)
            return None
