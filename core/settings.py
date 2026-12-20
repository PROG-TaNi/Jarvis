"""Settings you change in the app. They are kept in data/settings.json, on top of config.yaml, which stays as it is.

Only the settings listed here can be changed this way. The safety section never can.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Callable

from core import look
from core.friend import HOW_OFTEN
from core.paths import MODELS, ROOT

log = logging.getLogger("jarvis.settings")

# Voices Jarvis knows how to describe. Any other Piper voice in models/piper works too.
VOICES = {
    "en_GB-jenny_dioco-medium": ("Jenny", "Calm and warm, British", "female"),
    "en_GB-cori-medium": ("Cori", "Clear and gentle, British", "female"),
    "en_GB-alba-medium": ("Alba", "Soft, Scottish", "female"),
    "en_US-amy-medium": ("Amy", "Friendly, American", "female"),
    "en_US-lessac-medium": ("Lessac", "Bright, American", "female"),
    "en_GB-alan-medium": ("Alan", "Calm, British man", "male"),
    "hi_IN-priyamvada-medium": ("Priyamvada", "Hindi, a woman's voice", "female"),
    "hi_IN-pratham-medium": ("Pratham", "Hindi, a man's voice", "male"),
    "hi_IN-rohan-medium": ("Rohan", "Hindi, a man's voice", "male"),
}


def _number(low: float, high: float) -> Callable[[Any], float]:
    def check(value: Any) -> float:
        return min(max(float(value), low), high)
    return check


def _text(value: Any) -> str:
    return " ".join(str(value).split())[:40]


def _flag(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _how_often(value: Any) -> str:
    if value not in HOW_OFTEN:
        raise ValueError(f"one of {', '.join(HOW_OFTEN)}")
    return value


def _addresses(value: Any) -> str:
    return ", ".join(dict.fromkeys(re.findall(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+", str(value), re.A)))[:400]


def _mail_id(value: Any) -> str:
    """One whole address, or "" for none."""
    text = str(value or "").strip()
    found = _addresses(text)
    if text and (not found or "," in found):
        raise ValueError("that isn't a whole mail ID, like name@example.com")
    return found


EDITABLE: dict[str, Callable[[Any], Any]] = {
    "assistant.user_name": _text,
    "mail.ids": _addresses,             # the addresses you send mails from
    "assistant.follow_up_seconds": _number(0, 15),
    "wake_word.threshold": _number(0.3, 0.8),
    "tts.length_scale": _number(0.8, 1.3),
    "audio.chime": _flag,
    "safety.notifications": _flag,
    "mail.from": _mail_id,              # the mail ID your mails go from; "" = ask every time
    "app.open_with_jarvis": _flag,      # open the app whenever Jarvis starts
    "app.pet": _flag,                   # Jarvis as a small sphere on your desktop
    "look.colour": look.colour,         # Jarvis's colour: "#RRGGBB"
    "look.follow": look.follows,        # "one": always that. "mood": also how its answers feel. "day": the time of day
    "camera.greet": _flag,
    "camera.lock_when_away": _flag,
    "camera.lock_after_s": _number(20, 600),
    "camera.pause_media_when_away": _flag,
    "friend.speaks_up": _how_often,     # how often Jarvis says something of its own accord
    "tts.feelings": _number(0, 1.5),    # how clearly you hear in Jarvis's voice what it feels; 0 = not at all
    "tts.voices.en": str,               # a voice name; checked below
    "tts.voices.hi": str,
}


def voices(folder: Path = MODELS / "piper") -> list[dict]:
    """The voices on this laptop."""
    found = []
    for model in sorted(folder.glob("*.onnx")):
        try:
            info = json.loads(Path(f"{model}.json").read_text(encoding="utf-8"))
            language = str(info["language"]["code"])[:2]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        name = model.stem
        label, about, gender = VOICES.get(name, (name.split("-")[1].replace("_", " ").title(), "", ""))
        found.append({"name": name, "label": label, "about": about, "gender": gender, "language": language,
                      "file": str(model.relative_to(ROOT)).replace("\\", "/") if model.is_relative_to(ROOT) else str(model)})
    return found


def _voice(name: str, language: str) -> dict:
    match = next((v for v in voices() if v["name"] == name and v["language"] == language), None)
    if match is None:
        raise ValueError(f"there is no {language} voice called {name}")
    return {"name": name, "model_file": match["file"]}


def apply_saved(cfg, path: Path) -> dict:
    """Put the saved settings into cfg. Anything unreadable or no longer allowed is skipped."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning("ignoring unreadable %s: %s", path.name, e)
        return {}
    used = {}
    for key, value in (saved.items() if isinstance(saved, dict) else ()):
        try:
            cfg.set(key, _clean(key, value))
            used[key] = value
        except (KeyError, ValueError, TypeError) as e:
            log.warning("ignoring the saved setting %s: %s", key, e)
    if "tts.voices.hi" in used:
        _follow_hindi_voice(cfg)
    return used


def _clean(key: str, value: Any) -> Any:
    if key not in EDITABLE:
        raise KeyError("not a setting the app can change")
    if key.startswith("tts.voices."):
        return _voice(str(value["name"] if isinstance(value, dict) else value), key.rsplit(".", 1)[1])
    return EDITABLE[key](value)


def _follow_hindi_voice(cfg) -> None:
    """Hindi grammar depends on who is speaking: "मैं कर रही हूँ" or "मैं कर रहा हूँ"."""
    name = cfg.get("tts.voices.hi.name", "")
    gender = VOICES.get(name, ("", "", ""))[2]
    if gender:
        cfg.set("assistant.voice_gender", gender)


class Settings:
    def __init__(self, cfg, path: Path):
        self.cfg, self._path = cfg, path
        self.listeners: list[Callable[[str, Any], None]] = []   # told about every change, to apply it at once

    def change(self, key: str, value: Any) -> Any:
        """Check, apply and save one setting. Returns the value as it was stored. Raises KeyError or ValueError."""
        clean = _clean(key, value)
        self.cfg.set(key, clean)
        if key == "tts.voices.hi":
            _follow_hindi_voice(self.cfg)
        saved = self._read()
        saved[key] = clean["name"] if key.startswith("tts.voices.") else clean
        self._write(saved)
        for listener in self.listeners:
            try:
                listener(key, clean)
            except Exception:  # noqa: BLE001
                log.exception("could not apply the setting %s", key)
        return clean

    def public(self) -> dict:
        """What the app shows."""
        get = self.cfg.get
        return {"user_name": get("assistant.user_name", ""), "mail_ids": get("mail.ids", ""), "mail_from": get("mail.from", ""), "follow_up_seconds": get("assistant.follow_up_seconds", 5),
                "wake_threshold": get("wake_word.threshold", 0.5), "speed": get("tts.length_scale", 1.0), "feelings": get("tts.feelings", 1.0), "friendly": get("friend.speaks_up", "sometimes"),
                "chime": get("audio.chime", True), "notifications": get("safety.notifications", True),
                "open_with_jarvis": get("app.open_with_jarvis", False), "pet": get("app.pet", False), "colour": get("look.colour", look.GOLD), "colour_follows": get("look.follow", "one"), "lock_after_s": get("camera.lock_after_s", 60),
                "voice_en": get("tts.voices.en.name", ""), "voice_hi": get("tts.voices.hi.name", ""), "voices": voices(),
                "kill_switch": get("safety.kill_switch_hotkey", ""), "answer_timeout_s": get("safety.answer_timeout_s", 10)}

    def _read(self) -> dict:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temp, self._path)
