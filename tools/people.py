"""The people you write to, and their mail IDs. You type them in on the app's Notebook page, or tell Jarvis.

They are in one small file on this laptop, data/people.json. The AI only ever passes on the name you said; which address belongs
to it is looked up here. And an address gets in here only if you typed or said it yourself.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Callable

from stt.phrases import normalise
from tools.base import Both, Check, Level, Problem, Result, short, tool
from tools.letters import ADDRESS, written, you_said
from tools.names import MAYBE, SURE, closeness

log = logging.getLogger("jarvis.people")

_AROUND = re.compile(r"^(?:my |to |mr\.? |mrs\.? |ms\.? |dr\.? |the |mere |meri |मेरे |मेरी )+|(?: (?:ji|sir|ma'?am|madam|bhai|bhaiya|didi|ko|जी|सर|मैम|भाई|भैया|दीदी|को))+$", re.I)


class People:
    """Entries: {"id", "name", "mail", "at"}."""

    def __init__(self, file: Path):
        self._file = file
        self.listeners: list[Callable[[], None]] = []
        self._items = self._read()

    def _read(self) -> list[dict]:
        try:
            items = json.loads(self._file.read_text(encoding="utf-8"))
            return [{"id": str(i["id"]), "name": str(i["name"]), "mail": str(i["mail"]), "at": float(i.get("at") or 0)} for i in items if ADDRESS.fullmatch(str(i["mail"]))]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            log.warning("the list of people can't be read: %s", type(e).__name__)
            return []

    def all(self) -> list[dict]:
        return sorted((dict(i) for i in self._items), key=lambda i: i["name"].lower())

    def save(self, name: str, mail: str, id: str = "") -> dict:
        """Add someone, or give them another mail ID. ValueError says what is wrong with it."""
        name, mail = " ".join(name.split())[:60], mail.strip().strip("<>,;.").removeprefix("mailto:")
        if not name:
            raise ValueError("the name is missing")
        if ADDRESS.search(name):
            raise ValueError("the name goes into the first field, and the mail ID into the second")
        if not ADDRESS.fullmatch(mail):
            raise ValueError(f"{short(mail, 40) or 'that'} isn't a whole mail ID, like name@example.com")
        old = next((i for i in self._items if id and i["id"] == id), None) or next((i for i in self._items if normalise(i["name"]) == normalise(name)), None)
        if old is None:
            old = {"id": id or f"p{int(time.time() * 1000)}{len(self._items)}"}
            self._items.append(old)
        old.update(name=name, mail=mail, at=time.time())
        self._items = [i for i in self._items if i is old or normalise(i["name"]) != normalise(name)]   # renamed to someone who is there already
        self._write()
        return dict(old)

    def remove(self, ids) -> None:
        self._items = [i for i in self._items if i["id"] not in set(ids)]
        self._write()

    def _write(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps(self._items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temp, self._file)
        for listener in self.listeners:
            listener()

    def find(self, said: str) -> list[dict]:
        """Who is meant: nobody, one person, or several who fit equally well ("Rohan", with a Rohan Shah and a Rohan Mehta)."""
        said = _AROUND.sub("", " ".join(said.split())).strip() or said
        scored = sorted(((closeness(said, i["name"]), i) for i in self._items), key=lambda s: -s[0])
        if not scored or scored[0][0] < MAYBE:
            return []
        top = scored[0][0]
        return [dict(i) for score, i in scored if score >= (max(SURE, top - 0.06) if top >= SURE else top)]

    def by_mail(self, address: str) -> dict | None:
        return next((dict(i) for i in self._items if i["mail"].lower() == address.lower()), None)


# "Rohan's mail ID is rohan@example.com", "रोहन का मेल आईडी rohan@example.com है"
_A = r"(?P<mail>[^\s,<>]+@[^\s,<>]+)"
_OF = [re.compile(p, re.I) for p in (
    rf"(?P<name>(?!my\b)[^\d@]{{2,50}}?)(?:'s|’s|s')? (?:e-?mail|mail|gmail)(?: ?id| address)? (?:is |= ?|: ?)?{_A}", rf"{_A} is (?P<name>(?!my\b)[^\d@]{{2,50}}?)(?:'s|’s|s') (?:e-?mail|mail|gmail)(?: ?id| address)?",
    rf"(?P<name>[^\d@]{{2,50}}?) (?:ka|ki|का|की) (?:e-?mail|mail|gmail|ई-?मेल|मेल|जीमेल)(?: ?id| address| ?आई ?डी| पता| एड्रेस)? {_A}(?: (?:hai|है))?")]


def as_person(fact: str) -> tuple[str, str] | None:
    """(name, mail ID), if that's what this is about."""
    fact = fact.strip(" .।")
    for text in (fact, written(fact)):
        for pattern in _OF:
            if (m := pattern.fullmatch(text)) and ADDRESS.fullmatch(m["mail"].strip(".")):
                name = _AROUND.sub("", m["name"].strip()).strip()
                return (name.title() if name.islower() else name), m["mail"].strip(".")
    return None


