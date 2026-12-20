"""Kill switch, single instance, canned lines, echo filter and device choice. Nothing is played or pressed."""
import ctypes
import sys
import threading
import time
from datetime import datetime

import numpy as np
import pytest

from audio import devices
from audio.echo import EchoFilter, EchoGuard
from core.lines import _LINES, hello, line

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@windows_only
def test_parse_hotkey():
    from core.windows import parse_hotkey
    assert parse_hotkey("Ctrl + Alt + J") == (0x3, ord("J")) and parse_hotkey("win+shift+f9") == (0xC, 0x78)
    for bad in ("j", "ctrl+", "ctrl+alt+enter", "foo+j"):
        with pytest.raises(ValueError):
            parse_hotkey(bad)


@windows_only
def test_kill_switch_fires_every_time_even_if_a_handler_fails():
    from core.windows import WM_HOTKEY, KillSwitch
    presses = threading.Semaphore(0)
    count = []

    def pressed():
        count.append(1)
        presses.release()
        if len(count) == 1:
            raise RuntimeError("handler bug")

    k = KillSwitch("ctrl+alt+shift+f11", pressed)   # not the real one: Jarvis may be running right now
    assert k.begin() and k.active
    taken = KillSwitch("ctrl+alt+shift+f11", pressed)
    assert not taken.begin()                        # a hotkey that is already taken is reported, not ignored
    for _ in range(2):
        ctypes.windll.user32.PostThreadMessageW(k._thread_id, WM_HOTKEY, 1, 0)   # what Windows does on a key press
        assert presses.acquire(timeout=2)
    k.close()
    assert not k.active


@windows_only
def test_only_one_instance():
    from core.windows import only_instance
    first = only_instance("JarvisTestInstance")
    assert first and only_instance("JarvisTestInstance") is None
    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(first))


def test_lines():
    assert line("limit", "en", 40) == "That's the free limit used up for now. Try me again in a minute. The Guide in my app shows how to get more."
    assert "2 hours" in line("limit", "en", 7000) and "5 मिनट" in line("limit", "hi", 290)
    assert all("{" not in line(name, lang) for name in _LINES for lang in ("en", "hi"))
    assert hello(datetime(2026, 1, 1, 9)).startswith("Good morning") and hello(datetime(2026, 1, 1, 23)).startswith("Good evening")


# --- echo cancellation ----------------------------------------------------------------------

def room_echo(x, rng):
    """A small speaker in a small room."""
    h = rng.normal(0, 0.06, 3200) * np.exp(-np.arange(3200) / 700)
    h[12], h[40], h[90] = 0.8, 0.4, -0.3
    return np.convolve(x, h)[:len(x)]


def power(x):
    return float(np.mean(np.asarray(x, float) ** 2))


