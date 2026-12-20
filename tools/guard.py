"""Which files need care, and what must never leave this laptop."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from core.logging_setup import Redactor
from core.paths import LOGS, ROOT
from tools import win

_SECRET_NAME = re.compile(r"""^(
      \.env(?!\.(example|sample|template)$).* | .*\.env
    | id_(rsa|dsa|ecdsa|ed25519).* | .*\.(pem|key|pfx|p12|ppk|kdbx?|keystore|jks|ovpn|wallet)
    | login\ data.* | web\ data.* | cookies.* | local\ state | key[34]\.db | logins\.json | wallet\.dat
    | \.?(credentials?|secrets?|netrc|pgpass|npmrc|pypirc)(\..*)?
    )$""", re.I | re.X)
_SECRET_WORDS = re.compile(r"\b(passwords?|passcodes?|passphrases?|recovery (codes?|keys?)|seed phrase|private key)\b|पासवर्ड", re.I)
_CODE = frozenset(".py .js .ts .tsx .jsx .java .c .cpp .h .cs .go .rs .php .rb .html .css .sql .ipynb".split())
_SECRET_FOLDERS = frozenset((".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store"))

# Opening one of these runs something or changes Windows, instead of just showing it.
PROGRAMS = frozenset(""".exe .msi .msix .msixbundle .appx .appxbundle .appinstaller .bat .cmd .com .ps1 .psm1 .vbs .vbe .js .jse .wsf .wsh
    .hta .jar .lnk .url .scr .pif .reg .inf .cpl .msc .gadget .application .py .pyw .pyz .sh .library-ms .search-ms .settingcontent-ms
    .iso .img .vhd .vhdx .dll .sys""".split())

# The parts of Jarvis that keep it safe. It never changes these, not even if you say yes: edit them yourself.
_SAFETY = tuple(ROOT / p for p in ("core/gate.py", "core/windows.py", "core/logging_setup.py", "tools/guard.py", "tools/base.py",
                                   "tools/win.py", "tools/context.py", "tools/backups.py")) + (LOGS, ROOT / "data" / "backups")


def is_secret(path: Path) -> bool:
    """Passwords, keys and browser logins: never read, so they can't be sent to an AI service."""
    return bool(_SECRET_NAME.match(path.name)) or any(part.lower() in _SECRET_FOLDERS for part in path.parts) \
        or path.suffix.lower() not in _CODE and bool(_SECRET_WORDS.search(re.sub(r"[_\W]+", " ", path.name)))


def is_program(path: Path) -> bool:
    return path.suffix.lower() in PROGRAMS


def is_safety_part(path: Path) -> bool:
    return any(_inside(path, p) for p in _SAFETY)


def is_protected(path: Path) -> bool:
    """Windows itself, installed programs, other programs' settings, and Jarvis's own code and settings."""
    return path.parent == Path(path.anchor) or any(_inside(path, p) for p in _protected_folders()) or is_secret(path) \
        or any(part.startswith(".") and part not in (".", "..") for part in path.parts[:-1]) \
        or path.name.lower().endswith("profile.ps1")


@lru_cache(maxsize=1)
def _protected_folders() -> tuple[Path, ...]:
    names = ("windows", "program files", "program files (x86)", "program data", "app data", "local app data")
    return tuple(f for f in map(win.folder, names) if f) + (ROOT,)


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


# --- text that is about to be sent to the AI ------------------------------------------------

_KEYS = Redactor()
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
_LABELLED = re.compile(r"""(?i)((?:pass(?:word|code|phrase)|pwd|pin|cvv|cvc|otp|secret|token|api[ _-]?key|पासवर्ड|पिन)["']?\s*[:=]\s*["']?
                              |\b(?:pass(?:word|code|phrase)|pwd|pin|cvv|cvc|otp)\s+(?:is|hai)\s+|(?:पासवर्ड|पिन)\s+है\s+)(\S+)""", re.X)
_DIGITS = re.compile(r"(?<![\d.])(?:\d[ -]?){12,18}\d(?![\d.])")
_LONG_KEY = re.compile(r"\b(?:[sp]k[-_]|gh[pousr]_|github_pat_|xox[abp]-|AKIA|glpat-|hf_|eyJ)[A-Za-z0-9_\-]{16,}")


def is_card_number(digits: str) -> bool:
    """Payment card numbers end in a check digit (the Luhn rule)."""
    n = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(n) <= 19 or len(set(n)) == 1:
        return False
    return sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(reversed(n))) % 10 == 0


def has_payment_or_key(text: str) -> bool:
    return any(is_card_number(m[0]) for m in _DIGITS.finditer(text)) or _KEYS(text) != text or bool(_LONG_KEY.search(text)) \
        or bool(_PRIVATE_KEY.search(text))


# Mails bring codes that open your accounts: "Your OTP is 482913", "G-123456 is your Google verification code".
_CODE_WORDS = re.compile(r"""\b(?:o\.?t\.?p|(?:one|1)[\s-]?time\s+(?:pass\w*|code|pin)|(?:verification|security|login|log-in|sign-?in|confirmation|access|activation
    |authenti\w+|recovery|backup|reset|2fa|two-factor|pass)[\s-]?(?:code|pin|number)|passcode|verify\s+your|temporary\s+password|code\s+(?:is|to\s+(?:log|sign|verify|confirm)))\b
    |\b(?:your|the|this|enter)\s+(?:\w+\s+)?code\b|ओटीपी|कोड|सत्यापन""", re.I | re.X)
_LOGIN_CODE = re.compile(r"(?<![\w₹$€£.,/:-])(?:[A-Z]{1,3}-)?(?:\d[ -]?){3,8}\d(?![\w/:]|[.,]\d)|(?<![\w-])(?=[A-Z-]*\d)(?=[\d-]*[A-Z])[A-Z0-9]{4,10}(?:-[A-Z0-9]{4,10})?(?![\w-])")
_NEAR = 160   # characters between such words and the code


def without_codes(text: str, about: str = "") -> str:
    """without_secrets, and without one-time codes, in text that strangers sent you. `about`: the subject, if the text is a mail."""
    text = without_secrets(text)
    spots = [m.span() for m in _CODE_WORDS.finditer(text)]
    if _CODE_WORDS.search(about):   # "Your verification code", and then only the number
        spots.append((0, min(len(text), 600)))

    def hide(m: re.Match) -> str:
        near = any(m.start() - end <= _NEAR and start - m.end() <= _NEAR for start, end in spots)
        return m[0] if not near or re.fullmatch(r"(?:19|20)\d\d", m[0].strip()) else "***"
    return _LOGIN_CODE.sub(hide, text) if spots else text


def without_secrets(text: str) -> str:
    """Blank out passwords, keys and card numbers."""
    text = _PRIVATE_KEY.sub("***", _KEYS(text))
    text = _LONG_KEY.sub("***", _LABELLED.sub(r"\1***", text))
    return _DIGITS.sub(lambda m: "***" if is_card_number(m[0]) else m[0], text)
