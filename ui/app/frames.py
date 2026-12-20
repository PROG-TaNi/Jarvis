"""Hands the camera's latest picture to the app's screen. It only ever exists in memory."""
from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider


class CameraPictures(QQuickImageProvider):
    def __init__(self, bridge):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._bridge = bridge

    def requestImage(self, name: str, size: QSize, wanted: QSize) -> QImage:
        picture = QImage.fromData(self._bridge.jpeg, "JPG")
        return picture if not picture.isNull() else QImage(4, 3, QImage.Format.Format_RGB32)
