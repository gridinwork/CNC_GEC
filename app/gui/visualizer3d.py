"""A lightweight rotatable/tiltable 3D-ish view: table grid + toolpath + live tool position.

No OpenGL dependency - this is a software wireframe projection (rotate, then orthographic
project), drawn with plain QPainter. Good enough to see where the spindle is on the table and
to watch a job run; not a photorealistic renderer.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..grbl.protocol import ToolpathResult
from .. import theme

Point3 = tuple[float, float, float]


class _Canvas(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(320)
        self.setMouseTracking(False)
        self.yaw = -45.0
        self.pitch = 55.0
        self.zoom = 1.0
        self.pan = [0.0, 0.0]
        self._base_scale = 1.0
        self._center: Point3 = (0.0, 0.0, 0.0)

        self._table = (-300.0, 0.0, -300.0, 0.0, -80.0, 0.0)  # xmin,xmax,ymin,ymax,zmin,zmax (work coords)
        self._result = ToolpathResult()
        self._tool_pos: Point3 = (0.0, 0.0, 0.0)
        self._highlight_until = -1

        self._dragging = False
        self._last_mouse = QPointF()
        self._fit_view()

    # -- public API ------------------------------------------------------
    def set_table(self, table_work: tuple[float, float, float, float, float, float]) -> None:
        self._table = table_work
        self._fit_view()
        self.update()

    def set_toolpath(self, result: ToolpathResult) -> None:
        self._result = result
        self._highlight_until = -1
        self.update()

    def set_highlight(self, up_to_index: int) -> None:
        self._highlight_until = up_to_index
        self.update()

    def set_tool_position(self, x: float, y: float, z: float) -> None:
        self._tool_pos = (x, y, z)
        self.update()

    def set_view(self, yaw: float, pitch: float) -> None:
        self.yaw, self.pitch = yaw, max(1.0, min(89.0, pitch))
        self.update()

    def reset_zoom(self) -> None:
        self.zoom = 1.0
        self.pan = [0.0, 0.0]
        self._fit_view()
        self.update()

    # -- camera / projection ------------------------------------------------
    def _fit_view(self) -> None:
        xmin, xmax, ymin, ymax, zmin, zmax = self._table
        self._center = ((xmin + xmax) / 2, (ymin + ymax) / 2, (zmin + zmax) / 2)
        self._base_scale = 1.0  # recomputed lazily against widget size in paintEvent

    def _project(self, p: Point3, scale: float, w: int, h: int) -> QPointF:
        x, y, z = p[0] - self._center[0], p[1] - self._center[1], p[2] - self._center[2]
        yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
        rx = x * math.cos(yaw) - y * math.sin(yaw)
        ry = x * math.sin(yaw) + y * math.cos(yaw)
        ry2 = ry * math.cos(pitch) - z * math.sin(pitch)
        sx = w / 2 + (rx * scale) * self.zoom + self.pan[0]
        sy = h / 2 - (ry2 * scale) * self.zoom + self.pan[1]
        return QPointF(sx, sy)

    def _fit_scale(self, w: int, h: int) -> float:
        xmin, xmax, ymin, ymax, zmin, zmax = self._table
        corners = [(x, y, z) for x in (xmin, xmax) for y in (ymin, ymax) for z in (zmin, zmax)]
        pts = [self._project_unscaled(c) for c in corners]
        if not pts:
            return 1.0
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        span_x = max(max(xs) - min(xs), 1e-6)
        span_y = max(max(ys) - min(ys), 1e-6)
        margin = 40
        return max(min((w - margin) / span_x, (h - margin) / span_y), 1e-6)

    def _project_unscaled(self, p: Point3) -> tuple[float, float]:
        x, y, z = p[0] - self._center[0], p[1] - self._center[1], p[2] - self._center[2]
        yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
        rx = x * math.cos(yaw) - y * math.sin(yaw)
        ry = x * math.sin(yaw) + y * math.cos(yaw)
        ry2 = ry * math.cos(pitch) - z * math.sin(pitch)
        return rx, ry2

    # -- mouse interaction -----------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._dragging = True
        self._last_mouse = event.position()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._dragging = False

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._dragging:
            return
        pos = event.position()
        dx = pos.x() - self._last_mouse.x()
        dy = pos.y() - self._last_mouse.y()
        self._last_mouse = pos
        if event.buttons() & Qt.MouseButton.RightButton:
            self.pan[0] += dx
            self.pan[1] += dy
        else:
            self.yaw = (self.yaw + dx * 0.4) % 360
            self.pitch = max(1.0, min(89.0, self.pitch - dy * 0.4))
        self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        self.zoom = max(0.2, min(8.0, self.zoom * (1.0 + delta * 0.001)))
        self.update()

    # -- paint -----------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme.BG_INPUT))
        w, h = self.width(), self.height()
        scale = self._fit_scale(w, h)

        def proj(p: Point3) -> QPointF:
            return self._project(p, scale, w, h)

        xmin, xmax, ymin, ymax, zmin, zmax = self._table

        # grid on the table surface (z = zmax, i.e. the configured "top" reference plane)
        grid_pen = QPen(QColor(theme.BORDER), 1)
        divisions = 10
        painter.setPen(grid_pen)
        for i in range(divisions + 1):
            t = i / divisions
            x = xmin + (xmax - xmin) * t
            painter.drawLine(proj((x, ymin, zmax)), proj((x, ymax, zmax)))
            y = ymin + (ymax - ymin) * t
            painter.drawLine(proj((xmin, y, zmax)), proj((xmax, y, zmax)))

        # table border, thicker
        border_pen = QPen(QColor(theme.FG_DIM), 2)
        painter.setPen(border_pen)
        corners = [(xmin, ymin, zmax), (xmax, ymin, zmax), (xmax, ymax, zmax), (xmin, ymax, zmax)]
        for i in range(4):
            painter.drawLine(proj(corners[i]), proj(corners[(i + 1) % 4]))

        # axes ticks at the origin (0,0,zmax), if inside the table
        if xmin <= 0 <= xmax and ymin <= 0 <= ymax:
            origin = proj((0, 0, zmax))
            painter.setPen(QPen(QColor("#d94f4f"), 2))
            painter.drawLine(origin, proj((min(xmax, 0 + (xmax - xmin) * 0.08), 0, zmax)))
            painter.setPen(QPen(QColor("#4fd97d"), 2))
            painter.drawLine(origin, proj((0, min(ymax, 0 + (ymax - ymin) * 0.08), zmax)))

        # toolpath
        rapid_pen = QPen(Qt.GlobalColor.darkGray, 1, Qt.PenStyle.DashLine)
        feed_pen = QPen(QColor(theme.ACCENT), 1.6)
        done_pen = QPen(QColor(theme.GOOD), 1.6)
        for i, seg in enumerate(self._result.segments):
            p1 = proj(seg.start)
            p2 = proj(seg.end)
            if seg.kind == "rapid":
                painter.setPen(rapid_pen)
            elif self._highlight_until >= 0 and i < self._highlight_until:
                painter.setPen(done_pen)
            else:
                painter.setPen(feed_pen)
            painter.drawLine(p1, p2)

        # tool position: a vertical line from the table surface up/down to the tool, plus a marker
        tx, ty, tz = self._tool_pos
        base = proj((tx, ty, zmax))
        tip = proj((tx, ty, tz))
        painter.setPen(QPen(QColor(theme.WARN), 1, Qt.PenStyle.DotLine))
        painter.drawLine(base, tip)
        painter.setPen(QPen(QColor(theme.WARN), 2))
        painter.setBrush(QColor(theme.WARN))
        painter.drawEllipse(tip, 5, 5)

        painter.end()


class Visualizer3D(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.canvas = _Canvas()

        top_btn = QPushButton("Сверху")
        top_btn.clicked.connect(lambda: self.canvas.set_view(0, 89))
        iso_btn = QPushButton("Изометрия")
        iso_btn.clicked.connect(lambda: self.canvas.set_view(-45, 35))
        front_btn = QPushButton("Спереди")
        front_btn.clicked.connect(lambda: self.canvas.set_view(0, 5))
        reset_btn = QPushButton("Сброс масштаба")
        reset_btn.clicked.connect(self.canvas.reset_zoom)

        toolbar = QHBoxLayout()
        for b in (top_btn, iso_btn, front_btn, reset_btn):
            toolbar.addWidget(b)
        toolbar.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(toolbar)
        outer.addWidget(self.canvas, 1)

    # thin delegation so MainWindow can treat this like the old ToolpathView
    def set_table(self, table_work) -> None:
        self.canvas.set_table(table_work)

    def set_toolpath(self, result: ToolpathResult) -> None:
        self.canvas.set_toolpath(result)

    def set_highlight(self, up_to_index: int) -> None:
        self.canvas.set_highlight(up_to_index)

    def set_tool_position(self, x: float, y: float, z: float) -> None:
        self.canvas.set_tool_position(x, y, z)
