"""Teach Jarvis your face. Once is enough.

    .venv\\Scripts\\python scripts\\learn_face.py             look at the camera, then turn your head slowly both ways
    .venv\\Scripts\\python scripts\\learn_face.py --check     does Jarvis recognise you?
    .venv\\Scripts\\python scripts\\learn_face.py --forget    forget your face again

You can also say "Hey Jarvis, learn my face", or use the Camera page in the app. What's kept is a list of numbers in
data/face.bin, encrypted for your Windows account. No picture is saved, and nothing leaves the laptop.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import apply_thread_limits, load_config  # noqa: E402
from tools.camera import FEATURE_OF  # noqa: E402
from vision.camera import NoPicture  # noqa: E402
from vision.eyes import Eyes, as_sentence  # noqa: E402


def show(done: float, hint: str) -> None:
    print(f"\r  [{'#' * round(done * 20):20}] {done:4.0%}  {hint:75}", end="", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Teach Jarvis your face")
    ap.add_argument("--check", action="store_true", help="see whether Jarvis recognises you")
    ap.add_argument("--forget", action="store_true", help="forget your face again")
    args = ap.parse_args()
    cfg = load_config()
    apply_thread_limits(cfg)
    for key in FEATURE_OF:   # only this, and nothing that Jarvis may be doing already
        cfg.set(key, False)
    eyes = Eyes(cfg)
    if args.forget:
        print("Forgotten." if eyes.forget() else "Jarvis didn't know your face.")
        return 0
    try:
        if args.check:
            who = eyes.who().result()
            print("Nobody to be seen." if not who.people else "Yes, that's you." if who.you else
                  "I see a face, but I haven't learned yours yet." if not who.known else "I see a face, but not yours.")
            return 0 if who.you else 1
        print("Look at the camera (its light comes on), then turn your head slowly to the left and to the right.")
        good = eyes.learn(show).result()
        print(f"\n{'Done. Jarvis knows your face now.' if good else 'That was not enough. Try again with more light on your face.'}")
        return 0 if good else 1
    except NoPicture as e:
        print(f"\n{as_sentence(e.words[0])}")
        return 1
    finally:
        eyes.close()


if __name__ == "__main__":
    sys.exit(main())
