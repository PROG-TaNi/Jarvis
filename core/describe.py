"""Short, human descriptions of actions, for the app's task steps and activity list."""
from __future__ import annotations

from typing import Any

_WINDOW = {"switch_to": "Switch to", "close": "Close", "minimise": "Minimise", "maximise": "Maximise", "restore": "Restore",
           "left_half": "Snap left:", "right_half": "Snap right:", "show_desktop": "Show the desktop"}
_POWER = {"lock": "Lock the screen", "sleep": "Put the laptop to sleep", "shut_down": "Shut down", "restart": "Restart",
          "cancel": "Cancel the shutdown"}
_MEDIA = {"pause": "Pause the music", "play": "Play the music", "next": "Next track", "previous": "Previous track",
          "what_is_playing": "What's playing", "stop": "Stop the music"}
# Fluent icon names the app knows: they are only hints
_ICONS = {"open_anything": "open", "window": "window", "list_windows": "window", "jarvis_app": "app", "find_files": "search",
          "read_file": "read", "edit_file": "edit", "create_file": "doc", "undo_edit": "undo", "take_note": "note", "read_notes": "note",
          "write_document": "doc", "make_resume": "doc", "remember": "note", "recall": "note", "forget": "trash", "desktop_pet": "app", "jarvis_colour": "brightness", "type_text": "keyboard", "press_keys": "keyboard", "take_down": "keyboard", "take_back": "keyboard",
          "dictation": "mic", "mouse": "mouse", "clipboard": "clipboard", "volume": "volume", "brightness": "brightness",
          "media": "media", "play_music": "media", "wifi": "wifi", "computer_status": "health", "screenshot": "camera", "power": "power", "clock": "clock",
          "timer": "timer", "search_web": "globe", "look_up": "globe", "listen_to": "mic", "weather": "weather", "check_mail": "read", "read_mail": "read", "show_mail": "open", "write_mail": "edit", "attach_files": "doc", "mail_from": "open", "send_mail": "globe", "answered": "chat", "startup": "power",
          "shutdown": "power", "kill_switch": "stop", "look": "eye", "who_is_there": "face", "take_photo": "camera", "learn_face": "face",
          "camera_feature": "eye", "hand_control": "hand", "greeted": "face"}
_FEATURES = {"greet": "Greet you when you sit down", "lock": "Lock when you leave", "pause": "Pause when you look away", "hands": "Hand control",
             "all": "All camera features"}


def icon(action: str) -> str:
    return _ICONS.get(action, "spark")


def _level(noun: str, a: dict) -> str:
    if a.get("mute") is True:
        return "Mute" if noun == "Volume" else noun
    if a.get("mute") is False:
        return "Unmute"
    if a.get("level") not in (None, ""):
        return f"{noun} to {a['level']}%"
    if a.get("change") not in (None, ""):
        change = int(float(a["change"]))
        return f"{noun} {'+' if change > 0 else ''}{change}"
    return f"Check the {noun.lower()}"


