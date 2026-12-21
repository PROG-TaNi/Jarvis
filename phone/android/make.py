"""Builds the Android app (an APK) without Android Studio or Gradle, from the tools in JarvisBuild (or JARVIS_BUILD):
aapt2 -> javac -> d8 -> zip -> zipalign -> apksigner. About a minute.

    .venv\\Scripts\\python phone\\android\\make.py                 # for the cloud address in data/phone.key
    .venv\\Scripts\\python phone\\android\\make.py --url https://jarvis.example.workers.dev

The signing key is made once and kept in data/android (never in git): Android only installs an update that is signed with
the same key, so keep that folder. The finished app is also copied to phone/web/jarvis.apk, where the phone downloads it.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TOOLS = Path(os.environ.get("JARVIS_BUILD") or Path.home() / "JarvisBuild")
OUT = HERE / "build"
KEYS = ROOT / "data" / "android"
MODELS = {"melspectrogram.onnx": "melspectrogram.onnx", "embedding_model.onnx": "embedding_model.onnx", "hey_jarvis.onnx": "hey_jarvis_v0.1.onnx"}
ABI = "arm64-v8a"   # nearly every Android phone from the last eight years


def run(*cmd, env: dict | None = None) -> None:
    jdk = TOOLS / "jdk"   # the build tools run on this Java, whatever else is installed
    env = (env or dict(os.environ)) | {"JAVA_HOME": str(jdk), "PATH": f"{jdk / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"}
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, env=env)
    if r.returncode:
        raise SystemExit(f"{Path(str(cmd[0])).name} failed:\n{(r.stdout + r.stderr)[-3000:]}")


def tool(name: str) -> Path:
    for p in (TOOLS / "build-tools" / name, TOOLS / "jdk" / "bin" / name):
        if p.exists():
            return p
    raise SystemExit(f"{name} is missing in {TOOLS}. Run the tools download first.")


def _signing() -> tuple[Path, str]:
    """The app's signing key: made once, its password kept locked to this Windows account."""
    from core import seal
    KEYS.mkdir(parents=True, exist_ok=True)
    store, pw_file = KEYS / "jarvis.jks", KEYS / "sign.key"
    if store.exists() and pw_file.exists():
        return store, seal.unprotect(pw_file.read_bytes()).decode()
    password = secrets.token_urlsafe(24)
    run(tool("keytool.exe"), "-genkeypair", "-keystore", store, "-storepass", password, "-keypass", password, "-alias", "jarvis",
        "-keyalg", "EC", "-groupname", "secp256r1", "-validity", "10000", "-dname", "CN=Jarvis")
    pw_file.write_bytes(seal.protect(password.encode()))
    return store, password


def cloud_url() -> str:
    from core import seal
    s = seal.Secrets(ROOT / "data" / "phone.key").load()
    return (s or {}).get("url", "")


def build(url: str, copy: bool = True) -> Path:
    if not url.startswith("https://"):
        raise SystemExit("The app needs your cloud's https:// address (phone/publish.py makes it).")
    android_jar = TOOLS / "platform" / "android.jar"
    ort = TOOLS / "onnxruntime"
    if OUT.exists():
        shutil.rmtree(OUT)
    gen, classes, dex, assets = OUT / "gen", OUT / "classes", OUT / "dex", OUT / "assets"
    for d in (gen, classes, dex, assets / "wakeword"):
        d.mkdir(parents=True)
    version = time.strftime("%Y%m%d.%H%M")
    code = int(time.time() // 60) - 29_000_000   # grows with every build, so each one installs over the last

    (OUT / "AndroidManifest.xml").write_text((HERE / "AndroidManifest.xml").read_text(encoding="utf-8").replace("@CODE@", str(code)).replace("@NAME@", version), encoding="utf-8")
    (assets / "jarvis.json").write_text(json.dumps({"url": url.rstrip("/"), "version": version}), encoding="utf-8")
    for name, source in MODELS.items():
        shutil.copyfile(ROOT / "models" / "wakeword" / source, assets / "wakeword" / name)
    pkg = gen / "com" / "jarvis" / "phone"
    pkg.mkdir(parents=True)
    (pkg / "BuildConfig.java").write_text(f'package com.jarvis.phone;\n\nfinal class BuildConfig {{\n    static final String VERSION = "{version}";\n}}\n', encoding="utf-8")

    # 1. resources and the manifest
    run(tool("aapt2.exe"), "compile", "--dir", HERE / "res", "-o", OUT / "res.zip")
    run(tool("aapt2.exe"), "link", "-I", android_jar, "--manifest", OUT / "AndroidManifest.xml", "-o", OUT / "base.apk", "--java", gen,
        "--min-sdk-version", "26", "--target-sdk-version", "35", "-A", assets, OUT / "res.zip")
    # 2. Java -> classes -> dex
    sources = [str(p) for p in (HERE / "src").rglob("*.java")] + [str(p) for p in gen.rglob("*.java")]
    run(tool("javac.exe"), "-source", "8", "-target", "8", "-encoding", "UTF-8", "-nowarn", "-Xlint:-options", "-bootclasspath", android_jar,
        "-classpath", f"{ort / 'classes.jar'}{os.pathsep}{TOOLS / 'build-tools' / 'core-lambda-stubs.jar'}", "-d", classes, *sources)
    run(tool("d8.bat"), "--release", "--min-api", "26", "--lib", android_jar, "--output", dex, ort / "classes.jar", *classes.rglob("*.class"))
    # 3. everything into one zip; the native libraries compressed (extractNativeLibs) to stay small
    unsigned = OUT / "unsigned.apk"
    with zipfile.ZipFile(OUT / "base.apk") as base, zipfile.ZipFile(unsigned, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for item in base.infolist():
            z.writestr(item, base.read(item.filename), compress_type=item.compress_type)
        z.write(dex / "classes.dex", "classes.dex")
        for so in (ort / "jni" / ABI).glob("*.so"):
            z.write(so, f"lib/{ABI}/{so.name}")
    aligned = OUT / "aligned.apk"
    run(tool("zipalign.exe"), "-p", "-f", "4", unsigned, aligned)
    # 4. signed
    store, password = _signing()
    apk = OUT / "jarvis.apk"
    run(tool("apksigner.bat"), "sign", "--ks", store, "--ks-key-alias", "jarvis", "--ks-pass", "env:JARVIS_SIGN", "--key-pass", "env:JARVIS_SIGN",
        "--min-sdk-version", "26", "--out", apk, aligned, env=os.environ | {"JARVIS_SIGN": password})
    run(tool("apksigner.bat"), "verify", "--min-sdk-version", "26", apk)
    if copy:
        shutil.copyfile(apk, ROOT / "phone" / "web" / "jarvis.apk")
    print(f"Android app: {apk} ({apk.stat().st_size / 1_048_576:.1f} MB), version {version}")
    return apk


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(ROOT))
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", help="your cloud's address; normally read from data/phone.key")
    p.add_argument("--no-copy", action="store_true", help="don't put it in phone/web for downloading")
    a = p.parse_args(argv)
    build(a.url or cloud_url(), copy=not a.no_copy)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
