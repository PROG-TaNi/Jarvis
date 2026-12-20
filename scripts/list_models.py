"""Check that the AI models named in config.yaml still exist, and list what each provider offers now.

    .venv\\Scripts\\python scripts\\list_models.py            # every provider you have a key for
    .venv\\Scripts\\python scripts\\list_models.py groq       # one provider

Providers rename and retire models often. If one shows as MISSING, put a current name in
config.yaml. Keys are sent only to that provider's own address. Uses none of the free quota.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brain.clients import Clients  # noqa: E402
from core.config import load_config  # noqa: E402


def wanted(cfg, provider: str) -> list[str]:
    p = cfg.get(f"brain.providers.{provider}")
    names = [m["id"] for m in p["models"]]
    if provider == cfg.get("stt.provider"):
        names += cfg.get(f"stt.{provider}.models")
    return list(dict.fromkeys(names))


async def main() -> int:
    cfg = load_config()
    clients, missing = Clients(cfg), 0
    only = set(sys.argv[1:])
    for name, p in cfg.get("brain.providers").items():
        if only and name not in only:
            continue
        if not clients.has_key(name):
            print(f"[{name}] skipped: {p['api_key_env']} is not set in .env")
            continue
        if name == "cloudflare":
            print(f"[{name}] has no list to ask for. Try its models with: .venv\\Scripts\\python doctor.py --brain")
            continue
        try:
            async with asyncio.timeout(20):
                ids = sorted([m.id.removeprefix("models/") async for m in clients.get(name).models.list()])
        except Exception as e:  # noqa: BLE001  (its message can contain part of the key)
            print(f"[{name}] could not get the list: {type(e).__name__} {getattr(e, 'status_code', '')}".rstrip())
            continue
        print(f"[{name}] {len(ids)} models")
        for n in wanted(cfg, name):
            missing += n not in ids
            print(f"   in config.yaml: {n:40} {'OK' if n in ids else 'MISSING'}")
        free = [i for i in ids if i.endswith(":free")] if name == "openrouter" else ids
        print("".join(f"   - {i}\n" for i in free), end="")
    await clients.close()
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
