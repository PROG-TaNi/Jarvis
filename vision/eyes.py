"""Jarvis's eyes: one thread that owns the camera, and shares its pictures with whatever needs them.

The thread is asleep nearly all the time. The camera, and with it the camera's light, is only on while
- you asked about something it should look at, or for a photo,
- you are teaching it your face,
- hand control is on, or the app shows the camera's picture,
- Jarvis checks whether you're still there (a glance, see vision/presence.py),
- "pause when I look away" is on, and something is playing.

Pictures never leave this file except to the one who asked: photo() for a question of yours, preview pictures for the app.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from concurrent.futures import Future, InvalidStateError
from dataclasses import dataclass
from typing import Callable

from core.paths import DATA
from tools import win
from vision.camera import WHY, Camera, NoPicture, Size, cv, too_dark, used_by_others
from vision.faces import FaceFinder, KnownFace, Learner
from vision.presence import LookAway, Plan, Presence, Sight

log = logging.getLogger("jarvis.eyes")

FEATURES = ("greet", "lock", "pause", "hands")
# Why the camera's light is on, for the app and the icon by the clock
REASONS = {"photo": "taking a picture", "who": "seeing who is there", "learn": "learning your face", "hands": "hand control", "preview": "showing you its picture",
           "away": "seeing whether you look away", "presence": "seeing whether you're there"}

_VIEW: Size = (640, 480)      # for faces: large enough to find someone leaning back
_SETTLE_S = 1.2               # the first pictures are often too dark to conclude that nobody is there
_HANDS_S, _HANDS_IDLE_S = 1 / 16, 0.25
_NO_HAND_S = 90.0             # hand control ends by itself when there has been no hand for this long
_PREVIEW_S, _PREVIEW_FOR_S = 0.1, 120.0
_LOOK_AWAY_S = 0.5
_WHO_S = 2.4                  # how long to look for a face, or for yours among others
_LEARN_S = 30.0
_RETRY_S = 30.0               # after a problem with the camera
_FACE_S = 5.0                 # greeting is on, but it doesn't know you: how often to see if scripts/learn_face.py has run


@dataclass(frozen=True)
class Who:
    """Who is in front of the camera."""
    people: int
    you: bool
    known: bool   # has Jarvis learned your face?


class Eyes(threading.Thread):
    def __init__(self, cfg, *, data=DATA, camera: Camera | None = None, booster=None, clock: Callable[[], float] = time.monotonic,
                 idle: Callable[[], float] | None = None, locked: Callable[[], bool] | None = None, tracker: Callable | None = None,
                 busy: Callable[[], bool] = used_by_others):
        super().__init__(name="eyes", daemon=True)
        get = cfg.get
        self.camera = camera or Camera(int(get("camera.index", 0)))
        self._small: Size = (int(get("camera.width", 320)), int(get("camera.height", 240)))
        self._photo: Size = (int(get("camera.photo_width", 1280)), int(get("camera.photo_height", 720)))
        self._clock, self._booster, self._busy = clock, booster, busy
        self._idle, self._locked = idle or (lambda: win.idle_seconds()), locked or (lambda: win.locked())
        self._faces = FaceFinder(cfg.file("camera.face_finder"))
        self.known = KnownFace(cfg.file("camera.face_recogniser"), data / "face.bin")
        self._new_tracker = tracker or self._mediapipe
        self._hand_model = cfg.file("camera.hand_tracker")
        self.listeners: list[Callable[[str, dict], None]] = []   # told what happens, from this thread
        self.plugged: Callable[[], bool] = lambda: True

        self._presence = Presence(clock(), float(get("camera.lock_after_s", 60)))
        self._look_away = LookAway()
        self._on = {"greet": bool(get("camera.greet", False)), "lock": bool(get("camera.lock_when_away", False)),
                    "pause": bool(get("camera.pause_media_when_away", False)), "hands": False}
        self._apply_presence()
        self._glance = Plan()
        self._playing = False
        self._preview_until = 0.0
        self._due: dict[str, float] = {}
        self._opened_at = 0.0
        self._dark = ""                  # what too_dark() said about the last picture
        self._hands = None               # (tracker, gestures, pointer) while hand control is on
        self._hand_seen_at = 0.0
        self._hand_points = None
        self._sign = ""                  # the gesture it recognises, for the app's picture
        self._drawn: list[dict] = []     # faces, likewise
        self._named_at = 0.0
        self._learning: float | None = None
        self._hint = ""
        self.problem = ""                # why it can't see: a key of WHY
        self._retry_at = 0.0
        self._requests: queue.SimpleQueue[tuple[str, Future, object]] = queue.SimpleQueue()
        self._wake = threading.Event()
        self._starting, self._telling = threading.Lock(), threading.RLock()
        self._quit = False
        self._cancel = False
        self._why = ""
        self._told = None

    # --- from other threads -----------------------------------------------------------------------------------

    def photo(self) -> Future:
        """One good picture, for a question or a photo you asked for. Fails with NoPicture."""
        return self._ask("photo")

    def who(self) -> Future:
        """Who is there? -> Who. Nothing leaves the laptop for this."""
        return self._ask("who")

    def learn(self, on_progress: Callable[[float, str], None] = lambda done, hint: None) -> Future:
        """Learn your face, which takes about ten seconds. -> how many pictures were good enough."""
        return self._ask("learn", on_progress)

    def forget(self) -> bool:
        known = self.known.forget()
        self._apply_presence()
        self._changed()
        return known

    def is_on(self, feature: str) -> bool:
        return self._on[feature]

    def set(self, feature: str, on: bool) -> None:
        if feature not in FEATURES:
            raise KeyError(feature)
        if self._on[feature] != on:
            self._on[feature] = on
            if feature == "hands" and not on:
                self._let_go()
            self._apply_presence()
            self._retry_at, self.problem = 0.0, ""
            self._changed()
        self.begin()

    def set_limit(self, seconds: float) -> None:
        self._presence.limit_s = float(seconds)
        self._due.pop("presence", None)
        self._changed()
        self._wake.set()

    @property
    def playing(self) -> bool:
        """Is music or a video playing? Kept up to date by core/lookout.py."""
        return self._playing

    @playing.setter
    def playing(self, on: bool) -> None:
        self._playing = on
        self._wake.set()

    def preview(self, on: bool) -> None:
        """Show the camera's picture in the app. Ends by itself after two minutes, unless it's asked for again."""
        self._preview_until = self._clock() + _PREVIEW_FOR_S if on else 0.0
        self._retry_at = 0.0
        self._changed()
        self.begin()

    def stop(self) -> None:
        """The kill switch: let go of the mouse at once, and stop learning or showing pictures."""
        self._let_go()
        if self._on["hands"]:
            self._on["hands"] = False
            self._tell("hands_off", why="stopped")
        self._cancel, self._preview_until = True, 0.0
        self._wake.set()

    def begin(self) -> None:
        """Start the thread if there is anything to do for it."""
        with self._starting:
            if not self.is_alive() and not self._quit and self._needed:
                self.start()
        self._wake.set()

    def close(self) -> None:
        self._quit = self._cancel = True
        self._let_go()
        self._wake.set()
        if self.is_alive():
            self.join(3)

    @property
    def _needed(self) -> bool:
        return any(self._on.values()) or self._preview_until > 0 or not self._requests.empty()

    @property
    def status(self) -> dict:
        """What the app shows."""
        is_open = self.camera.is_open
        return {"on": is_open, "why": self._why if is_open else "", "reason": REASONS.get(self._why, "") if is_open else "", **self._on, "hands_ready": self._hands is not None,
                "preview": self._preview_until > 0, "face_known": self.known.known, "learned_at": self.known.learned_at or 0,
                "learning": -1 if self._learning is None else round(self._learning, 2), "hint": self._hint, "problem": self.problem,
                "problem_text": as_sentence(WHY[self.problem][0]) if self.problem else "", "lock_after_s": self._presence.limit_s}

    def _ask(self, what: str, extra=None) -> Future:
        answer: Future = Future()
        self._cancel = False
        self._requests.put((what, answer, extra))
        self.begin()
        return answer

    def _tell(self, event: str, **data) -> None:
        for listener in self.listeners:
            try:
                listener(event, data)
            except Exception:  # noqa: BLE001
                log.exception("an eyes listener failed")

    def _changed(self) -> None:
        """Pass on the state if it's new."""
        with self._telling:   # several threads come here, and the last word has to be the latest
            if (now := self.status) != self._told:
                self._told = now
                self._tell("status", status=now)

    def _apply_presence(self) -> None:
        self._presence.lock = self._on["lock"]
        self._presence.greet = self._on["greet"] and self.known.known   # it has to know who you are first

    def _let_go(self) -> None:
        """Nothing moves or clicks any more, from this moment on. The rest is tidied up by the thread."""
        if hands := self._hands:
            hands[2].close()

    # --- the thread ----------------------------------------------------------------------------------------------

    def run(self) -> None:
        while not self._quit:
            try:
                wait = self._round()
            except NoPicture as e:
                wait = self._trouble(e.why)
            except Exception:  # noqa: BLE001  (whatever went wrong, the next question deserves a fresh start)
                log.exception("the camera thread stumbled")
                self._off()
                wait = 10.0
            self._changed()
            if wait is None or wait > 0:
                self._wake.wait(wait)
            self._wake.clear()
        self._end_hands()
        self._off()

    def _round(self) -> float | None:
        """One turn of the loop. Returns how long to sleep before the next one; None = until something changes."""
        try:
            request = self._requests.get_nowait()
        except queue.Empty:
            pass
        else:
            self._serve(*request)
            return 0
        now = self._clock()
        if self._on["greet"] and self.known.changed_on_disk():
            self._apply_presence()
        if not self._on["hands"]:
            self._end_hands()
        if self._preview_until and now > self._preview_until:
            self._preview_until = 0.0
        if not self._needed or now < self._retry_at:
            self._off()
            return self._retry_at - now if self._needed else None
        if self._on["hands"] and self._hands is None:
            self._start_hands()

        # Hand control needs the camera all the time, and shows that you're here anyway.
        watching = self._presence.on and self._hands is None
        glance_now = watching and now >= self._due.get("presence", 0)
        if glance_now:
            self._follow(self._presence.step(now, self._idle(), self._locked()), now)
            glance_now = self._glance.look
        away = self._on["pause"] and (self._playing or self._look_away.paused) and not self._locked()
        users = {"hands": self._hands is not None, "preview": self._preview_until > 0, "away": away, "presence": watching and self._glance.look}
        active = [name for name, on in users.items() if on]
        if not active:
            self._off()
            if watching:
                return max(self._due["presence"] - now, 0.05)
            return _FACE_S if self._on["greet"] and not self.known.known else None
        self._why = active[0]
        self._open_for(active)
        due = [name for name in active if (glance_now if name == "presence" else now >= self._due.get(name, 0))]
        if due:
            picture = self._read()
            for name in due:
                getattr(self, f"_for_{name}")(picture, self._clock())
            if glance_now and not self._glance.look:
                return 0   # it has seen enough, so the camera goes off right away
        left = [self._due[name] for name in active if name in self._due]
        return max(min(left) - self._clock(), 0) if left else 0

    def _open_for(self, users: list[str]) -> None:
        size = _VIEW if "preview" in users or "presence" in users else self._small
        if self.camera.is_open and self.camera.size in (size, _VIEW):   # opening it again takes half a second
            return
        unasked = not {"hands", "preview"} & set(users)
        if unasked and not self.camera.is_open and self._busy():
            raise NoPicture("busy")   # you're probably in a video call: don't get in the way
        if self._booster and users == ["presence"] and self._presence.here:
            self._booster.on("eyes")   # a glance is over sooner that way, so the camera's light too
        self.camera.open(size)
        self._opened_at = self._clock()
        self._changed()

    def _read(self, asked: bool = False):
        """`asked`: this look is for a question of yours. If there's nothing to see, that is the answer, and needs no notification."""
        picture = self.camera.read()
        self._dark = too_dark(picture)
        if not asked and (not self._dark or not self._settling):
            self._report(self._dark)
        return picture

    @property
    def _settling(self) -> bool:
        """The camera has only just been switched on, and is still getting used to the light."""
        return self._clock() - self._opened_at < _SETTLE_S

    def _off(self) -> None:
        if self.camera.is_open:
            self.camera.close()
            self._faces.rest()
            self.known.rest()
            self._drawn, self._hand_points = [], None
        if self._booster:
            self._booster.off("eyes")

    def _report(self, why: str) -> None:
        if why != self.problem:
            self.problem = why
            if why:
                log.warning("the camera can't see anything: %s", why)
                self._tell("problem", why=why)

    def _trouble(self, why: str) -> float:
        """No picture. Say so, and leave the camera alone for a while."""
        self._report(why)
        if self._on["hands"]:
            self._on["hands"] = False
            self._end_hands()
            self._tell("hands_off", why=why)
        if self._presence.on:   # not being able to look is no reason to think that you have left
            now = self._clock()
            self._follow(self._presence.step(now, self._idle(), self._locked(), Sight.UNCLEAR), now)
        self._preview_until = 0.0
        self._off()
        self._retry_at = self._clock() + _RETRY_S
        return _RETRY_S

    # --- things you ask for -----------------------------------------------------------------------------------------

    def _serve(self, what: str, answer: Future, extra) -> None:
        if not answer.set_running_or_notify_cancel():
            return
        self._why = what
        try:
            result = getattr(self, f"_do_{what}")(extra)
            self.problem = ""
        except NoPicture as e:   # whoever asked hears about it, so there is no need to tell the listeners
            self.problem, result = e.why if e.why != "stopped" else self.problem, e
        except Exception as e:  # noqa: BLE001
            log.exception("could not do %s", what)
            result = e
        if self._hands is None and not self._preview_until:
            self._off()
        self._changed()
        try:
            answer.set_exception(result) if isinstance(result, BaseException) else answer.set_result(result)
        except InvalidStateError:
            pass

    def _do_photo(self, _):
        self._opened_at = self._clock()
        return self.camera.photo(self._photo, on_open=self._changed)

    def _do_who(self, _) -> Who:
        self._open_for(["preview"])
        started, most = self._clock(), 0
        while self._clock() - started < _WHO_S and not self._cancel:
            picture = self._read(asked=True)
            if self._dark == "black" and not self._settling:
                break
            faces = self._faces.find(picture)
            most = max(most, len(faces))
            if faces and (not self.known.known or any(self.known.is_you(picture, f) for f in faces)):
                return Who(len(faces), self.known.known, self.known.known)
            time.sleep(0.1)
        if not most and self._dark:
            raise NoPicture(self._dark)
        return Who(most, False, self.known.known)

    def _do_learn(self, on_progress) -> int:
        learner, started = Learner(self._faces, self.known), self._clock()
        self._learning = 0.0
        try:
            self._open_for(["preview"])
            while not learner.done and self._clock() - started < _LEARN_S:
                if self._cancel:
                    raise NoPicture("stopped")
                picture = self._read(asked=True)
                learner.feed(picture)
                self._learning = learner.progress
                self._hint = as_sentence(WHY[self._dark][0]) if self._dark and not self._settling else learner.hint
                on_progress(self._learning, self._hint)
                self._show(picture, self._clock())
                self._changed()
                time.sleep(0.12)
            if len(learner.signatures) < 3:
                if self._dark:
                    raise NoPicture(self._dark)
                return 0
            self.known.learn(learner.signatures)
            self._apply_presence()
            return len(learner.signatures)
        finally:
            self._learning, self._hint = None, ""

    # --- is anybody there? --------------------------------------------------------------------------------------------

    def _follow(self, plan: Plan, now: float) -> None:
        self._glance, self._due["presence"] = plan, now + plan.wait_s
        if plan.event == "left":
            self._presence.look_for_return_s = 600.0 if self.plugged() else 150.0
        if plan.event:
            self._tell(plan.event, away_s=plan.away_s)

    def _for_presence(self, picture, now: float) -> None:
        sight = self._sight(picture)
        if sight in (Sight.NOBODY, Sight.UNCLEAR) and self._settling:
            self._due["presence"] = now + 0.15
            return
        self._follow(self._presence.step(now, self._idle(), self._locked(), sight), now)

    def _sight(self, picture) -> Sight:
        faces = self._faces.find(picture)
        if not faces:
            return Sight.UNCLEAR if self._dark else Sight.NOBODY
        return Sight.YOU if self._glance.who and any(self.known.is_you(picture, f) for f in faces[:3]) else Sight.SOMEONE

    def _for_away(self, picture, now: float) -> None:
        self._due["away"] = now + _LOOK_AWAY_S
        faces = self._faces.find(picture)
        facing = None if not faces and self._dark else any(f.facing for f in faces)
        if self._settling and not facing:
            return
        if order := self._look_away.step(now, facing, self._playing):
            self._playing = order == "play"
            self._tell(order)

    # --- hand control ---------------------------------------------------------------------------------------------------

    def _mediapipe(self):
        from vision.hands import HandTracker

        return HandTracker(self._hand_model)

    def _start_hands(self) -> None:
        from vision.hands import Gestures, Pointer

        if self._booster:
            self._booster.on("hands")   # on battery, Windows would slow the hand tracking down until it's useless
        tracker = None
        try:
            self._why = "hands"
            self._open_for(["hands"])   # first, so it can get used to the light while the hand tracker loads
            tracker = self._new_tracker()
            self._dark = too_dark(self.camera.read())
            if self._dark == "black":
                raise NoPicture("black")
        except BaseException:
            if tracker:
                tracker.close()
            if self._booster:
                self._booster.off("hands")
            raise
        pointer = Pointer()
        pointer.start()
        self._hands, self._hand_seen_at = (tracker, Gestures(), pointer), self._clock()
        self._tell("hands_on")

    def _end_hands(self) -> None:
        hands, self._hands = self._hands, None
        if hands:
            hands[2].close()
            hands[0].close()
            self._hand_points = None
            self._presence.seen(self._clock())
            if self._booster:
                self._booster.off("hands")

    def _for_hands(self, picture, now: float) -> None:
        tracker, gestures, pointer = self._hands
        points = self._hand_points = tracker.find(picture, now)
        if points is not None:
            self._hand_seen_at = now
        hidden = now - self._hand_seen_at
        self._due["hands"] = now + (_HANDS_S if hidden < 3 else _HANDS_IDLE_S)
        gesture = gestures.feed(points, now, picture.shape[1] / picture.shape[0])
        self._sign = gesture.sign
        if gesture.point:
            (pointer.click if gesture.click else pointer.to)(*gesture.point)
        over = "palm" if gesture.stop else "stopped" if pointer.stopped_by else "no hand" if hidden > _NO_HAND_S else \
            "locked" if self._locked() else ""
        if over:
            self._on["hands"] = False
            self._end_hands()
            self._tell("hands_off", why=over)

    # --- the app's picture ------------------------------------------------------------------------------------------------

    def _for_preview(self, picture, now: float) -> None:
        self._due["preview"] = now + _PREVIEW_S
        self._show(picture, now)

    def _show(self, picture, now: float) -> None:
        """Send one picture to the app, with what Jarvis recognises in it."""
        if not self._preview_until:
            return
        cv2 = cv()
        height, width = picture.shape[:2]
        faces = self._faces.find(picture)[:4]
        if now - self._named_at > 1.0 or len(faces) != len(self._drawn):   # recognising takes a while, so once a second
            self._named_at = now
            names = [self.known.is_you(picture, f) for f in faces]
        else:
            names = [d["you"] for d in self._drawn]
        self._drawn = [{"x": round(f.left / width, 4), "y": round(f.top / height, 4), "w": round(f.width / width, 4),
                        "h": round(f.height / height, 4), "you": bool(you), "facing": bool(f.facing)} for f, you in zip(faces, names)]
        small = cv2.resize(picture, (480, 480 * height // width), interpolation=cv2.INTER_AREA) if width > 480 else picture
        ok, jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            hand = [] if self._hand_points is None else [[round(float(x), 4), round(float(y), 4)] for x, y, _ in self._hand_points]
            self._tell("frame", jpeg=jpeg.tobytes(), faces=self._drawn, hand=hand, sign=self._sign if hand else "", dark=self._dark)


def as_sentence(text: str) -> str:
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "?", "!")) else text + "."
