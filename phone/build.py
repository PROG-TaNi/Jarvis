"""Gets the phone's side ready: gives it the same character, AI models and web links as the laptop.

    .venv\\Scripts\\python phone\\build.py          writes phone/cloud/src/setup.json and phone/web/brain.json
    .venv\\Scripts\\python phone\\build.py --apk    also builds the Android app (see phone/android/make.py)

Both files come from config.yaml and brain/persona.py, so there is only one place to change anything. They hold no keys and
nothing about you.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain import persona   # noqa: E402
from core.config import load_config   # noqa: E402
from core.lines import _LINES   # noqa: E402
from tts import feeling   # noqa: E402

PHONE = ROOT / "phone"


def models(cfg) -> list[dict]:
    """Every model in the order of config.yaml, as the phone needs it."""
    out = []
    for name in cfg.get("brain.order"):
        for m in cfg.get(f"brain.providers.{name}.models"):
            out.append({"provider": name, "id": m["id"], "key": f"{name}/{m['id']}", "params": m.get("params") or {}, "params_hi": m.get("params_hi") or {},
                        "sees": bool(m.get("sees")), "last_resort": bool(m.get("last_resort"))})
    return out


def setup(cfg, version: str) -> dict:
    """For the cloud part."""
    providers = {}
    for name in cfg.get("brain.order"):
        p = cfg.get(f"brain.providers.{name}")
        providers[name] = {"url": "" if name == "cloudflare" else p["base_url"].rstrip("/"), "key": p["api_key_env"], "models": [m["id"] for m in p["models"]]}
    by_key = {m["key"]: m for m in models(cfg)}
    talk = [by_key[k] for k in cfg.get("brain.talk_first") if k in by_key]
    return {"version": version, "providers": providers, "zone": cfg.get("phone.zone", "Asia/Kolkata"),
            "hear": {"groq": cfg.get("stt.groq.models")[0], "cloudflare": cfg.get("stt.cloudflare.model")}, "say": {"deepgram": cfg.get("phone.voices.deepgram", {})},
            "siri": persona.siri_prompt(cfg), "siri_models": [{k: m[k] for k in ("provider", "id", "params")} for m in talk]}


def brain(cfg, version: str) -> dict:
    """For the phone itself."""
    return {"version": version, "name": cfg.get("assistant.name", "Jarvis"), "models": models(cfg), "talk_first": cfg.get("brain.talk_first"), "for_private": cfg.get("brain.for_private"),
            "look_up_with": cfg.get("brain.look_up_with"), "first_word_s": cfg.get("brain.first_word_timeout_s", 5), "max_tokens": cfg.get("brain.max_output_tokens", 800),
            "prompts": persona.for_phone(cfg), "lines": {k: list(v) for k, v in _LINES.items()}, "country": cfg.get("web.country", "India"),
            "feelings": {"names": list(feeling.NAMES), "also": feeling._ALSO, "samples": feeling.SAMPLES}, "links": cfg.get("web.search_links"), "pages": cfg.get("web.pages")}


def write(cfg=None) -> str:
    cfg = cfg or load_config()
    cfg.set("assistant.user_name", "")   # your name reaches the phone sealed, through the notebook, and never through this public file
    version = time.strftime("%Y%m%d.%H%M")
    for file, value in ((PHONE / "cloud" / "src" / "setup.json", setup(cfg, version)), (PHONE / "web" / "brain.json", brain(cfg, version))):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{file.relative_to(ROOT)}: {file.stat().st_size / 1000:.0f} KB")
    return version


if __name__ == "__main__":
    write()
    if "--apk" in sys.argv:
        from phone.android import make

        sys.exit(make.main())
