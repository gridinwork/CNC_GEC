"""A small hand-drawn end-mill icon, with a red "forbidden" slash when no tool is selected."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .. import theme


class ToolIconWidget(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(30, 30)
        self._crossed = True

    def set_crossed(self, crossed: bool) -> None:
        self._crossed = crossed
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx = w / 2

        # shank
        painter.setPen(QPen(QColor(theme.FG), 2))
        painter.drawLine(cx, h * 0.12, cx, h * 0.55)
        # fluted cutting tip
        tip_rect = QRectF(cx - w * 0.14, h * 0.55, w * 0.28, h * 0.33)
        painter.setBrush(QColor(theme.FG_DIM))
        painter.drawRect(tip_rect)
        for frac in (0.35, 0.65):
            y = h * 0.55 + tip_rect.height() * frac
            painter.drawLine(tip_rect.left(), y, tip_rect.right(), y)
        # collar
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(cx - w * 0.2, h * 0.42, w * 0.4, h * 0.13))

        if self._crossed:
            pen = QPen(QColor(theme.BAD), 2.5)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            margin = 2
            painter.drawEllipse(QRectF(margin, margin, w - 2 * margin, h - 2 * margin))
            painter.drawLine(w * 0.18, h * 0.82, w * 0.82, h * 0.18)

        painter.end()
