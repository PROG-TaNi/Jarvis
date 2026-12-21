"""The Guide in the app: it covers every kind of thing Jarvis can do, every AI model and every key, and its examples really reach the right tools."""
import re

from brain import toolbox
from core.paths import ROOT
from ui.app.guide import sections


def test_every_part_has_something_to_say(cfg):
    guide = sections(cfg)
    assert [s["id"] for s in guide][0] == "start" and [s["id"] for s in guide][-2:] == ["models", "keys"]   # getting keys comes at the end
    names = set(re.findall(r"(\w+): \"", (ROOT / "ui/app/qml/Theme.qml").read_text(encoding="utf-8")))
    for s in guide:
        assert s["title"] and s["intro"] and s["cards"] and s["glyph"] in names, s["id"]
        for c in s["cards"]:
            assert c["title"] and (c["text"] or c["steps"] or c["say"]), c["title"]
            assert not c["link"] or len(c["link"]) == 2 and c["link"][1].startswith("https://")


def test_every_ai_model_is_explained(cfg):
    cards = next(s for s in sections(cfg) if s["id"] == "models")["cards"]
    models = [m for p in cfg.get("brain.order") for m in cfg.get(f"brain.providers.{p}.models")]
    assert all(m.get("name") and m.get("about") for m in models), "give each model a name and an about in config.yaml"
    assert {m["name"] for m in models} <= {c["title"] for c in cards}


def test_there_are_steps_for_every_key(cfg):
    cards = {c["key"]: c for c in next(s for s in sections(cfg) if s["id"] == "keys")["cards"] if c["key"]}
    assert set(cards) == {*cfg.get("brain.order"), "gmail"}
    for name in cfg.get("brain.order"):
        steps = " ".join(cards[name]["steps"])
        assert cfg.get(f"brain.providers.{name}.api_key_env") + "=" in steps and cards[name]["link"] and cards[name]["file"]
    assert "CLOUDFLARE_ACCOUNT_ID=" in " ".join(cards["cloudflare"]["steps"]) and "GMAIL_APP_PASSWORD=" in " ".join(cards["gmail"]["steps"])


def test_the_examples_find_their_tools(cfg):
    wanted = {"laptop": {"apps", "system", "timers", "hands", "music"}, "files": {"files", "writer"}, "resume": {"resume"}, "internet": {"web"}, "mail": {"mail", "people"}, "browser": {"browser"}, "notebook": {"notebook"}, "pet": {"apps"},
              "recordings": {"recordings"}, "camera": {"camera"}, "phone": {"reminders", "phone"}}
    covered = set()
    for s in sections(cfg):
        if s["id"] in wanted:
            for say in (x for c in s["cards"] for x in c["say"]):
                groups = toolbox.groups_for(say)
                covered |= groups & wanted[s["id"]]
                if not re.search(r"that one|reply to that|when is the exam|write it down|forget my face|undo", say, re.I):   # these go on from an earlier answer
                    assert groups & wanted[s["id"]], say
    assert covered == set(toolbox.GROUPS), set(toolbox.GROUPS) - covered   # nothing Jarvis can do is missing
