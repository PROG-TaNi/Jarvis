"""Your Gmail, read-only: searching it and turning mails into plain text.

It uses Gmail's own mail server (IMAP) with an app password that you create. The mailbox is only ever opened
for reading: nothing here can send, delete, move or even mark a mail as read. Mails are kept in memory, never on disk.
"""
from __future__ import annotations

import email
import imaplib
import logging
import re
import socket
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Callable
from urllib.parse import urlsplit

from tools.base import Problem

log = logging.getLogger("jarvis.mail")

_REST_S = 240             # Gmail hangs up after a while, so an older connection isn't trusted any more
_PART = 80_000            # bytes of each mail to fetch for a list ...
_WHOLE = 400_000          # ... and for reading one. The text comes before the attachments
_OFFLINE = Problem("I can't reach Gmail right now", "अभी जीमेल से कनेक्ट नहीं हो पा रहा")

# Searches that only describe the state or age of a mail are about the inbox, not about everything you ever archived or sent.
_STATE = re.compile(r"^-?(is|has|category|newer_than|older_than|newer|older|after|before|size|larger|smaller):\S+$", re.I)


@dataclass
class Mail:
    uid: int
    sender: str = ""                 # "Amazon.in"
    address: str = ""                # "order-update@amazon.in"
    subject: str = ""
    when: datetime | None = None     # when it arrived, in this laptop's time
    unread: bool = False
    text: str = ""
    files: list[str] = field(default_factory=list)
    message_id: str = ""


def _connect(host: str) -> imaplib.IMAP4:
    return imaplib.IMAP4_SSL(host, timeout=10)