def label(action: str, a: dict[str, Any] | None = None) -> str:
    """"open_anything", {"name": "Notepad"} -> "Open Notepad"."""
    a = a or {}
    name = str(a.get("name") or a.get("file") or "").strip()
    if action == "open_anything":
        return f"Open {name}" if name else "Open something"
    if action == "window":
        verb = _WINDOW.get(str(a.get("action")), str(a.get("action", "")).replace("_", " ").capitalize())
        return verb if a.get("action") == "show_desktop" else f"{verb} {name or 'the window'}"
    if action == "jarvis_app":
        return "Open Jarvis's app" if a.get("show", True) not in (False, "false") else "Close Jarvis's app"
    if action == "play_music":
        return f"Play {a.get('what') or a.get('by') or 'music'} on Spotify"
    if action == "desktop_pet":
        return "Show the desktop pet" if a.get("show", True) not in (False, "false") else "Hide the desktop pet"
    if action == "jarvis_colour":
        return f"Change Jarvis's colour to {a['colour']}" if a.get("colour") else f"Jarvis's colour follows {'its mood' if a.get('follow') == 'mood' else 'the time of day'}"
    if action == "make_resume":
        return "Make a resume for a job"
    if action == "write_document":
        return f"Write a document: {a.get('topic', '')}".rstrip(": ")
    simple = {
        "list_windows": "List the open windows", "find_files": f"Find files: {a.get('name') or a.get('kind') or ''}".rstrip(": "),
        "read_file": f"Read {name}", "edit_file": f"Change {name}", "create_file": f"Create {name}", "undo_edit": "Undo the last change",
        "remember": "Write into the notebook", "recall": "Look in the notebook", "forget": "Delete from the notebook",
        "take_note": "Take a note", "read_notes": "Read your notes", "type_text": "Type text", "take_down": "Type what you said",
        "take_back": "Erase what was typed", "press_keys": f"Press {a.get('keys', '')}".strip(),
        "dictation": "Start dictation" if a.get("on", True) not in (False, "false") else "Stop dictation",
        "mouse": f"Mouse: {str(a.get('action', '')).replace('_', ' ')}", "clipboard": f"Clipboard: {a.get('action', 'read')}",
        "volume": _level("Volume", a), "brightness": _level("Brightness", a),
        "media": _MEDIA.get(str(a.get("action")), "Media"),
        "wifi": "Turn Wi-Fi on" if a.get("on") not in (False, "false") else "Turn Wi-Fi off",
        "computer_status": f"Check the {a.get('about') or 'laptop'}", "screenshot": "Take a screenshot",
        "power": _POWER.get(str(a.get("action")), "Power"), "clock": f"Tell the {a.get('about') or 'time'}",
        "search_web": f"Search {a.get('site') or 'the web'}: {a.get('query', '')}".rstrip(": "),
        "look_up": f"Look up: {a.get('question', '')}".rstrip(": "),
        "listen_to": f"Listen to {a.get('file') or 'the newest recording'}",
        "check_mail": "Search your mail" if a.get("search") else "Check your mail",   # without the words: the task list is saved
        "read_mail": "Read a mail", "show_mail": "Show a mail", "attach_files": "Add files to the mail",
        "write_mail": "Write a mail", "mail_from": "Choose the mail ID", "send_mail": "Send the mail",
        "weather": f"Weather{' in ' + str(a['place']) if a.get('place') else ''}",
        "look": f"Look through the camera: {a.get('question', '')}".rstrip(": "), "who_is_there": "See who is there",
        "take_photo": "Take a photo", "learn_face": "Forget your face" if a.get("forget") in (True, "true", "True") else "Learn your face",
        "camera_feature": f"{_FEATURES.get(str(a.get('feature')), 'Camera')}: {'on' if a.get('on') not in (False, 'false', 'False') else 'off'}",
        "hand_control": "Hand control ended", "greeted": "Said hello",
        "startup": "Jarvis started", "shutdown": "Jarvis stopped", "kill_switch": "Emergency stop",
    }
    if action == "timer":
        what = a.get("action", "set")
        if what == "set" or a.get("seconds"):
            minutes = float(a.get("seconds") or 0) / 60
            span = f"{minutes:g} min" if minutes >= 1 else f"{float(a.get('seconds') or 0):g} s"
            return f"Set a {span} timer{': ' + str(a['label']) if a.get('label') else ''}"
        return {"cancel": "Cancel the timers", "check": "Check the timers"}.get(what, "Timer")
    return simple.get(action) or action.replace("_", " ").capitalize()


# How an action ended, as the app shows it
OUTCOMES = {"allowed": "done", "you said yes": "done", "you said no": "declined", "refused by the rules": "refused",
            "not possible": "failed", "failed": "failed", "stopped": "stopped", "cancelled": "stopped"}


def outcome(verdict: str, ok: bool | None) -> str:
    state = OUTCOMES.get(verdict, "done")
    return "failed" if state == "done" and ok is False else state
