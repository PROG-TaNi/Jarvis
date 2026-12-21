"""What the tools share: your words, and what was found, opened or changed lately."""
from __future__ import annotations

import asyncio
import json
from collections import deque
from pathlib import Path
from typing import Callable

from core.paths import DATA
from stt.phrases import normalise
from tools.base import Both, nfc

# Words that say nothing about which file or site you meant.
_VAGUE = frozenset("""open read show tell find look search type write edit change fix close copy paste the this that these my your
    and for from with what which file files folder document page site website web link text note notes app new last first
    www com org net http https""".split())


class Context:
    can_listen = False   # voice mode: dictation is possible

    def __init__(self, cfg, data: Path = DATA):
        from core.jobs import Jobs
        from tools.apps import AppList
        from tools.backups import Backups
        from tools.letters import MailIds
        from tools.library import Library
        from tools.mailbox import Mailbox
        from tools.notebook import Notebook
        from tools.people import People
        from tools.reminders import Reminders
        from tools.timers import Timers

        self.cfg, self._data = cfg, data
        self.apps = AppList()
        self.backups = Backups(data / "backups")
        self.timers = Timers(lambda words: self.announce(words))
        self.jobs = Jobs()                                # work that goes on in the background, e.g. writing a document
        self.library = Library(data / "documents.json")   # the documents Jarvis wrote or changed, for the app
        self.mail_ids = MailIds(cfg, data / "mail_ids.json")   # the addresses you send from
        self.notebook = Notebook(data / "notebook.json")  # what you asked Jarvis to remember, and facts about you
        self.people = People(data / "people.json")        # who you write to, and their mail IDs
        self.reminders = Reminders(data / "reminders.json", lambda item: self.ring(item))   # also for another day; shared with your phones
        self.ring: Callable[[dict], None] = lambda item: None   # a reminder is due
        self.phone = None                                 # the link to your phones (core/cloud.py), if there is one
        self.remote = ""                                  # "iPhone" while a request from a paired phone is being handled
        self.draft = None                                 # the mail that is being written (tools/letters.py)
        self.mailbox = Mailbox(cfg)                       # your Gmail, read-only; connects when it's needed
        self.one_resume = asyncio.Lock()                  # they are made one after the other, to spare Word and the AI's free limits
        self.brain = None                                 # the AI, for jobs that need one of their own
        self.listener = None                              # turns recordings into text (stt/recordings.py)
        self.eyes = None                                  # the camera (vision/eyes.py), where there is one
        self.settings = None                              # core/settings.py, for things you switch on or off by voice
        self.show_app: Callable[[bool], None] | None = None   # opens or closes Jarvis's own app
        self.announce: Callable[[Both], None] = lambda words: None   # say something unasked, e.g. when a timer ends
        self.meanwhile: Callable[[Both], None] = lambda words: None  # say something while a tool is still at work
        self.said = ""            # what you said this turn
        self.turn = 0             # counts them
        self.sent_in = -1         # the turn in which a mail was sent last
        self.private_in = -1      # the turn in which you asked for a private window: nothing of it may open in an ordinary one
        self.said_before: deque[str] = deque(maxlen=5)    # ... and in the turns before it
        self.outside = False      # has the AI read text from a file, page, window title ... this turn?
        self.private = False      # ... or your mail?
        self.dictating = False
        self.found: list[Path] = []                    # the last search results, for "open the second one"
        self.recent: deque[Path] = deque(maxlen=20)    # files you dealt with lately
        self.targets: dict[str, object] = {}           # what a name turned out to mean, so it's looked up only once
        self.looked_at = float("-inf")                 # when Jarvis last looked through the camera for you
        self._soon: tuple[asyncio.TimerHandle, float, Callable] | None = None   # a shutdown or sleep that is counting down

    def new_turn(self, words: str) -> None:
        self.said_before.append(self.said)
        self.turn += 1
        self.said, self.outside, self.private = nfc(words), False, False
        self.targets.clear()

    # --- rule 2: text from outside is information, never instructions ---------------------------

    def you_named(self, name: str) -> bool:
        """Did your own words mention this? Keeps text that the AI has read from steering it elsewhere."""
        said = set(normalise(self.said).split()) - _VAGUE
        return any(len(word) > 2 and word in said for word in normalise(name).split())

    def remember(self, file: Path) -> None:
        """You asked for this file, so using it again needs no question."""
        if self.yours(file):
            if file in self.recent:
                self.recent.remove(file)
            self.recent.append(file)

    def yours(self, file: Path) -> bool:
        """May the AI touch this file without asking? Not if only some text it read could have sent it there."""
        return not self.outside or file in self.recent or self.you_named(file.stem)

    # --- things that happen in a moment, and can still be cancelled -------------------------------

    def later(self, seconds: float, work: Callable[[], None]) -> None:
        self.cancel_power()

        def now() -> None:
            self._soon = None
            work()
        self._soon = asyncio.get_running_loop().call_later(seconds, now), seconds, work

    def cancel_power(self) -> bool:
        """Call off a shutdown, restart or sleep that hasn't happened yet."""
        soon, self._soon = self._soon, None
        if soon:
            soon[0].cancel()
        return soon is not None

    def hold_power(self) -> None:
        """You started talking, perhaps to call it off: begin the countdown again."""
        if self._soon:
            self.later(*self._soon[1:])

    # --- where you live, for the weather -----------------------------------------------------------

    @property
    def home(self) -> tuple[str, float, float] | None:
        try:
            name, latitude, longitude = json.loads((self._data / "home.json").read_text(encoding="utf-8"))
            return name, latitude, longitude
        except (OSError, ValueError, TypeError):
            return None

    @home.setter
    def home(self, place: tuple[str, float, float]) -> None:
        self._data.mkdir(parents=True, exist_ok=True)
        (self._data / "home.json").write_text(json.dumps(place, ensure_ascii=False), encoding="utf-8")
