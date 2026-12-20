"""The app's side: Jarvis's messages turned into the lists and values the screens show."""
import pytest

pytest.importorskip("PySide6.QtCore")

from PySide6.QtCore import QCoreApplication

from ui.app import demo
from ui.app.bridge import Bridge
from ui.app.models import ItemModel


@pytest.fixture(scope="module")
def qt():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def bridge(qt):
    b = Bridge(demo=True)
    b._demo = False   # read messages as if Jarvis sent them, but never connect or start anything
    b.toasts = []
    b.toast.connect(b.toasts.append)
    yield b
    b.deleteLater()


def test_the_key_file_gets_lines_for_new_services_and_keeps_the_rest(bridge, tmp_path, monkeypatch):
    from ui.app import bridge as module
    opened = []
    monkeypatch.setattr(module, "ROOT", tmp_path), monkeypatch.setattr(module.subprocess, "Popen", lambda command: opened.append(command))
    (tmp_path / ".env.example").write_text("# Keys\n\n# Groq\nGROQ=\n\n# Cloud, two lines\nCF_ID=\nCF_KEY=\n", encoding="utf-8")
    (tmp_path / ".env").write_text("# mine\nGROQ=secret", encoding="utf-8")
    bridge.openKeys(), bridge.openKeys()
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "# mine\nGROQ=secret\n\n# Cloud, two lines\nCF_ID=\nCF_KEY=\n"     # added once
    assert opened == [["notepad.exe", str(tmp_path / ".env")]] * 2


def rows(model, role="id"):
    return [model.get(i)[role] for i in range(model.count)]


def test_a_list_model_keeps_order_limits_and_updates_in_place(qt):
    m = ItemModel(["text"], newest_first=True, limit=3)
    m.reset([{"id": n, "text": str(n)} for n in range(5)])          # oldest first, as Jarvis sends them
    assert rows(m) == [4, 3, 2]
    m.upsert({"id": 3, "text": "changed"})
    assert rows(m) == [4, 3, 2] and m.get(1)["text"] == "changed"
    m.upsert({"id": 9, "text": "new"})
    assert rows(m) == [9, 4, 3]
    m.remove(4)
    assert rows(m) == [9, 3] and m.get(7) is None
    chat = ItemModel(["text"], limit=2)
    for n in range(3):
        chat.upsert({"id": n, "text": ""})
    assert rows(chat) == [1, 2]


def test_a_snapshot_fills_every_screen(bridge):
    snap = demo.snapshot()
    bridge.receive(snap)
    assert bridge.connected and bridge.state == snap["status"]["state"]
    assert bridge.chatModel.count == len(snap["chat"]) and rows(bridge.chatModel) == [c["id"] for c in snap["chat"]]
    newest = max(snap["tasks"], key=lambda t: t["started"])
    assert bridge.taskModel.count == len(snap["tasks"]) and rows(bridge.taskModel)[0] == newest["id"]
    assert rows(bridge.documentModel) == [d["id"] for d in snap["documents"]]     # newest first, as sent
    assert bridge.runningTasks == sum(t["status"] in ("running", "waiting") for t in snap["tasks"])
    timer = bridge.timerModel.get(0)
    assert timer["remaining"] == snap["timers"][0]["left"]                       # "left" is a word QML keeps for itself
    usage = bridge.usageModel.get(1)
    assert usage["modelName"] == snap["usage"][0]["model"].split("/")[-1]   # short: "gpt-oss-120b"
    assert bridge.usageModel.get(0)["alert"] == "limit"                      # the one that's used up comes first
    assert bridge.voiceModel.count == len(snap["settings"]["voices"]) and "voices" not in bridge.settings
    first = bridge.activityModel.get(0)
    assert first["day"] and first["time"]