class Mailbox:
    """Safe to use from any thread; one request at a time."""

    def __init__(self, cfg, connect: Callable[[str], imaplib.IMAP4] = _connect):
        self._cfg, self._connect = cfg, connect
        self._box: imaplib.IMAP4 | None = None
        self._everything = ""        # Gmail's "All Mail" folder, whose name depends on your language
        self._used = 0.0
        self._lock = threading.Lock()
        self.senders: set[str] = set()            # addresses that wrote to you, among the mails read so far
        self.listed: list[tuple[str, int]] = []   # where the last mails that were found are, for "read the second one"

    @property
    def ready(self) -> bool:
        """Is there an address and an app password?"""
        return self._cfg.mail_login() is not None

    @property
    def connected(self) -> bool:
        return self._box is not None and time.monotonic() - self._used < _REST_S

    def search(self, words: str, count: int) -> tuple[list[Mail], int]:
        """The newest mails that fit a Gmail search, and how many fit in all. No words: the newest in the inbox."""
        words = " ".join(words.split())[:300]
        inbox = all(_STATE.match(w) for w in words.split())

        def work(box) -> tuple[list[Mail], int]:
            folder = "INBOX" if inbox else self._all_mail(box)
            self._look_into(box, folder)
            if words:
                box.literal = words.encode("utf-8")   # sent apart from the command, so nothing in it can become one
                found = _ok(box.uid("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW"))
            else:
                found = _ok(box.uid("SEARCH", "ALL"))
            uids = sorted(int(n) for n in (found[0] or b"").split())
            newest = uids[::-1][:count]
            mails = self._fetch(box, newest, _WHOLE if len(newest) == 1 else _PART)
            self.listed = [(folder, m.uid) for m in mails]
            self.senders |= {m.address.lower() for m in mails}
            return mails, len(uids)
        return self._do(work)

    def read(self, number: int) -> Mail:
        """One of the mails that were found last, counted from 1."""
        if not self.listed:
            raise Problem("which mail do you mean?", "कौन सा मेल?", data="No mails have been listed yet. Use check_mail first.")
        if not 1 <= number <= len(self.listed):
            raise Problem(f"there are only {len(self.listed)} mails in that list", f"उस लिस्ट में सिर्फ़ {len(self.listed)} मेल हैं")
        folder, uid = self.listed[number - 1]

        def work(box) -> Mail:
            self._look_into(box, folder)
            if not (mails := self._fetch(box, [uid], _WHOLE)):
                raise Problem("that mail isn't there any more", "वह मेल अब वहाँ नहीं है")
            return mails[0]
        return self._do(work)

    def close(self) -> None:
        box, self._box = self._box, None
        if box:
            try:
                box.shutdown()
            except (OSError, imaplib.IMAP4.error):
                pass

    # --- the mail server -----------------------------------------------------------------

    def _do(self, work: Callable):
        with self._lock:
            old = self.connected
            for fresh in (False, True) if old else (True,):
                try:
                    if fresh:
                        self._open()
                    result = work(self._box)
                    self._used = time.monotonic()
                    return result
                except Problem:
                    raise
                except (imaplib.IMAP4.abort, OSError) as e:   # it hung up, or the internet is gone
                    self.close()
                    if fresh:
                        log.warning("Gmail can't be reached: %s", type(e).__name__)
                        raise _OFFLINE from None
                except imaplib.IMAP4.error as e:
                    self.close()
                    log.warning("Gmail refused a request: %s", type(e).__name__)
                    raise Problem("Gmail didn't understand that search", "जीमेल यह सर्च समझ नहीं पाया",
                                  data="Try a simpler search, such as one word or from:name.") from None

    def _open(self) -> None:
        self.close()
        login = self._cfg.mail_login()
        if login is None:
            raise Problem("I'm not connected to your Gmail yet. My app shows how, in Settings, under Safety and privacy",
                          "अभी जीमेल से कनेक्शन नहीं है। ऐप की सेटिंग्स में, Safety and privacy के नीचे तरीक़ा लिखा है")
        box = self._connect(self._cfg.get("mail.server", "imap.gmail.com"))
        try:
            box.login(*login)
        except imaplib.IMAP4.abort:
            raise
        except (imaplib.IMAP4.error, UnicodeError) as e:
            try:
                box.shutdown()
            except OSError:
                pass
            log.error("Gmail refused the login: check GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env")   # never what it answered
            if "pplication-specific" in str(e):
                raise Problem("that's your normal Gmail password, and Gmail wants an app password. My Settings page has a button for it",
                              "वह आपका आम पासवर्ड है, जीमेल को ऐप पासवर्ड चाहिए। सेटिंग्स में उसका बटन है") from None
            raise Problem("Gmail didn't accept the app password. Check the address and the password in the key file",
                          "जीमेल ने ऐप पासवर्ड नहीं माना। की फ़ाइल में पता और पासवर्ड देख लो") from None
        self._box = box

    @staticmethod
    def _look_into(box, folder: str) -> None:
        _ok(box.select(folder, readonly=True))

    def _all_mail(self, box) -> str:
        if not self._everything:
            for row in _ok(box.list()):
                m = re.match(rb'\((?P<marks>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)$', row if isinstance(row, bytes) else b"")
                if m and rb"\All" in m["marks"].split():
                    self._everything = m["name"].decode("ascii", "replace").strip()
        return self._everything or "INBOX"   # you can hide that folder from mail programs

    @staticmethod
    def _fetch(box, uids: list[int], most: int) -> list[Mail]:
        if not uids:
            return []
        answer = _ok(box.uid("FETCH", ",".join(map(str, uids)), f"(UID FLAGS INTERNALDATE BODY.PEEK[]<0.{most}>)"))   # PEEK: stays unread
        found = {}
        for n, part in enumerate(answer):
            if isinstance(part, tuple):
                after = answer[n + 1] if n + 1 < len(answer) and isinstance(answer[n + 1], bytes) else b""
                about = part[0] + b" " + after
                if uid := re.search(rb"UID (\d+)", about):
                    found[int(uid[1])] = _read_mail(int(uid[1]), about, part[1])
        return [found[u] for u in uids if u in found]


def _ok(answer) -> list:
    status, data = answer
    if status != "OK":
        raise imaplib.IMAP4.error("refused")
    return data


# --- from a raw mail to plain text ------------------------------------------------------------

def _read_mail(uid: int, about: bytes, raw: bytes) -> Mail:
    msg = email.message_from_bytes(raw, policy=policy.default)

    def head(name: str) -> str:
        try:
            return _clean(str(msg.get(name, "") or ""))
        except Exception:  # noqa: BLE001  (some senders write broken headers)
            return ""
    sender, address = parseaddr(head("From"))
    arrived = imaplib.Internaldate2tuple(about)
    flags = re.search(rb"FLAGS \(([^)]*)\)", about)
    return Mail(uid, sender or address, address, head("Subject"), datetime(*arrived[:6]) if arrived else None,
                flags is not None and rb"\Seen" not in flags[1].split(), _text(msg), _files(msg), head("Message-ID"))


