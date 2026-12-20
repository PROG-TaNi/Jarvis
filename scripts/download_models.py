"""Download the models Jarvis needs (skips files that are already present).

    .venv\\Scripts\\python scripts\\download_models.py           # list what would be downloaded
    .venv\\Scripts\\python scripts\\download_models.py --yes     # download

Sources: openWakeWord GitHub releases, Hugging Face (Systran faster-whisper,
rhasspy/piper-voices, opencv for the face models), Google's MediaPipe storage for
the hand tracker. Silero VAD is copied from the faster-whisper package.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import apply_thread_limits, load_config  # noqa: E402
from core.paths import resolve  # noqa: E402

PIPER_REPO = "rhasspy/piper-voices"
HAND_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"


def human(n: float) -> str:
    return f"{n / 1e6:7.1f} MB"


def plan(cfg) -> list[dict]:
    """Return a list of download jobs: {label, dest, size, fetch}."""
    import faster_whisper
    import openwakeword
    from huggingface_hub import HfApi, hf_hub_download

    jobs: list[dict] = []

    # --- openWakeWord: feature models + wake word, ONNX versions of the release assets ---
    def oww_url(entry: dict) -> str:
        return entry["download_url"].replace(".tflite", ".onnx")

    oww = [
        (oww_url(openwakeword.FEATURE_MODELS["melspectrogram"]), cfg.file("wake_word.melspec_file")),
        (oww_url(openwakeword.FEATURE_MODELS["embedding"]), cfg.file("wake_word.embedding_file")),
        (oww_url(openwakeword.MODELS[cfg.get("wake_word.name")]), cfg.file("wake_word.model_file")),
    ]
    for url, dest in oww:
        jobs.append({"label": f"openWakeWord {dest.name}", "dest": dest, "size": None,
                     "fetch": lambda url=url, dest=dest: _http_download(url, dest)})

    # --- Silero VAD: ships inside faster-whisper ---
    assets = Path(faster_whisper.__file__).parent / "assets"
    vad_src = sorted(assets.glob("silero_vad*.onnx"))[-1]
    vad_dest = cfg.file("vad.model_file")
    jobs.append({"label": f"Silero VAD ({vad_src.name}, local copy)", "dest": vad_dest,
                 "size": vad_src.stat().st_size,
                 "fetch": lambda: (vad_dest.parent.mkdir(parents=True, exist_ok=True), shutil.copy2(vad_src, vad_dest))})

    # --- faster-whisper model ---
    api = HfApi()
    repo = cfg.get("stt.local.hf_repo")
    wdir = cfg.file("stt.local.model_dir")
    info = api.model_info(repo, files_metadata=True)
    wsize = sum((s.size or 0) for s in info.siblings)
    needed = [s.rfilename for s in info.siblings if not s.rfilename.endswith((".md", ".gitattributes"))]
    jobs.append({"label": f"Whisper {repo}", "dest": wdir / "model.bin", "size": wsize,
                 "requires": [wdir / n for n in needed],
                 "fetch": lambda: _hf_snapshot(repo, wdir)})

    # --- Piper voices (paths looked up in the official voices.json) ---
    voices = json.loads(Path(hf_hub_download(PIPER_REPO, "voices.json")).read_text(encoding="utf-8"))
    wanted = [(v["name"], cfg.file(f"tts.voices.{lang}.model_file")) for lang, v in cfg.get("tts.voices").items()]
    wanted += [(name, cfg.file("tts.voices.en.model_file").with_name(f"{name}.onnx")) for name in cfg.get("tts.more_voices", []) or []]
    for name, dest_onnx in wanted:
        entry = voices[name]
        for rel, meta in entry["files"].items():
            if not rel.endswith((".onnx", ".onnx.json")):
                continue
            dest = dest_onnx.with_name(Path(rel).name)
            jobs.append({"label": f"Piper {Path(rel).name}", "dest": dest, "size": meta["size_bytes"],
                         "fetch": lambda rel=rel, dest=dest: _hf_file(PIPER_REPO, rel, dest)})

    # --- the camera's models: faces from OpenCV, hands from Google ---
    for key, repo in (("camera.face_finder", "opencv/face_detection_yunet"), ("camera.face_recogniser", "opencv/face_recognition_sface")):
        dest = cfg.file(key)
        about = next(s for s in api.model_info(repo, files_metadata=True).siblings if s.rfilename == dest.name)
        jobs.append({"label": f"OpenCV {dest.name}", "dest": dest, "size": about.size, "sha256": about.lfs.sha256,
                     "fetch": lambda repo=repo, dest=dest: _hf_file(repo, dest.name, dest)})
    hand = cfg.file("camera.hand_tracker")
    jobs.append({"label": f"MediaPipe {hand.name}", "dest": hand, "size": 7_819_105, "sha256": None,
                 "fetch": lambda: _http_download(HAND_URL, hand)})
    return jobs


def _check(job: dict) -> None:
    """A file that arrived damaged is removed, so it's fetched again."""
    if (wanted := job.get("sha256")) and hashlib.sha256(job["dest"].read_bytes()).hexdigest() != wanted:
        job["dest"].unlink()
        raise OSError(f"{job['dest'].name} arrived damaged")


def _http_download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "jarvis-setup/0.1"})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(dest)


def _hf_file(repo: str, rel: str, dest: Path) -> None:
    from huggingface_hub import hf_hub_download

    tmp_dir = dest.parent / ".hf_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        src = Path(hf_hub_download(repo, rel, local_dir=tmp_dir))
        shutil.move(str(src), dest)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _hf_snapshot(repo: str, dest_dir: Path) -> None:
    from huggingface_hub import snapshot_download

    dest_dir.mkdir(parents=True, exist_ok=True)
    # Resumes: files already complete in local_dir are not downloaded again.
    snapshot_download(repo, local_dir=dest_dir, max_workers=2)


def is_done(job: dict) -> bool:
    return all(p.exists() for p in job.get("requires", [job["dest"]]))


def fetch_with_retry(job: dict, attempts: int = 4) -> None:
    for i in range(1, attempts + 1):
        try:
            job["fetch"]()
            _check(job)
            return
        except Exception as e:  # noqa: BLE001  (network errors come from several libraries)
            if i == attempts:
                raise
            wait = 3 * 2 ** (i - 1)
            print(f"   network error ({type(e).__name__}); retry {i}/{attempts - 1} in {wait}s", flush=True)
            time.sleep(wait)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="actually download")
    args = ap.parse_args()

    cfg = load_config()
    apply_thread_limits(cfg)
    jobs = plan(cfg)

    todo = [j for j in jobs if not is_done(j)]
    print("Models:")
    for j in jobs:
        state = "present" if is_done(j) else "to download"
        size = human(j["size"]) if j["size"] else "   ~1-2 MB"
        print(f"  {state:12} {size}  {j['label']}")
    total = sum(j["size"] or 1_500_000 for j in todo)
    print(f"To download: {len(todo)} item(s), about {total / 1e6:.0f} MB")

    if not todo:
        return 0
    if not args.yes:
        print("Run again with --yes to download.")
        return 0
    for j in todo:
        print(f"-> {j['label']} ...", flush=True)
        fetch_with_retry(j)
        print(f"   saved {j['dest'].relative_to(resolve('.'))} ({j['dest'].stat().st_size / 1e6:.1f} MB)")
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
