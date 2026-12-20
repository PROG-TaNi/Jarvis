"""Finding faces (YuNet) and telling whether one of them is yours (SFace). Everything happens on this laptop.

What Jarvis remembers of your face is a few lists of 128 numbers, encrypted for your Windows account. Never a picture.
"""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from vision.camera import NoPicture, cv

log = logging.getLogger("jarvis.faces")

_SMALL = 320   # looking at a picture this wide takes 6 ms; twice as wide takes 25 ms, but finds faces further away


@dataclass(frozen=True)
class Face:
    left: float                 # where it is, in pixels
    top: float
    width: float
    height: float
    sure: float                 # 0 to 1
    turned: float               # 0 = looking at the camera; beyond 0.35 either way = looking somewhere else
    raw: np.ndarray = field(repr=False, compare=False)

    @property
    def facing(self) -> bool:
        return abs(self.turned) < 0.35


class FaceFinder:
    def __init__(self, model: Path, sure: float = 0.75):
        self._model, self._sure, self._net = model, sure, None

    def find(self, picture) -> list[Face]:
        """All faces, the largest first."""
        small = _SMALL / picture.shape[1]
        return self._find(picture, small) if small >= 1 else self._find(picture, small) or self._find(picture, min(1.0, 2 * small))

    def _find(self, picture, scale: float) -> list[Face]:
        cv2 = cv()
        if self._net is None:
            if not self._model.exists():
                raise NoPicture("models")
            self._net = cv2.FaceDetectorYN.create(str(self._model), "", (_SMALL, 240), self._sure)
        if scale < 1:
            picture = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        self._net.setInputSize((picture.shape[1], picture.shape[0]))
        _, rows = self._net.detect(picture)
        faces = [_face(row / np.array([min(scale, 1)] * 14 + [1], np.float32)) for row in (rows if rows is not None else ())]
        return sorted(faces, key=lambda f: f.width * f.height, reverse=True)

    def rest(self) -> None:
        self._net = None


def _face(row: np.ndarray) -> Face:
    right_eye, left_eye, nose = row[4:6], row[6:8], row[8:10]
    between = left_eye - right_eye
    apart = float(np.hypot(*between)) or 1.0
    # How far the nose is from the middle between the eyes, measured along the line through the eyes.
    turned = float((nose - (right_eye + left_eye) / 2) @ between) / apart ** 2
    return Face(*(float(v) for v in row[:4]), sure=float(row[14]), turned=turned, raw=row.astype(np.float32))


class KnownFace:
    """Your face, once you've said "learn my face"."""

    SAME = 0.42      # how alike two pictures must be. Other people score below 0.35; you, 0.6 or more
    SAMPLES = 10

    def __init__(self, model: Path, file: Path):
        self._model, self._file, self._net = model, file, None
        self._samples: np.ndarray | None = None
        self.learned_at: float | None = None
        self._version = 0
        self.changed_on_disk()

    @property
    def known(self) -> bool:
        return self._samples is not None

    def signature(self, picture, face: Face) -> np.ndarray:
        """The 128 numbers that describe a face."""
        if self._net is None:
            if not self._model.exists():
                raise NoPicture("models")
            self._net = cv().FaceRecognizerSF.create(str(self._model), "")
        numbers = self._net.feature(self._net.alignCrop(picture, face.raw)).ravel().astype(np.float32)
        return numbers / (np.linalg.norm(numbers) or 1)

    def likeness(self, signature: np.ndarray) -> float:
        """How much it looks like you, from about 0 to 1."""
        samples = self._samples   # another thread may be forgetting it right now
        return float(np.sort(samples @ signature)[-3:].mean()) if samples is not None else 0.0

    def is_you(self, picture, face: Face) -> bool:
        return self.known and self.likeness(self.signature(picture, face)) >= self.SAME

    def rest(self) -> None:
        """Give back the 40 MB the model takes. Loading it again takes a quarter of a second."""
        self._net = None

    # --- on disk ---------------------------------------------------------------------------

    def learn(self, signatures: list[np.ndarray]) -> None:
        import win32crypt

        self._samples, self.learned_at = np.stack(signatures[:self.SAMPLES]), time.time()
        data = json.dumps({"model": self._model.stem, "learned_at": self.learned_at,
                           "samples": [[round(float(v), 5) for v in s] for s in self._samples]})
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_bytes(win32crypt.CryptProtectData(data.encode(), "Jarvis", None, None, None, 0))
        os.replace(temp, self._file)
        self._version = self._on_disk()

    def forget(self) -> bool:
        known, self._samples, self.learned_at, self._version = self.known, None, None, 0
        self._file.unlink(missing_ok=True)
        return known

    def changed_on_disk(self) -> bool:
        """scripts/learn_face.py runs on its own. True if it has learned or forgotten your face since the last look."""
        if (version := self._on_disk()) == self._version:
            return False
        self._version, self._samples, self.learned_at = version, None, None
        if version:
            self._load()
        return True

    def _on_disk(self) -> int:
        try:
            return self._file.stat().st_mtime_ns
        except OSError:
            return 0

    def _load(self) -> None:
        import win32crypt

        try:
            saved = json.loads(win32crypt.CryptUnprotectData(self._file.read_bytes(), None, None, None, 0)[1])
            samples = np.array(saved["samples"], np.float32)
            if saved["model"] == self._model.stem and samples.ndim == 2 and samples.shape[1] == 128:
                self._samples, self.learned_at = samples, float(saved["learned_at"])
        except Exception as e:  # noqa: BLE001  (damaged, or from another Windows account: you can just do it again)
            log.warning("could not read what your face looks like (%s); say \"learn my face\" again", type(e).__name__)


class Learner:
    """Collects good, varied pictures of one face. Feed it pictures until `done`."""

    def __init__(self, finder: FaceFinder, known: KnownFace):
        self._finder, self._known = finder, known
        self.signatures: list[np.ndarray] = []
        self._turns: list[float] = []
        self.hint = ""

    @property
    def done(self) -> bool:
        return len(self.signatures) >= KnownFace.SAMPLES

    @property
    def progress(self) -> float:
        return len(self.signatures) / KnownFace.SAMPLES

    def feed(self, picture) -> bool:
        """True if this picture was used."""
        faces = self._finder.find(picture)
        self.hint = ""
        if not faces:
            self.hint = "I can't see a face. Look at the camera, with light on your face."
        elif len(faces) > 1 and faces[1].width > faces[0].width / 3:
            self.hint = "I see more than one person. Please sit alone for a moment."
        elif faces[0].height < picture.shape[0] / 8:
            self.hint = "Come a little closer."
        if self.hint or faces[0].sure < 0.8 or abs(faces[0].turned) > 0.6:
            return False
        # Ten pictures of the same pose teach nothing, so at most three per direction.
        turn = faces[0].turned
        if sum(abs(turn - t) < 0.08 for t in self._turns) >= 3:
            self.hint = "Good. Now turn your head slowly to the left and right."
            return False
        signature = self._known.signature(picture, faces[0])
        if self.signatures and max(float(signature @ s) for s in self.signatures) < KnownFace.SAME:
            return False   # someone else walked in
        self.signatures.append(signature)
        self._turns.append(turn)
        return True
