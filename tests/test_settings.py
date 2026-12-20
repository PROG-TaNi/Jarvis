"""Settings changed in the app: checked, applied at once, kept in data/settings.json. Safety settings never."""
import copy
import json

import pytest

from core.settings import EDITABLE, Settings, apply_saved, voices


@pytest.fixture
def mine(cfg):
    return copy.deepcopy(cfg)


def test_a_change_is_checked_applied_saved_and_passed_on(mine, tmp_path):
    s = Settings(mine, tmp_path / "settings.json")
    heard = []
    s.listeners.append(lambda key, value: heard.append((key, value)))
    assert s.change("tts.length_scale", "1.25") == 1.25
    assert s.change("wake_word.threshold", 5) == 0.8          # kept within its limits
    assert s.change("audio.chime", "off") is False
    assert s.change("assistant.user_name", "  Tarun   Kumar ") == "Tarun Kumar"
    assert mine.get("tts.length_scale") == 1.25 and mine.get("wake_word.threshold") == 0.8
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {
        "tts.length_scale": 1.25, "wake_word.threshold": 0.8, "audio.chime": False, "assistant.user_name": "Tarun Kumar"}
    assert heard[0] == ("tts.length_scale", 1.25) and len(heard) == 4


def test_safety_settings_can_never_be_changed_from_the_app(mine, tmp_path):
    s = Settings(mine, tmp_path / "settings.json")
    for key in ("safety.kill_switch_hotkey", "safety.answer_timeout_s", "safety.log_actions", "brain.order", "tts.voices"):
        with pytest.raises(KeyError):
            s.change(key, "x")
    assert [k for k in EDITABLE if k.startswith("safety.")] == ["safety.notifications"]
    assert not (tmp_path / "settings.json").exists()


def test_bad_values_are_refused(mine, tmp_path):
    s = Settings(mine, tmp_path / "settings.json")
    with pytest.raises(ValueError):
        s.change("tts.length_scale", "fast")
    with pytest.raises(ValueError):
        s.change("tts.voices.en", "../../somewhere/else")
    with pytest.raises(ValueError):
        s.change("tts.voices.en", "hi_IN-priyamvada-medium")   # a Hindi voice doesn't speak English
    assert not (tmp_path / "settings.json").exists()


@pytest.mark.skipif(not {"hi_IN-pratham-medium", "hi_IN-priyamvada-medium"} <= {v["name"] for v in voices()},
                    reason="the Hindi voices aren't downloaded")
def test_choosing_a_hindi_voice_also_sets_how_jarvis_speaks_of_itself(mine, tmp_path):
    s = Settings(mine, tmp_path / "settings.json")
    s.change("tts.voices.hi", "hi_IN-pratham-medium")
    assert mine.get("tts.voices.hi.name") == "hi_IN-pratham-medium"
    assert mine.get("tts.voices.hi.model_file").endswith("hi_IN-pratham-medium.onnx")
    assert mine.get("assistant.voice_gender") == "male"        # "मैं कर रहा हूँ"
    s.change("tts.voices.hi", {"name": "hi_IN-priyamvada-medium"})
    assert mine.get("assistant.voice_gender") == "female"      # "मैं कर रही हूँ"
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {"tts.voices.hi": "hi_IN-priyamvada-medium"}


def test_saved_settings_are_applied_at_start_and_bad_ones_skipped(mine, cfg, tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"tts.length_scale": 1.1, "safety.kill_switch_hotkey": "", "wake_word.threshold": "x"}),
                    encoding="utf-8")
    assert apply_saved(mine, path) == {"tts.length_scale": 1.1}
    assert mine.get("tts.length_scale") == 1.1
    assert mine.get("safety.kill_switch_hotkey") == cfg.get("safety.kill_switch_hotkey")
    path.write_text("{oops", encoding="utf-8")
    assert apply_saved(mine, path) == {}
    assert apply_saved(mine, tmp_path / "missing.json") == {}


def test_what_the_app_is_shown(mine, tmp_path):
    shown = Settings(mine, tmp_path / "settings.json").public()
    assert set(shown) == {"user_name", "mail_ids", "mail_from", "feelings", "friendly", "follow_up_seconds", "wake_threshold", "speed", "chime", "notifications",
                          "open_with_jarvis", "pet", "colour", "colour_follows", "lock_after_s", "voice_en", "voice_hi", "voices", "kill_switch", "answer_timeout_s"}
    assert all({"name", "label", "language", "file", "gender"} <= set(v) for v in shown["voices"])
    assert {v["language"] for v in shown["voices"]} <= {"en", "hi"}
