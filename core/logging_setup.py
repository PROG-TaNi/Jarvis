"""Logging: console + rotating file, a separate timestamped action log,
and redaction so API keys can never end up in output or log files."""
from __future__ import annotations

import json
import logging
import re
import sys
from logging.handlers import RotatingFileHandler

from core.config import Config
from core.paths import resolve

# Key shapes used by the providers, as a safety net on top of exact-value redaction.
_KEY_PATTERNS = [
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),           # Groq
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),        # Google
    re.compile(r"sk-or-[A-Za-z0-9_\-]{20,}"),      # OpenRouter
    re.compile(r"(?i)(?<=bearer )[A-Za-z0-9._\-]{16,}"),
]

ACTION_LOGGER = "jarvis.actions"


class Redactor:
    def __init__(self, secrets: list[str] | None = None):
        self._secrets = [s for s in (secrets or []) if s and len(s) >= 8]

    def __call__(self, text: str) -> str:
        for s in self._secrets:
            text = text.replace(s, "***")
        for p in _KEY_PATTERNS:
            text = p.sub("***", text)
        return text


class RedactingFormatter(logging.Formatter):
    """Redacts the fully formatted record, including exception tracebacks."""

    def __init__(self, fmt: str, redactor: Redactor):
        super().__init__(fmt=fmt, datefmt="%Y-%m-%d %H:%M:%S")
        self._redact = redactor

    def format(self, record: logging.LogRecord) -> str:
        return self._redact(super().format(record))


def setup_logging(cfg: Config, console_level: int = logging.WARNING) -> logging.Logger:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # Hindi text in console
        except (AttributeError, ValueError):
            pass

    log_dir = resolve(cfg.get("logging.dir", "logs"))
    log_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, str(cfg.get("logging.level", "INFO")).upper(), logging.INFO)
    max_bytes = int(cfg.get("logging.max_bytes", 2_000_000))
    backups = int(cfg.get("logging.backups", 3))

    secrets = [v for v in (cfg.secret(n) for n in cfg.secret_env_names()) if v]
    if login := cfg.mail_login():
        secrets += [login[1], cfg.secret(cfg.get("mail.password_env"))]   # without and with its spaces
    redactor = Redactor(secrets)
    fmt = RedactingFormatter("%(asctime)s.%(msecs)03d %(levelname)-7s %(name)s: %(message)s", redactor)

    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(fmt)
    console.setLevel(console_level)
    root.addHandler(console)

    main_file = RotatingFileHandler(log_dir / "jarvis.log", maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
    main_file.setFormatter(fmt)
    root.addHandler(main_file)

    actions = logging.getLogger(ACTION_LOGGER)
    for h in list(actions.handlers):
        actions.removeHandler(h)
    action_file = RotatingFileHandler(log_dir / "actions.log", maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
    action_file.setFormatter(fmt)
    actions.addHandler(action_file)
    actions.setLevel(logging.INFO)
    actions.propagate = False   # it has its own file

    # Quiet chatty libraries.
    for noisy in ("httpx", "httpx2", "httpcore", "httpcore2", "openai", "urllib3", "huggingface_hub", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return logging.getLogger("jarvis")


def log_action(action: str, /, **details) -> None:
    """Record something Jarvis did (or was asked to do) in logs/actions.log."""
    logging.getLogger(ACTION_LOGGER).info("%s %s", action, json.dumps(details, ensure_ascii=False, default=str))