def _files(msg) -> list[str]:
    try:
        return [_clean(name)[:80] for part in msg.iter_attachments() if (name := part.get_filename())][:8]
    except Exception:  # noqa: BLE001  (a mail that was cut off, or is badly made)
        return []


def _text(msg) -> str:
    """The words of a mail: without its layout, hidden parts, long links, and the older mails quoted below it."""
    plain, html = _part(msg, "plain"), _part(msg, "html")
    text = plain if len(plain.split()) >= 8 or not html else html_to_text(html) or plain
    text = _clean(_shorter_links(text), lines=True)
    newest = re.split(r"(?m)^(?:On\b.{6,200}\bwrote:|-{2,} ?(?:Original Message|Forwarded message) ?-{2,}.*)\s*$", text, maxsplit=1)[0]
    newest = "\n".join(line for line in newest.split("\n") if not line.startswith(">"))
    return (newest if len(newest.split()) >= 2 else text).strip()


def _part(msg, kind: str) -> str:
    try:
        part = msg.get_body(preferencelist=(kind,))
    except Exception:  # noqa: BLE001
        return ""
    if part is None:
        return ""
    try:
        return part.get_content()
    except Exception:  # noqa: BLE001  (an unknown character set)
        return (part.get_payload(decode=True) or b"").decode("utf-8", "replace")


def _shorter_links(text: str) -> str:
    """Links are long, useless when spoken, and can contain a key to your account. Only the site's name stays."""
    def site(m: re.Match) -> str:
        try:
            return f"(link to {(urlsplit(m[0]).hostname or 'a page').removeprefix('www.')})"
        except ValueError:
            return "(link)"
    return re.sub(r"(?:https?|ftp)://[^\s<>\"')\]]+", site, text)


# Invisible characters: used to fill up previews, and to hide text from you. Hindi needs the two joiners inside words.
_INVISIBLE = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\U000e0000-\U000e0fff]"
                        "|(?<![\u0900-\u0dff])[\u200c\u200d]")


def _clean(text: str, lines: bool = False) -> str:
    text = _INVISIBLE.sub("", unicodedata.normalize("NFC", text)).replace("\r", "")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc")
    if not lines:
        return " ".join(text.split())
    return re.sub(r"\n{2,}", "\n", "\n".join(" ".join(line.split()) for line in text.split("\n"))).strip()


_SKIP = frozenset("script style head title template noscript svg".split())
_ALONE = frozenset("area base br col embed hr img input link meta source track wbr".split())   # these have no end
_NEW_LINE = frozenset("p div br tr table li ul ol h1 h2 h3 h4 h5 h6 section article header footer blockquote hr".split())
_HIDING = re.compile(r"display:none|visibility:hidden|font-size:0(?![.\d]*[1-9])|max-height:0(?![.\d]*[1-9])|opacity:0(?![.\d]*[1-9])|mso-hide:all", re.I)


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._hidden, self._depth = "", 0   # inside something you wouldn't see

    def handle_starttag(self, tag, attrs):
        if self._hidden:
            self._depth += tag == self._hidden
            return
        a = dict(attrs)
        if tag not in _ALONE and (tag in _SKIP or "hidden" in a or _HIDING.search(re.sub(r"\s", "", a.get("style") or ""))):
            self._hidden, self._depth = tag, 1
        elif tag in _NEW_LINE:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" ")

    def handle_endtag(self, tag):
        if self._hidden:
            if tag == self._hidden:
                self._depth -= 1
                if not self._depth:
                    self._hidden = ""
        elif tag in _NEW_LINE:
            self.out.append("\n")

    def handle_data(self, data):
        if not self._hidden:
            self.out.append(re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> str:
    """Only what you would see: text that is hidden from you is hidden from the AI as well."""
    reader = _Reader()
    reader.feed(html)
    reader.close()
    return "".join(reader.out).strip()