def test_echo_filter_removes_jarvis_but_keeps_you(say):
    rng = np.random.default_rng(2)
    jarvis = np.concatenate([say("Canberra is the capital, though most people guess Sydney, which is bigger and louder. "
                                 "The two cities argued about it for years, so they built a new one in between."), np.zeros(4000)])
    jarvis = jarvis[:len(jarvis) // 1280 * 1280]
    echo = room_echo(np.concatenate([np.zeros(300), jarvis])[:len(jarvis)], rng) * 0.5
    out = EchoFilter().process(jarvis, (echo + rng.normal(0, 10, len(echo))).astype(np.int16))
    late = slice(32000, 80000)
    assert power(echo[late]) / power(out[late]) > 10 ** 0.8   # at least 8 dB quieter after two seconds
    you = rng.normal(0, 1000, 12800).astype(np.int16)         # with nothing playing, you come through untouched
    assert np.array_equal(EchoFilter().process(np.zeros(12800), you), you)


def test_hey_jarvis_is_heard_while_jarvis_is_talking(say, wake_files):
    from audio.wakeword import WakeWord
    rng = np.random.default_rng(4)
    jarvis = say("The two cities argued about it for years, so they built a new one in between, and that is how a sheep "
                 "paddock became the seat of government. Parliament moved there in nineteen twenty seven.").astype(float)
    you = say("हे जार्विस", "hi").astype(float)                # a different voice from the one that is talking
    you *= np.sqrt(power(jarvis) / power(you))
    echo = room_echo(np.concatenate([np.zeros(300), jarvis])[:len(jarvis)], rng)
    echo *= np.sqrt(power(jarvis) / power(echo)) * 1.4        # Jarvis is louder at the mic than you are
    n = (64000 + len(you) + 12000) // 1280 * 1280
    mic = echo[:n] + rng.normal(0, 10, n)
    mic[64000:64000 + len(you)] += you
    wake = WakeWord(*wake_files)

    def best(audio):
        wake.reset()
        return max(wake.score(audio[i:i + 1280]) for i in range(0, n, 1280))
    mic = (mic * 0.4).clip(-32768, 32767).astype(np.int16)
    heard = best(EchoFilter().process(jarvis[:n], mic))
    assert heard > 0.3 and heard > best(mic)                  # the made-up voices differ a little each time


class FakeSpeaker:
    session, start = 1, 0.0

    def position(self, t):
        return None if self.start is None else round((t - self.start) * 22050)

    def played(self, at, n):
        self.asked.append((at, n))
        return np.zeros(n, np.int16)

    def __init__(self):
        self.asked = []


def test_echo_guard_counts_samples_and_realigns_on_a_new_session():
    s = FakeSpeaker()
    guard = EchoGuard(s)
    frame = np.zeros(1280, np.int16)
    for i, wobble in enumerate((0, 0.004, -0.003)):   # callback times wobble; sample counting doesn't
        guard(frame, 1.0 + i * 0.08 + wobble)
    first = s.asked[0][0]
    assert [a for a, _ in s.asked] == [first, first + 1764, first + 3528]
    s.session, s.start = 2, 5.0
    guard(frame, 5.5)
    assert s.asked[-1][0] == round((5.5 - 0.08 + guard.LEAD_S - 5.0) * 22050)
    s.start = None
    assert guard(frame, 6.0) is frame   # speaker stopped: nothing to remove


# --- devices ------------------------------------------------------------------------------------

@pytest.fixture
def mics(monkeypatch):
    def setup(names, default):
        monkeypatch.setattr(devices, "_wasapi_devices", lambda kind: (list(enumerate(names)), default))
    return setup


def test_choose_mic(mics):
    array, headset = "Microphone Array (Intel)", "Headset (AirBass Headphone Hands-Free)"
    mics([array, headset], 0)
    assert devices.choose("input", "auto") == (0, array)
    mics([array, headset], 1)                       # a Bluetooth headset connected and became the default
    assert devices.choose("input", "auto") == (0, array)
    assert devices.choose("input", "airbass") == (1, headset)   # unless you ask for it
    assert devices.choose("input", "not connected") == (0, array)
    mics([headset], 0)
    assert devices.choose("input", "auto") == (0, headset)      # or it's all there is
    mics(["Headphones (AirBass Headphone)", "Speakers (Realtek)"], 0)
    assert devices.choose("output", "auto")[0] == 0             # for the speaker, follow Windows


class FakeStream:
    kind = "test stream"

    def __init__(self):
        self.opened = self.closed = 0
        self.silent = self.dead = 0.0
        self.sound = True

    def open(self):
        self.opened += 1
        self.silent = 0.0

    def close(self):
        self.closed += 1

    def silent_for(self):
        return self.silent

    def dead_for(self):
        return self.dead

    def hearing(self):
        return self.sound


@windows_only
def test_keeper_reopens_a_stalled_mic_and_mentions_a_dead_one(monkeypatch):
    import sounddevice as sd
    monkeypatch.setattr(sd, "_terminate", lambda: None)
    monkeypatch.setattr(sd, "_initialize", lambda: None)
    mic, told = FakeStream(), []
    keeper = devices.AudioKeeper(mic, None, told.append)
    keeper.open()

    def until(condition):
        end = time.time() + 6
        while not condition() and time.time() < end:
            time.sleep(0.02)
        assert condition()
    assert mic.opened == 1
    mic.silent = 10.0
    until(lambda: mic.opened == 2)
    mic.dead, mic.sound = 20.0, False
    until(lambda: told)
    assert mic.opened == 3 and "pure silence" in told[0]   # reopened once in case that helps, then said so
    mic.dead = 0.0                                         # only just reopened: that alone isn't good news
    time.sleep(1.2)
    assert len(told) == 1
    mic.sound = True
    until(lambda: len(told) == 2)
    assert told[1] == "I can hear again."
    keeper.close()
    assert mic.closed == mic.opened


def test_mic_tells_pure_silence_from_a_quiet_room(monkeypatch):
    import sounddevice as sd

    from audio.mic import FRAME, Mic

    class Stream:
        def __init__(self, **options):
            self.options = options

        def start(self): ...

    clock = [100.0]
    monkeypatch.setattr("audio.mic.time.perf_counter", lambda: clock[0])
    monkeypatch.setattr(sd, "InputStream", Stream)
    monkeypatch.setattr(devices, "wasapi", lambda raw=False: object())
    monkeypatch.setattr(devices, "choose", lambda kind, wanted: (3, "Microphone Array"))
    nothing, hiss = np.zeros((FRAME, 1), np.int16), np.ones((FRAME, 1), np.int16)
    mic = Mic()
    mic.open()
    assert mic.name == "Microphone Array" and mic.dead_for() == 0 and not mic.hearing()
    clock[0] += 11
    mic._on_audio(nothing, FRAME, None, None)
    assert mic.silent_for() == 0 and mic.dead_for() == 11 and not mic.hearing()
    mic._on_audio(hiss, FRAME, None, None)
    assert mic.dead_for() == 0 and mic.hearing()
    clock[0] += 30
    monkeypatch.setattr(devices, "choose", lambda kind, wanted: None)   # no WASAPI device, so no raw mode either:
    mic.open()                                                         # zeros may just mean a quiet room
    clock[0] += 60
    assert mic.name == "Windows default" and mic.dead_for() == 0


def test_keeper_reports_a_missing_mic():
    class Broken(FakeStream):
        def open(self):
            raise RuntimeError("no usable microphone")
    with pytest.raises(RuntimeError, match="no usable microphone"):
        devices.AudioKeeper(Broken()).open()


def test_the_taskbar_button_is_jarvis_and_not_python(caplog):
    import ctypes

    import win32con
    import win32gui
    from win32com.propsys import propsys, pscon

    from ui.app import winfx
    from ui.launch import APP_ID, ICON
    kind = win32gui.WNDCLASS()
    kind.lpszClassName, kind.hIcon, kind.lpfnWndProc = "JarvisIconTest", win32gui.LoadIcon(0, win32con.IDI_APPLICATION), {}
    win32gui.RegisterClass(kind)
    window = win32gui.CreateWindow("JarvisIconTest", "test", 0, 0, 0, 10, 10, 0, 0, 0, None)     # never shown
    try:
        blank = win32gui.GetClassLong(window, win32con.GCL_HICON)
        winfx.taskbar_button(window, APP_ID, "Jarvis", ICON, "jarvis.exe")
        assert win32gui.GetClassLong(window, win32con.GCL_HICON) not in (0, blank)
        assert ctypes.windll.user32.GetClassLongPtrW(ctypes.c_void_p(window), win32con.GCL_HICONSM)
        store = propsys.SHGetPropertyStoreForWindow(window, propsys.IID_IPropertyStore)
        assert store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == APP_ID
        assert store.GetValue(pscon.PKEY_AppUserModel_RelaunchIconResource).GetValue().endswith("jarvis.ico,0") and not caplog.records
    finally:
        win32gui.DestroyWindow(window)


def test_the_start_menu_entry_belongs_to_the_window(tmp_path):
    from win32com.propsys import propsys, pscon

    from ui import launch
    link = launch._make(tmp_path / "Jarvis.lnk", "app.pyw", about="a test", app_id=launch.APP_ID)
    store = propsys.SHGetPropertyStoreFromParsingName(str(link), None, 0, propsys.IID_IPropertyStore)
    assert store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == launch.APP_ID
