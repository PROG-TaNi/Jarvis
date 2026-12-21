"""Puts the phone apps online, in your own free Cloudflare account. Run it once, and again after changing Jarvis:

    .venv\\Scripts\\python phone\\publish.py

What it does:
  1. Makes (once) the key that locks everything your devices share, the laptop's pass, and the notification key. They are
     kept in data/phone.key, locked to your Windows account. The cloud never gets the sharing key.
  2. Builds the Android app for your address.
  3. Uploads the cloud part (a Worker with a small database) and the web app, and gives the cloud your AI keys from .env
     as locked secrets, so the phones can think without the keys ever being on a phone.

It needs CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in .env, and that token needs the permission
"Account - Workers Scripts - Edit" (and Workers AI, which it has already). Nothing secret is printed.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import dotenv_values  # noqa: E402

from core import seal  # noqa: E402

CLOUD = ROOT / "phone" / "cloud"
TOOLS = Path(os.environ.get("JARVIS_BUILD") or Path.home() / "JarvisBuild")
WRANGLER = TOOLS / "cloudflare" / "node_modules" / "wrangler" / "bin" / "wrangler.js"
AI_KEYS = ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "DEEPGRAM_API_KEY")
NAME = "jarvis"
HOW_TO_FIX = """
Your Cloudflare token isn't allowed to upload Workers yet. To fix it (2 minutes):
  1. Open dash.cloudflare.com/profile/api-tokens and click Edit next to your Jarvis token.
  2. Under Permissions, click "+ Add more": Account | Workers Scripts | Edit.
  3. Continue to summary, then Update token. The token itself stays the same, so .env doesn't change.
Then run this again."""
NO_SUBDOMAIN = """
Your Cloudflare account has no workers.dev address yet. To make it (1 minute):
  Open dash.cloudflare.com, click Compute (Workers) on the left, and follow "Get started" until it shows your
  <name>.workers.dev address (you don't have to create anything there). Then run this again."""


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def push_key() -> dict:
    """The notification key (VAPID): the cloud signs with it, so phones know notifications really come from your Jarvis."""
    from cryptography.hazmat.primitives.asymmetric import ec
    k = ec.generate_private_key(ec.SECP256R1())
    n = k.private_numbers()
    return {"kty": "EC", "crv": "P-256", "x": b64u(n.public_numbers.x.to_bytes(32, "big")), "y": b64u(n.public_numbers.y.to_bytes(32, "big")),
            "d": b64u(n.private_value.to_bytes(32, "big"))}


def wrangler(*args: str, env: dict, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["node", str(WRANGLER), *args], cwd=CLOUD, env=env, input=stdin, capture_output=True, text=True, encoding="utf-8")
    out = r.stdout + r.stderr
    if check and r.returncode:
        if any(s in out for s in ("Authentication error", "10000", "not authorized", "Unauthorized", "No access to the specified resource")):
            raise SystemExit(HOW_TO_FIX)
        raise SystemExit(f"wrangler {args[0]} failed:\n{out[-2500:]}")
    return r


def subdomain(account: str, token: str) -> str:
    """Your <name>.workers.dev, or "" if the token may not read it (then the first upload tells us)."""
    import httpx
    r = httpx.get(f"https://api.cloudflare.com/client/v4/accounts/{account}/workers/subdomain", headers={"Authorization": f"Bearer {token}"}, timeout=20)
    if r.status_code == 401:
        raise SystemExit(HOW_TO_FIX)
    return (r.json().get("result") or {}).get("subdomain") or "" if r.status_code == 200 else ""


def deploy(env: dict) -> str:
    """Uploads the cloud and the web app; returns the address Cloudflare gives it."""
    import re
    out = wrangler("deploy", env=env)
    found = re.search(rf"https://{NAME}\.[a-z0-9-]+\.workers\.dev", out.stdout + out.stderr)
    return found.group(0) if found else ""


def main() -> int:
    env_file = dotenv_values(ROOT / ".env")
    account, token = env_file.get("CLOUDFLARE_ACCOUNT_ID") or "", env_file.get("CLOUDFLARE_API_TOKEN") or ""
    if not (account and token):
        raise SystemExit("Put CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in .env first (the Guide's page \"Limits and new keys\" says how).")
    if not WRANGLER.exists():
        raise SystemExit(f"Cloudflare's upload tool is missing: {WRANGLER}")
    env = os.environ | {"CLOUDFLARE_ACCOUNT_ID": account, "CLOUDFLARE_API_TOKEN": token, "WRANGLER_SEND_METRICS": "false", "CI": "1", "NO_COLOR": "1"}

    from phone import build
    from phone.android import make
    build.write()
    store = seal.Secrets(ROOT / "data" / "phone.key")
    s = store.load() or {}
    fresh = not s
    sub = subdomain(account, token)
    url = f"https://{NAME}.{sub}.workers.dev" if sub else ""
    if not url:   # the first upload tells us the address; the Android app is built for it and uploaded straight after
        print("Uploading to Cloudflare ...")
        url = deploy(env)
        if not url:
            raise SystemExit(NO_SUBDOMAIN)
    print("Your phone app's address:", url)
    s = {"url": url, "pass": s.get("pass") or secrets.token_urlsafe(32), "key": s.get("key") or os.urandom(32).hex(), "push": s.get("push") or push_key()}
    make.build(url)
    print("Uploading to Cloudflare ...")
    deploy(env)
    keys = {k: env_file[k] for k in AI_KEYS if env_file.get(k)}
    locked = {"OWNER_HASH": hashlib.sha256(s["pass"].encode()).hexdigest(), "PUSH_KEY": json.dumps(s["push"]), "PUSH_CONTACT": url, **keys}
    with tempfile.TemporaryDirectory() as tmp:   # wrangler reads them from a file; it's deleted straight after
        f = Path(tmp) / "s.json"
        f.write_text(json.dumps(locked), encoding="utf-8")
        wrangler("secret", "bulk", str(f), env=env)
    store.save(s)

    import time

    import httpx
    ok = False
    for _ in range(30):   # a new workers.dev address needs a few minutes for its certificate
        try:
            hello = httpx.get(f"{url}/api/hello", timeout=20)
            if ok := hello.status_code == 200 and bool(hello.json().get("push")):
                break
        except httpx.HTTPError:
            pass
        time.sleep(10)
    print(f"Online: {url}" if ok else f"Uploaded. {url} isn't answering yet: a new address can take up to 15 minutes. Try it in a browser later.")
    print("AI keys given to the cloud:", ", ".join(k.split("_")[0].title() for k in keys) or "none")
    print("\nNext: " + ("restart Jarvis on the laptop, then " if fresh else "") + "open the Phone page of Jarvis's app and click Show a code.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