def test_live_messages_update_what_is_shown(bridge):
    bridge.receive(demo.snapshot())
    bridge.receive({"type": "status", "item": {"state": "thinking", "text": "Thinking…", "level": 0.2}})
    assert (bridge.state, bridge.stateText, bridge.level) == ("thinking", "Thinking…", 0.2)
    bridge.receive({"type": "chat", "item": {"id": "c99", "who": "jarvis", "text": "Hello", "at": 1.0, "meta": ""}})
    bridge.receive({"type": "chat", "item": {"id": "c99", "who": "jarvis", "text": "Hello there", "at": 1.0, "meta": ""}})
    assert bridge.chatModel.get(bridge.chatModel.count - 1)["text"] == "Hello there"
    bridge.receive({"type": "chat_cleared"})
    assert bridge.chatModel.count == 0
    bridge.receive({"type": "question", "item": {"text": "Shut down?", "until": 0, "seconds": 10}})
    assert bridge.question["text"] == "Shut down?"
    bridge.receive({"type": "question", "item": None})
    assert bridge.question is None
    bridge.receive({"type": "tasks", "items": []})
    assert bridge.taskModel.count == 0 and bridge.runningTasks == 0
    bridge.receive({"type": "task", "item": {"id": "t1", "title": "x", "status": "running", "started": 1}})
    assert bridge.runningTasks == 1
    bridge.receive({"type": "pulse", "timers": [{"id": "timer1", "label": "tea", "total": 600, "left": 30}],
                    "health": {"cpu": 0.7}})
    assert bridge.timerModel.get(0)["remaining"] == 30 and bridge.cpuHistory[-1] == 0.7
    bridge.receive({"type": "settings", "item": {"speed": 1.2}})
    assert bridge.settings == {"speed": 1.2}
    bridge.receive({"type": "error", "text": "That setting can't be changed"})
    assert bridge.toasts == ["That setting can't be changed"]


def test_jarvis_saying_bye_means_the_app_does_not_start_it_again_by_itself(bridge):
    bridge.receive(demo.snapshot())
    bridge.receive({"type": "bye"})
    assert bridge._said_bye
    bridge._on_disconnected()
    assert not bridge.connected and bridge.state == "asleep"


def test_only_web_links_are_opened(bridge, monkeypatch):
    opened = []

    class Desktop:
        @staticmethod
        def openUrl(url):
            opened.append(url.toString())

    monkeypatch.setattr("ui.app.bridge.QDesktopServices", Desktop)
    bridge.openUrl("https://console.groq.com/keys")
    bridge.openUrl("file:///C:/Windows/System32/cmd.exe")
    bridge.openUrl("javascript:alert(1)")
    assert opened == ["https://console.groq.com/keys"]


def _row(name, provider="groq", **more):
    return {"key": name, "provider": provider, "model": name, "used": 5, "limit": 100, "has_key": True, "resting_s": 0, "why": ""} | more


@pytest.mark.parametrize("row, alert", [
    (_row("fine"), ""), (_row("last one left", used=99), ""),
    (_row("used up", used=100), "limit"), (_row("out of words", why="limit", resting_s=432), "limit"),
    (_row("busy this minute", why="limit", resting_s=60), ""), (_row("not answering", why="down", resting_s=3600), ""),
    (_row("refused", why="bad_key", resting_s=86400), "key"), (_row("no key", has_key=False, used=100), ""), (_row("no limit known", limit=None), "")])
def test_when_a_model_gets_a_warning_sign(bridge, row, alert):
    bridge.receive({"type": "usage", "items": [row]})
    assert bridge.usageModel.get(0)["alert"] == alert


def test_the_sign_opens_the_key_page_of_that_service(bridge, monkeypatch):
    opened = []
    monkeypatch.setattr("ui.app.bridge.QDesktopServices", type("Desktop", (), {"openUrl": staticmethod(lambda url: opened.append(url.toString()))}))
    names = ["groq", "cloudflare", "gemini", "openrouter", "speech"]
    bridge.receive({"type": "usage", "items": [_row(f"m {n}", n, used=100) for n in names]})
    for n in range(5):
        bridge.openKeyPage(bridge.usageModel.get(n)["service"])
    assert [u.split("/")[2] for u in opened] == ["console.groq.com", "dash.cloudflare.com", "aistudio.google.com", "openrouter.ai", "console.groq.com"]
    bridge.openKeyPage("something else")
    assert len(opened) == 5


def test_the_limits_are_updated_in_place(bridge):
    resets, changes = [], []
    bridge.usageModel.modelReset.connect(lambda: resets.append(1))
    bridge.usageModel.dataChanged.connect(lambda a, b: changes.append(a.row()))
    for left in (700, 699, 698, 640):   # it counts down every second, but only the minute is shown
        bridge.receive({"type": "usage", "items": [_row("a", used=1), _row("b", why="limit", resting_s=left)]})
    assert len(resets) == 1 and changes == [0] and bridge.usageModel.get(0)["resting_s"] == 660


