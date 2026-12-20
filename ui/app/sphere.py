"""The holographic sphere as a Qt Quick item: `HoloSphere { colour: ...; accent: ... }`. Whoever shows it calls `turn(seconds)` for each new picture."""
from __future__ import annotations

from PySide6.QtCore import Property, QRectF, Qt, Signal, Slot
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtQml import qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

from ui.app.holo import Hologram, colours, glass

BIGGEST = 560   # pixels: a bigger one is drawn at this size and stretched


def _rgb(c: QColor) -> tuple[int, int, int]:
    """Rounded a little, so a slowly changing colour doesn't need new tables all the time."""
    return tuple(min(255, round(v / 3) * 3) for v in (c.red(), c.green(), c.blue()))


def _image(pixels) -> QImage:
    return QImage(pixels.data, pixels.shape[1], pixels.shape[0], pixels.shape[1] * 4, QImage.Format.Format_ARGB32_Premultiplied)


def _value(name: str, kind, changed):
    """A property for QML that only keeps its value: the next picture uses it."""
    def get(self):
        return getattr(self, name)

    def put(self, value):
        if value != getattr(self, name):
            setattr(self, name, value)
            self.changed.emit()
    return Property(kind, get, put, notify=changed)


class HoloSphere(QQuickPaintedItem):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._colour, self._accent, self._glass = QColor("#FF961E"), QColor(0, 0, 0, 0), True
        self._level, self._x, self._y, self._core, self._blink = 0.0, 0.0, 0.0, 1.0, 1.0
        self._holo: Hologram | None = None
        self._behind, self._behind_for = None, None
        self._body = self._rings = None
        self.setAntialiasing(False)

    def _side(self) -> int:
        window = self.window()
        return max(48, min(BIGGEST, round(min(self.width(), self.height()) * (window.effectiveDevicePixelRatio() if window else 1))))

    @Slot(float)
    def turn(self, seconds: float) -> None:
        """Move on by this much time, and draw."""
        if self.width() < 8 or self.height() < 8:
            return
        side = self._side()
        if self._holo is None or self._holo.side != side:
            old, self._holo = self._holo, Hologram(side)
            if old is not None:   # the same pose at the new size
                self._holo.take_pose(old)
        self._holo.step(seconds)
        apart = self._accent.alpha() > 0
        body, rings = self._holo.picture(colours(_rgb(self._colour)), colours(_rgb(self._accent)) if apart else None, self._level, (self._x, self._y), self._core, self._blink)
        self._body, self._rings = _image(body), _image(rings) if apart else None
        self.update()

    def paint(self, painter: QPainter) -> None:
        if self._body is None:
            return
        side = min(self.width(), self.height())
        where = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self._body.width() >= BIGGEST)
        if self._glass:
            wanted = (self._body.width(), _rgb(self._colour))
            if self._behind_for != wanted:
                soft = _image(glass(96, wanted[1])).copy()   # it has no sharp edges, so a small one will do
                self._behind, self._behind_for = soft.scaled(wanted[0], wanted[0], Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation), wanted
            painter.drawImage(where, self._behind)
        painter.drawImage(where, self._body)
        if self._rings is not None:
            painter.drawImage(where, self._rings)

    colour = _value("_colour", QColor, changed)
    accent = _value("_accent", QColor, changed)      # the rings' own colour. Transparent: the same as the body
    glass = _value("_glass", bool, changed)          # dark glass behind it
    level = _value("_level", float, changed)         # the voice, 0 to 1
    gazeX = _value("_x", float, changed)
    gazeY = _value("_y", float, changed)
    core = _value("_core", float, changed)           # how bright its core is
    blink = _value("_blink", float, changed)


def register() -> None:
    qmlRegisterType(HoloSphere, "Jarvis", 1, 0, "HoloSphere")
