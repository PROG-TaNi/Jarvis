import logging
import os

import pytest

from core.config import Config, apply_thread_limits, load_config
from core.logging_setup import Redactor, log_action, setup_logging
from core.paths import ROOT


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_KEY", "gsk_" + "a" * 40)
    data = {
        "performance": {"onnx_threads": 3},
        "brain": {"providers": {"x": {"api_key_env": "FAKE_KEY"}, "y": {"api_key_env": None}}},
        "logging": {"dir": str(tmp_path / "logs"), "level": "INFO"},
        "stt": {"local": {"model": "small"}},
    }
    return Config(data, tmp_path / "config.yaml")


def test_real_config_loads():
    c = load_config(ROOT / "config.yaml", env_file=ROOT / "does-not-exist.env")
    assert c.get("wake_word.name") == "hey_jarvis"
    assert c.get("brain.order")[0] == "groq"
    assert c.file("vad.model_file").is_absolute()


def test_dotted_get_and_default(cfg):
    assert cfg.get("stt.local.model") == "small"
    assert cfg.get("stt.missing", "dflt") == "dflt"
    with pytest.raises(KeyError):
        cfg.get("nope.nothing")


def test_secret_names_and_repr_hide_values(cfg):
    assert cfg.secret_env_names() == ["FAKE_KEY"]
    assert cfg.secret("FAKE_KEY").startswith("gsk_")
    assert "gsk_" not in repr(cfg)


def test_thread_limits(cfg, monkeypatch):
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    apply_thread_limits(cfg)
    assert os.environ["OMP_NUM_THREADS"] == "3"


def test_redactor_masks_exact_values_and_key_shapes():
    r = Redactor(["my-secret-value-123"])
    assert r("token=my-secret-value-123") == "token=***"
    assert "***" in r("groq gsk_" + "Z" * 30)
    assert "***" in r("google AIza" + "b" * 35)
    assert "***" in r("or sk-or-v1-" + "c" * 40)
    assert r("Authorization: Bearer abcdefghijklmnopqrstuvwxyz") == "Authorization: Bearer ***"


def test_logs_never_contain_key(cfg, tmp_path):
    log = setup_logging(cfg)
    key = os.environ["FAKE_KEY"]
    log.info("calling provider with key %s", key)
    try:
        raise RuntimeError(f"bad key {key}")
    except RuntimeError:
        log.exception("failure")
    log_action("volume_set", level=40)
    for name in ("", "jarvis.actions"):
        lg = logging.getLogger(name)
        for h in list(lg.handlers):
            h.close()
            lg.removeHandler(h)
    main = (tmp_path / "logs" / "jarvis.log").read_text(encoding="utf-8")
    actions = (tmp_path / "logs" / "actions.log").read_text(encoding="utf-8")
    assert key not in main and "***" in main
    assert "volume_set" in actions and '"level": 40' in actions
