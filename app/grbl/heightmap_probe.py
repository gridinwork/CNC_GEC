"""Drives a GRBL probe (G38.2) over a HeightMap's grid, point by point.

Safety: uses G38.2 (alarms on a failed/missed probe) rather than G38.3, so a point that never
touches anything stops the whole sequence in ALARM instead of silently carving straight through
the spoilboard. On any failure or ALARM the sequence aborts; it never attempts to auto-unlock.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QObject, QTimer, Signal

from .heightmap import HeightMap

PRB_RE = re.compile(r"\[PRB:(-?[\d.]+),(-?[\d.]+),(-?[\d.]+):(\d)\]")


class HeightmapProber(QObject):
    progress = Signal(int, int)  # done, total
    point_probed = Signal(int, int, float)  # ix, iy, z
    finished = Signal(bool)  # True = completed all points
    probe_error = Signal(str)

    def __init__(self, connection) -> None:
        super().__init__()
        self._conn = connection
        self._hmap: HeightMap | None = None
        self._queue: list[tuple[int, int, float, float]] = []
        self._z_top = 5.0
        self._z_bottom = -5.0
        self._feed = 100.0
        self._running = False
        self._stage = ""  # "retract" | "move_xy" | "probe"
        self._last_prb: tuple[float, float, float, bool] | None = None
        self._conn.console_line.connect(self._on_line)

    @property
    def running(self) -> bool:
        return self._running

    def start(self, hmap: HeightMap, z_top: float, z_bottom: float, feed: float) -> None:
        if self._running or not self._conn.is_connected:
            return
        self._hmap = hmap
        self._queue = hmap.grid_points()
        self._z_top, self._z_bottom, self._feed = z_top, z_bottom, feed
        self._total = len(self._queue)
        self._running = True
        self._next_point()

    def stop(self) -> None:
        self._running = False
        self._stage = ""
        self._queue = []

    def _send_deferred(self, line: str) -> None:
        # Deferred, not a direct call: keeps this reentrancy-safe even if a reply ever
        # arrives synchronously (e.g. a same-thread/mock connection in tests).
        QTimer.singleShot(0, lambda: self._conn.send_line(line))

    def _next_point(self) -> None:
        if not self._running:
            return
        if not self._queue:
            self._running = False
            self.finished.emit(True)
            return
        self._stage = "retract"
        self._send_deferred(f"G90 G0 Z{self._z_top:.3f}")

    def _on_line(self, text: str, is_outgoing: bool) -> None:
        if is_outgoing or not self._running:
            return
        if text.startswith("ALARM"):
            self._running = False
            self.probe_error.emit(f"Остановлено: {text} (нужна ручная разблокировка $X)")
            self.finished.emit(False)
            return

        m = PRB_RE.match(text)
        if m:
            self._last_prb = (float(m.group(1)), float(m.group(2)), float(m.group(3)), m.group(4) == "1")
            return

        if text != "ok" and not text.startswith("error:"):
            return  # plain status/info line, not relevant to the probe sequence

        if text.startswith("error:"):
            self._running = False
            self.probe_error.emit(f"Ошибка контроллера: {text}")
            self.finished.emit(False)
            return

        # an "ok" arrived: advance the little per-point state machine
        if self._stage == "retract":
            ix, iy, x, y = self._queue[0]
            self._stage = "move_xy"
            self._send_deferred(f"G90 G0 X{x:.3f} Y{y:.3f}")
        elif self._stage == "move_xy":
            self._stage = "probe"
            self._last_prb = None
            self._send_deferred(f"G90 G38.2 Z{self._z_bottom:.3f} F{self._feed:.0f}")
        elif self._stage == "probe":
            ix, iy, x, y = self._queue.pop(0)
            if self._last_prb is None or not self._last_prb[3]:
                self._running = False
                self.probe_error.emit(f"Точка ({x:.1f}, {y:.1f}): касание не зафиксировано")
                self.finished.emit(False)
                return
            z = self._last_prb[2]
            self._hmap.set_point(ix, iy, z)
            self.point_probed.emit(ix, iy, z)
            self.progress.emit(self._total - len(self._queue), self._total)
            self._next_point()
