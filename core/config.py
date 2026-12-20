"""Load config.yaml and .env.

API keys are read from the environment (populated from .env) and are never
stored on the Config object, printed, or logged.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from core.paths import ROOT, resolve

_MISSING = object()


class Config:
    def __init__(self, data: dict[str, Any], path: Path):
        self._data = data
        self.path = path

    def get(self, dotted: str, default: Any = _MISSING) -> Any:
        """Read a nested value, e.g. cfg.get("stt.local.model")."""
        node: Any = self._data
        for part in dotted.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            elif default is not _MISSING:
                return default
            else:
                raise KeyError(f"config key not found: {dotted}")
        return node

    def set(self, dotted: str, value: Any) -> None:
        """Change a value while Jarvis runs (the app's settings). config.yaml itself is left alone."""
        node = self._data
        *parents, last = dotted.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[last] = value

    def file(self, dotted: str) -> Path:
        """Read a path value and resolve it relative to the project root."""
        return resolve(self.get(dotted))

    def model_files(self) -> dict[str, Path]:
        """Every model file Jarvis needs on disk, by what it does. scripts/download_models.py fetches them."""
        files = {"wake word": self.file("wake_word.model_file"), "wake word (sound)": self.file("wake_word.melspec_file"),
                 "wake word (speech)": self.file("wake_word.embedding_file"), "speech detector": self.file("vad.model_file")}
        for lang in self.get("tts.voices"):
            files[f"voice {lang}"] = self.file(f"tts.voices.{lang}.model_file")
        if self.get("stt.fallback", "local") == "local":
            files["local speech-to-text"] = self.file("stt.local.model_dir") / "model.bin"
        return files

    @property
    def data(self) -> dict[str, Any]:
        return self._data

    def secret_env_names(self) -> list[str]:
        """Names of the env vars that hold API keys (from brain.providers)."""
        names: list[str] = []
        for prov in (self.get("brain.providers", {}) or {}).values():
            for name in ((prov or {}).get("account_env"), (prov or {}).get("api_key_env")):
                if name and name not in names:
                    names.append(name)
        return names

    def has_key(self, provider: str) -> bool:
        """Is everything there that this AI service needs? (Cloudflare also wants an account ID.)"""
        p = self.get(f"brain.providers.{provider}", {}) or {}
        return all(self.secret(p[k]) for k in ("api_key_env", "account_env") if p.get(k)) and bool(p.get("api_key_env"))

    def mail_login(self) -> tuple[str, str] | None:
        """The Gmail address and app password from .env. Google shows the password in four groups, but the spaces don't count."""
        address, password = (self.secret(self.get(f"mail.{k}", "") or "") for k in ("address_env", "password_env"))
        return (address, "".join(password.split())) if address and password else None

    @staticmethod
    def secret(env_name: str) -> str | None:
        value = os.environ.get(env_name, "").strip()
        return value or None

    def __repr__(self) -> str:  # never dump contents
        return f"Config({self.path})"


def load_config(path: Path | None = None, env_file: Path | None = None, overrides: Path | None = None) -> Config:
    """`overrides`: the settings changed in the app (data/settings.json), applied on top of config.yaml."""
    path = Path(path) if path else ROOT / "config.yaml"
    env_file = Path(env_file) if env_file else ROOT / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    cfg = Config(data, path)
    if overrides:
        from core.settings import apply_saved

        apply_saved(cfg, overrides)
    return cfg


def apply_thread_limits(cfg: Config) -> None:
    """Cap math-library threads. Call before numpy/onnxruntime/ctranslate2 are imported."""
    n = str(cfg.get("performance.onnx_threads", 2))
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ.setdefault(var, n)
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # Windows without Developer Mode
