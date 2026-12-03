"""Paints the probe grid: outline before probing, a blue-to-red heat grid once points are measured."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..grbl.heightmap import HeightMap
from .. import theme


class HeightmapGridView(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(180)
        self._hmap: HeightMap | None = None

    def set_heightmap(self, hmap: HeightMap | None) -> None:
        self._hmap = hmap
        self.update()

    def _transform(self, hmap: HeightMap):
        margin = 16
        avail_w = max(self.width() - 2 * margin, 10)
        avail_h = max(self.height() - 2 * margin, 10)
        scale = min(avail_w / max(hmap.width, 1e-6), avail_h / max(hmap.height, 1e-6))

        def to_screen(x: float, y: float):
            sx = margin + (x - hmap.origin_x) * scale
            sy = self.height() - margin - (y - hmap.origin_y) * scale
            return sx, sy

        return to_screen, scale

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.BG_INPUT)
        hmap = self._hmap
        if hmap is None:
            painter.setPen(QPen(Qt.GlobalColor.darkGray))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Карта высот не создана")
            painter.end()
            return

        to_screen, scale = self._transform(hmap)
        cell_w = hmap.step_x * scale
        cell_h = hmap.step_y * scale

        values = list(hmap.points.values())
        zmin, zmax = (min(values), max(values)) if values else (0.0, 0.0)
        span = max(zmax - zmin, 1e-6)

        for iy in range(hmap.rows - 1):
            for ix in range(hmap.cols - 1):
                x0 = hmap.origin_x + ix * hmap.step_x
                y0 = hmap.origin_y + iy * hmap.step_y
                sx, sy = to_screen(x0, y0 + hmap.step_y)
                rect = QRectF(sx, sy, cell_w, cell_h)
                corners = [(ix, iy), (ix + 1, iy), (ix, iy + 1), (ix + 1, iy + 1)]
                have = [hmap.points[c] for c in corners if c in hmap.points]
                if have:
                    t = (sum(have) / len(have) - zmin) / span
                    color = QColor.fromHsvF(max(0.0, min(0.66, 0.66 - 0.66 * t)), 0.75, 0.85)
                    painter.fillRect(rect, color)
                painter.setPen(QPen(QColor(theme.BORDER), 1))
                painter.drawRect(rect)

        # probed point markers
        painter.setPen(QPen(QColor(theme.FG), 1))
        for (ix, iy) in hmap.points:
            x = hmap.origin_x + ix * hmap.step_x
            y = hmap.origin_y + iy * hmap.step_y
            sx, sy = to_screen(x, y)
            painter.drawEllipse(QRectF(sx - 2, sy - 2, 4, 4))

        painter.end()
