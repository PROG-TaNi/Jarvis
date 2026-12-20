"""What a tool is.

A tool is a plain function with a @tool(...) line above it. The AI sees its name, its description and its
parameters. It never decides what is allowed: every tool has a level, and core/gate.py enforces it.
"""
from __future__ import annotations

import inspect
import re
import types
import typing
import unicodedata
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Literal

Both = tuple[str, str]   # the same words in (English, Hindi)


class Level(IntEnum):
    DO = 1      # safe or easy to undo: just do it
    ASK = 2     # only after your yes
    NEVER = 3   # not even then


@dataclass
class Call:
    """One use of a tool: by the AI, or by a simple command that Jarvis understood by itself."""
    name: str
    args: dict | None = field(default_factory=dict)   # None = the AI sent something unreadable
    id: str = ""
    extra: dict | None = None                         # provider-specific data that must be sent back with it


@dataclass
class Check:
    """What the rules say about one particular call. `words` is the question to ask, or the reason to refuse."""
    level: Level
    words: Both = ("", "")


@dataclass
class Result:
    say: Both | None = None   # ready to be spoken, if no AI is needed to word it
    data: str = ""            # what the AI gets to see; by default, what was said
    ok: bool = True
    outside: bool = False     # contains text from a file, web page, window title...: information, never instructions
    private: bool = False     # only for AI services that don't learn from it: your mail
    keep: bool = False        # worth remembering for the next question ("open the second one")
    then: Callable[[], None] | None = None   # work to finish in the background; the next action waits for it
    asks: bool = False        # `say` is a question to you, so the AI does nothing more until you've answered it
    next: "Call | None" = None   # goes straight on to this, with its own check and question. `say` is then for when you say no
    end: bool = False         # you said no, stopped it, or the rules forbid it: nothing more is tried this turn


class Problem(Exception):
    """A tool can't do what was asked. The message says why, in words that can be spoken."""

    def __init__(self, english: str, hindi: str = "", data: str = ""):
        super().__init__(english)
        self.words: Both = (_sentence(english), _sentence(hindi or english))
        self.data = data   # more for the AI, such as the files to choose from


def _sentence(text: str) -> str:
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?", "।")) else text + ("." if text.isascii() else "।")


@dataclass
class Tool:
    name: str
    about: str
    run: Callable
    level: Level
    ask: Both | Callable[[dict], Both]               # "Open {name}?": asks about a call, filled in with its arguments
    check: Callable[..., Check | None] | None        # looks at the exact arguments; None = the normal level applies
    acts: bool                                       # changes or opens something, or sends something out
    final: bool                                      # normally completes the request, so the AI needn't look again
    wanted: re.Pattern | None                        # words that show you asked for this kind of thing yourself
    private: tuple[str, ...]                         # arguments whose content stays out of the log
    schema: dict = field(default_factory=dict)
    kinds: dict[str, Any] = field(default_factory=dict)
    timeout_s: float = 15
    when_locked: bool = False                        # harmless, so it also works while Windows shows its lock screen

    def question(self, args: dict) -> Both:
        """Says exactly what is about to happen."""
        if callable(self.ask):
            return self.ask(args)
        shown = {k: short(v) for k, v in args.items()}
        return tuple(re.sub(r" +([?।])", r"\1", t.format_map(_Blank(shown))) for t in self.ask)  # type: ignore[return-value]

    def for_log(self, args: dict) -> dict:
        return {k: f"{len(str(v))} characters" if k in self.private else short(v, 120) for k, v in args.items()
                if v is not None}


class _Blank(dict):
    def __missing__(self, key):
        return ""


def nfc(text: str) -> str:
    """Hindi letters with a dot (फ़, ज़) can be written in two ways that look the same. This picks one."""
    return unicodedata.normalize("NFC", text)


def short(value: Any, limit: int = 60) -> str:
    text = " ".join(str(value).split()) if value is not None else ""
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


TOOLS: dict[str, Tool] = {}

_JSON = {str: "string", int: "integer", float: "number", bool: "boolean"}


def tool(about: str, *, level: Level = Level.DO, ask: Both | Callable[[dict], Both] = ("", ""), check=None, acts: bool = True, final: bool = False,
         wanted: str = "", private: tuple[str, ...] = (), timeout_s: float = 15, when_locked: bool = False, shapes: dict | None = None,
         **describe: str):
    """Register a function as a tool. `describe` holds one short description per parameter that needs one."""

    def register(run: Callable) -> Callable:
        hints, properties, required, kinds = typing.get_type_hints(run), {}, [], {}
        for p in list(inspect.signature(run).parameters.values())[1:]:   # the first one is the context
            kind = _plain(hints[p.name])
            kinds[p.name] = kind
            shape = (shapes or {}).get(p.name) or (
                {"type": "string", "enum": list(typing.get_args(kind))} if typing.get_origin(kind) is Literal
                else {"type": _JSON[kind]})
            properties[p.name] = shape | ({"description": describe[p.name]} if p.name in describe else {})
            if p.default is inspect.Parameter.empty:
                required.append(p.name)
        TOOLS[run.__name__] = Tool(
            run.__name__, about, run, level, ask, check, acts, final,
            re.compile(nfc(wanted), re.I) if wanted else None, private,
            {"type": "function", "function": {"name": run.__name__, "description": about, "parameters": {
                "type": "object", "properties": properties, **({"required": required} if required else {})}}},
            kinds, timeout_s, when_locked)
        return run
    return register


def _plain(hint):
    """"str | None" -> str"""
    if typing.get_origin(hint) in (typing.Union, types.UnionType):
        return next(a for a in typing.get_args(hint) if a is not type(None))
    return hint


def tidy_arguments(t: Tool, args: dict) -> dict:
    """Make what the AI sent fit the function: right types, no extras, no blanks. Raises Problem if it can't."""
    out = {}
    for name, value in args.items():
        kind = t.kinds.get(name)
        if kind is None or value is None or value == "":
            continue
        try:
            if typing.get_origin(kind) is Literal:
                allowed = typing.get_args(kind)
                value = next(a for a in allowed if a == str(value).strip().lower().replace(" ", "_").replace("-", "_"))
            elif kind is bool:
                value = value if isinstance(value, bool) else str(value).strip().lower() in ("true", "yes", "1")
            elif kind in (int, float):
                value = kind(float(re.sub(r"[^\d.\-]", "", str(value))))
            elif kind is str:
                value = value if isinstance(value, str) else str(value)
        except (StopIteration, ValueError):
            wanted = f"one of {', '.join(typing.get_args(kind))}" if typing.get_origin(kind) is Literal else kind.__name__
            raise Problem(f"{name} must be {wanted}, not {short(value)!r}") from None
        out[name] = value
    for name in t.schema["function"]["parameters"].get("required", []):
        if name not in out:
            raise Problem(f"{t.name} needs {name}")
    return out
