"""Jarvis.

    .venv\\Scripts\\python main.py                # talk: say "Hey Jarvis"
    .venv\\Scripts\\python main.py --text         # type instead
    .venv\\Scripts\\pythonw main.py --background  # no window: an icon by the clock (this is how Windows starts it)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from core.config import apply_thread_limits, load_config


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jarvis", description="Personal desktop voice assistant")
    ap.add_argument("--text", action="store_true", help="type instead of talking")
    ap.add_argument("--speak", action="store_true", help="with --text: also say the answers aloud")
    ap.add_argument("--mute", action="store_true", help="make no sound")
    ap.add_argument("--debug", action="store_true", help="show the log in this window")
    ap.add_argument("--background", action="store_true", help="no window: run quietly, with an icon by the clock")
    ap.add_argument("--no-tray", action="store_true", help="no icon by the clock")
    ap.add_argument("--config", type=Path, help="path to another config.yaml")
    ap.add_argument("--feed", type=Path, nargs="+", default=[], metavar="WAV", help="testing: hear these files instead of the mic")
    ap.add_argument("--exit-after", type=float, metavar="SECONDS", help="testing: quit by itself")
    args = ap.parse_args(argv)
    if sys.stdout is None or sys.stderr is None:   # started without a console (pythonw)
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")

    from core.paths import DATA

    cfg = load_config(args.config, overrides=DATA / "settings.json")
    apply_thread_limits(cfg)   # before anything loads numpy or onnxruntime

    from core.logging_setup import log_action, setup_logging

    log = setup_logging(cfg, console_level=logging.INFO if args.debug else logging.WARNING)

    from core.app import Options, run_text, run_voice
    from core.windows import only_instance

    options = Options(speak=args.speak, mute=args.mute, feed=args.feed, exit_after=args.exit_after,
                      background=args.background, tray=not args.no_tray)
    mine = True if args.text or args.feed else only_instance()
    if mine is None:
        if args.background:
            return 0   # it's already there, which is all that was wanted
        print("Jarvis is already running (look for its icon by the clock).")
        return 1
    if args.text:
        log_action("startup", mode="text")
    try:
        return asyncio.run(run_text(cfg, options) if args.text else run_voice(cfg, options))
    except KeyboardInterrupt:
        print("\nBye.")
        return 0
    except Exception:
        log.exception("Jarvis stopped because of an error")
        return 1


if __name__ == "__main__":
    sys.exit(main())