def _save_check(ctx, name: str, mail_id: str) -> Check | None:
    old = next((p for p in ctx.people.all() if normalise(p["name"]) == normalise(name)), None)
    if old and old["mail"].lower() != written(mail_id).strip().lower():
        return Check(Level.ASK, (f"{old['name']} has {old['mail']} now. Change it to {written(mail_id)}?", f"{old['name']} का मेल अभी {old['mail']} है। बदलकर {written(mail_id)} कर दूँ?"))
    return None


@tool("Save someone's mail ID in the user's list of people, when the user tells you it.", check=_save_check, final=True, private=("name", "mail_id"),
      wanted=r"mail|address|contact|\bid\b|save|add|मेल|पता|आईडी|सेव|जोड़", ask=("Save {name}'s mail ID?", "{name} का मेल आईडी सेव करूँ?"), name="the person's name", mail_id="the address exactly as the user said it")
def save_person(ctx, name: str, mail_id: str) -> Result:
    m = ADDRESS.search(written(mail_id))
    if not m or not you_said(ctx, m[0]):
        raise Problem("Say or type the whole mail ID", "पूरा मेल आईडी बोलो या लिखो", data="Only an address the user gave themselves is saved. Ask them for it.")
    return saved(ctx, name, m[0])


def saved(ctx, name: str, mail: str) -> Result:
    try:
        p = ctx.people.save(name, mail)
    except ValueError as e:
        raise Problem(str(e), "यह सेव नहीं हो सका") from None
    return Result((f"Saved. {p['name']} is {p['mail']}.", f"सेव कर दिया। {p['name']} का मेल {p['mail']} है।"), private=True)


@tool("The user's list of people and their mail IDs. Only for questions about the list: write_mail finds the address of a name itself.", acts=False, private=("name",), name="one person, or empty for everybody")
def people(ctx, name: str = "") -> Result:
    found = ctx.people.find(name) if name else ctx.people.all()
    if not found:
        return Result((f"I don't have a mail ID for {name}." if name else "The list is empty. Add people on the Notebook page in my app, or just tell me.",
                       f"{name} का मेल आईडी नहीं है।" if name else "लिस्ट ख़ाली है। ऐप के नोटबुक पेज पर जोड़ दो, या मुझे बता दो।"))
    return Result(data="From the user's list of people:\n" + "\n".join(f"- {p['name']}: {p['mail']}" for p in found[:60]), private=True)


def _the_one(ctx, name: str) -> dict:
    found = ctx.people.find(name)
    if not found:
        raise Problem(f"{short(name, 40)} isn't in the list", f"{short(name, 40)} लिस्ट में नहीं है")
    if len(found) > 1:
        raise Problem(which(name, found)[0], which(name, found)[1])
    return found[0]


def which(name: str, found: list[dict]) -> Both:
    names = [p["name"] for p in found[:4]]
    return f"Which one do you mean: {', '.join(names[:-1])} or {names[-1]}?", f"किसकी बात है: {', '.join(names[:-1])} या {names[-1]}?"


def _drop_check(ctx, name: str) -> Check:
    p = _the_one(ctx, name)
    return Check(Level.ASK, (f"Delete {p['name']} with {p['mail']} from the list?", f"लिस्ट से {p['name']}, {p['mail']} हटा दूँ?"))


@tool("Delete someone from the user's list of people. It asks the user itself.", level=Level.ASK, check=_drop_check, final=True, private=("name",), ask=("Delete them from the list?", "लिस्ट से हटा दूँ?"))
def forget_person(ctx, name: str) -> Result:
    ctx.people.remove([_the_one(ctx, name)["id"]])
    return Result(("Deleted.", "हटा दिया।"))
