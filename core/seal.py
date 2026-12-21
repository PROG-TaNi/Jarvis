"""The lock on everything the laptop and your phones share.

One secret key, made on this laptop, locks every note, reminder and conversation before it goes to the cloud. The cloud only
ever holds locked envelopes. On this laptop the key itself is locked by Windows (DPAPI), so it only opens for your Windows
account. A phone gets the key when it is paired, from the code on this laptop's screen; the cloud never sees that code.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"   # Crockford's: no I, L, O or U, so nothing can be misread
_PAIR_SALT, _PAIR_ROUNDS = b"jarvis-pair-1", 200_000
_SAME = str.maketrans({"I": "1", "L": "1", "O": "0", "U": "V"})


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def un64(text: str) -> bytes:
    return base64.b64decode(text)


class Seal:
    """Locks and unlocks with the shared key. `aad` ties an envelope to its place, so one can't be swapped for another."""

    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("the key must be 32 bytes")
        self._aes = AESGCM(key)

    def close(self, value, aad: str) -> str:
        iv = os.urandom(12)
        return b64(iv + self._aes.encrypt(iv, json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(), aad.encode()))

    def open(self, envelope: str, aad: str):
        """Raises ValueError if it was changed, or locked with another key."""
        try:
            raw = un64(envelope)
            return json.loads(self._aes.decrypt(raw[:12], raw[12:], aad.encode()))
        except Exception as e:  # noqa: BLE001  (InvalidTag, bad base64, bad JSON: all the same to the caller)
            raise ValueError("this envelope can't be opened") from e


# --- pairing a phone ---------------------------------------------------------------------------------------------------

def new_code() -> str:
    """12 characters (60 bits), shown as ABCD-EFGH-JKMN."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(12))


def shown(code: str) -> str:
    return "-".join(code[i:i + 4] for i in range(0, 12, 4))


def tidy_code(typed: str) -> str:
    return "".join(c for c in typed.upper().translate(_SAME) if c in _ALPHABET)


def _stretch(code: str) -> tuple[bytes, str]:
    """(the key that wraps the shared key, the proof the phone shows the cloud). Slow on purpose, against guessing."""
    out = PBKDF2HMAC(hashes.SHA256(), 64, _PAIR_SALT, _PAIR_ROUNDS).derive(tidy_code(code).encode())
    return out[:32], out[32:].hex()


def invite(key: bytes, code: str) -> dict:
    """What the cloud keeps until a phone shows the code: a hash of the proof, and the shared key locked with the code."""
    wrap, proof = _stretch(code)
    return {"hash": hashlib.sha256(proof.encode()).hexdigest(), "v": Seal(wrap).close({"k": b64(key)}, "pair")}


def accept(code: str, v: str) -> bytes:
    """What a phone does with the code (here for the tests): the shared key."""
    return un64(Seal(_stretch(code)[0]).open(v, "pair")["k"])


def proof(code: str) -> str:
    return _stretch(code)[1]


# --- kept on this laptop, locked by Windows ------------------------------------------------------------------------------

def protect(data: bytes) -> bytes:
    import win32crypt

    return win32crypt.CryptProtectData(data, "Jarvis phone link", None, None, None, 0)


def unprotect(data: bytes) -> bytes:
    import win32crypt

    return win32crypt.CryptUnprotectData(data, None, None, None, 0)[1]


class Secrets:
    """data/phone.key: the address in the cloud, this laptop's pass and the shared key. Only your Windows account can open it."""

    def __init__(self, file: Path):
        self.file = file

    def load(self) -> dict | None:
        try:
            return json.loads(unprotect(self.file.read_bytes()))
        except FileNotFoundError:
            return None
        except Exception:  # noqa: BLE001
            return None

    def save(self, values: dict) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_bytes(protect(json.dumps(values).encode()))
        os.replace(temp, self.file)
