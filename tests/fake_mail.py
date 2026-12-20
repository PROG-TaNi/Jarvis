"""A pretend Gmail server on this laptop, with made-up mails. It speaks just enough IMAP for tools/mailbox.py."""
from __future__ import annotations

import imaplib
import re
import socketserver
import threading
from datetime import datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage


def mail(sender: str, subject: str, text: str = "", html: str = "", files: tuple[str, ...] = ()) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, "Me <me@gmail.com>", subject, f"<{abs(hash((sender, subject)))}@example.com>"
    if text:
        m.set_content(text)
    if html:
        m.add_alternative(html, subtype="html") if text else m.set_content(html, subtype="html")
    for name in files:
        m.add_attachment(b"%PDF" + b"x" * 500, maintype="application", subtype="pdf", filename=name)
    return m.as_bytes()


class FakeGmail:
    PASSWORD = "abcdefghijklmnop"

    def __init__(self):
        self.mails: list[tuple[int, bytes, bool, bool, datetime]] = []   # uid, raw, unread, in the inbox, when
        self.commands: list[str] = []
        self.logins = 0
        self.hang_up = False   # once, at the next command
        gmail = self

        class Talk(socketserver.StreamRequestHandler):
            def handle(self):
                gmail._talk(self.rfile, self.wfile)
        self._server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Talk)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def add(self, raw: bytes, unread: bool = False, inbox: bool = True, hours_ago: float = 1) -> None:
        self.mails.append((100 + len(self.mails), raw, unread, inbox, datetime.now() - timedelta(hours=hours_ago)))

    def connect(self, host: str) -> imaplib.IMAP4:
        return imaplib.IMAP4("127.0.0.1", self._server.server_address[1], timeout=5)

    def _talk(self, read, write) -> None:
        folder = ""
        write.write(b"* OK Gimap ready\r\n")
        while line := read.readline():
            tag, _, rest = line.decode("utf-8").strip().partition(" ")
            if size := re.search(r"\{(\d+)\}$", rest):
                write.write(b"+ go ahead\r\n")
                rest = rest[:size.start()] + "<<" + read.read(int(size[1])).decode("utf-8") + ">>"
                read.readline()
            if self.hang_up:
                self.hang_up = False
                return
            self.commands.append(re.sub(r"^(LOGIN \S+).*", r"\1", rest))
            say, end = [], "OK done"
            if rest.startswith("CAPABILITY"):
                say = [b"* CAPABILITY IMAP4rev1 X-GM-EXT-1"]
            elif rest.startswith("LOGIN"):
                self.logins += 1
                if self.PASSWORD not in rest:
                    end = "NO [AUTHENTICATIONFAILED] Invalid credentials (Failure)" if "normal" not in rest else \
                        "NO [ALERT] Application-specific password required: https://support.google.com/ (Failure)"
            elif rest.startswith("LIST"):
                say = [rb'* LIST (\HasNoChildren) "/" "INBOX"', rb'* LIST (\All \HasNoChildren) "/" "[Gmail]/Alle Nachrichten"']
            elif rest.startswith(("EXAMINE", "SELECT")):
                folder = rest.split(" ", 1)[1].strip('"')
                say = [f"* {len(self.mails)} EXISTS".encode()]
            elif rest.startswith("UID SEARCH"):
                say = [("* SEARCH " + " ".join(str(m[0]) for m in self.mails if self._fits(m, rest, folder))).encode()]
            elif rest.startswith("UID FETCH"):
                _, _, uids, what = rest.split(" ", 3)
                most = int(re.search(r"<0\.(\d+)>", what)[1])
                for uid, raw, unread, _, when in self.mails:
                    if str(uid) in uids.split(","):
                        raw = raw[:most]
                        flags = "" if unread else r"\Seen"
                        stamp = when.astimezone().strftime("%d-%b-%Y %H:%M:%S %z")
                        say.append(f'* {uid - 99} FETCH (UID {uid} FLAGS ({flags}) INTERNALDATE "{stamp}" BODY[]<0> {{{len(raw)}}}\r\n'.encode() + raw + b")")
            else:
                end = "BAD what?"
            write.write(b"".join(s + b"\r\n" for s in say) + f"{tag} {end}\r\n".encode())
            if rest.startswith("LOGOUT"):
                return

    @staticmethod
    def _fits(m, rest: str, folder: str) -> bool:
        _, raw, unread, inbox, _ = m
        words = (re.search(r"<<(.*)>>", rest) or ["", ""])[1].lower().split()
        m = message_from_bytes(raw, policy=policy.default)
        text, sender = f"{m['Subject']} {m.get_body().get_content()}".lower(), m["From"].lower()
        return (folder != "INBOX" or inbox) and all(
            unread if w == "is:unread" else w[5:] in sender if w.startswith("from:") else True if w.startswith("newer_than:") else w in text for w in words)