def test_after_a_change_the_app_offers_to_restart_jarvis_itself(bridge, monkeypatch):
    from ui.app import bridge as module
    sent, started, alive = [], [], [True]
    monkeypatch.setattr(bridge, "_send", lambda m: sent.append(m) or True), monkeypatch.setattr(module, "_alive", lambda pid: alive[0])
    monkeypatch.setattr("ui.launch.start_jarvis", lambda: started.append(1)), monkeypatch.setattr(module, "_started", lambda pid: 1000.0)
    monkeypatch.setattr(module, "_changed_at", lambda: 900.0)
    snap = demo.snapshot()
    snap["info"] = snap["info"] | {"pid": 4321}
    bridge.receive(snap)
    assert not bridge.outdated
    monkeypatch.setattr(module, "_changed_at", lambda: 2000.0)   # a key was pasted, or a feature was added
    bridge._look_for_changes()
    assert bridge.outdated
    bridge.restartJarvis(), bridge.restartJarvis()
    assert sent == [{"cmd": "quit"}] and bridge.restarting
    bridge.receive({"type": "bye"}), bridge._on_disconnected(), bridge._restart_step()
    assert not started                                             # the old one is still finishing
    alive[0] = False
    bridge._restart_step()
    assert started == [1] and bridge.waking and not bridge.restarting and not bridge.outdated


def test_the_window_and_the_pet_make_way_for_newer_ones_when_jarvis_comes_back(bridge, monkeypatch):
    import time

    from ui.app import bridge as module
    renewed, changed = [], [bridge._born - 10]
    bridge.renew.connect(lambda: renewed.append(1)), monkeypatch.setattr(module, "_screens_changed_at", lambda: changed[0])

    def jarvis(pid):
        snap = demo.snapshot()
        bridge.receive(snap | {"info": snap["info"] | {"pid": pid}})
    jarvis(1), jarvis(2)                                 # a restart without new files: the same window stays
    assert not renewed
    changed[0] = time.time()
    jarvis(2)                                            # new files, but it's still the same Jarvis
    assert not renewed
    jarvis(3)
    assert renewed == [1]
    changed[0] = time.time() + 3600                      # a file from the future would never stop it
    jarvis(4)
    assert renewed == [1] and module._screens_changed_at() > 0


def test_your_keys_and_jarvis_files_count_as_a_change(tmp_path, monkeypatch):
    import os
    from ui.app import bridge as module
    monkeypatch.setattr(module, "ROOT", tmp_path)
    for name, at in {"tools/a.py": 100, ".env": 300, "ui/launch.py": 200, "ui/app/bridge.py": 900, "data/usage.json": 950}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x"), os.utime(tmp_path / name, (at, at))
    assert module._changed_at() == 300


# --- the camera ------------------------------------------------------------------------------------------------

def test_camera_pictures_exist_only_while_you_look_at_them(bridge):
    from ui.app.frames import CameraPictures
    pictures = CameraPictures(bridge)
    bridge.receive(demo.snapshot())
    bridge.receive(demo.picture())
    assert bridge.camera["preview"] and bridge.frame == 1 and bridge.faces[0]["you"] and len(bridge.hand) == 21 and bridge.sign == "point"
    assert pictures.requestImage("1", None, None).width() == 480
    bridge.receive({"type": "camera", "item": bridge.camera | {"preview": False}})
    assert bridge.frame == 0 and bridge.jpeg == b"" and bridge.faces == [] and pictures.requestImage("1", None, None).width() == 4
    bridge.receive(demo.picture())   # one that was still on its way
    assert bridge.frame == 0 and bridge.jpeg == b""


def test_camera_switches_show_the_truth_in_the_end(bridge):
    sent = []
    bridge._send = lambda m: sent.append(m) or True
    bridge.receive(demo.snapshot())
    bridge.setCamera("pause", True)
    assert bridge.camera["pause"] is True and sent == [{"cmd": "camera", "feature": "pause", "on": True}]
    bridge.receive({"type": "camera", "item": bridge.camera | {"pause": False}})   # Jarvis couldn't
    assert bridge.camera["pause"] is False
    bridge.receive({"type": "toast", "text": "The camera only shows black."})
    assert bridge.toasts[-1] == "The camera only shows black."
    bridge.learnFace()
    bridge.forgetFace()
    bridge.showCamera(True)
    assert sent[1:] == [{"cmd": "face"}, {"cmd": "face", "forget": True}, {"cmd": "camera_preview", "on": True}]


def test_the_last_line_is_yours_or_jarviss(bridge):
    bridge.receive(demo.snapshot())
    bridge.receive({"type": "chat", "item": {"id": "x1", "who": "jarvis", "text": "A red mug.", "at": 1, "meta": ""}})
    bridge.receive({"type": "chat", "item": {"id": "x2", "who": "note", "text": "Groq is slow", "at": 2, "meta": ""}})
    assert bridge.lastLine == {"who": "jarvis", "text": "A red mug."}
