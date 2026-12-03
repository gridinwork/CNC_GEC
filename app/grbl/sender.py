"""Streams a G-code job to GRBL using the classic character-counting flow control.

While a job is running the console/MDI line must not be used to send anything else, since every
incoming 'ok'/'error' is attributed to the job queue. The GUI disables manual sending while running.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from .protocol import strip_comment

RX_BUFFER_SIZE = 120  # GRBL's serial RX buffer is 128 bytes; keep a safety margin


class JobSender(QObject):
    started = Signal()
    finished = Signal(bool)  # True = completed, False = stopped early
    progress = Signal(int, int)  # current_line, total_lines
    line_sent = Signal(int, str)
    paused_changed = Signal(bool)
    job_error = Signal(str)

    def __init__(self, connection) -> None:
        super().__init__()
        self._conn = connection
        self._lines: list[str] = []
        self._next_index = 0
        self._pending: list[int] = []  # char counts of lines sent but not yet acked
        self._running = False
        self._paused = False
        self._conn.console_line.connect(self._on_console_line)

    @property
    def running(self) -> bool:
        return self._running

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def total_lines(self) -> int:
        return len(self._lines)

    def load_lines(self, lines: list[str]) -> None:
        cleaned = []
        for raw in lines:
            line = strip_comment(raw)
            if line:
                cleaned.append(line)
        self._lines = cleaned

    def start(self) -> None:
        if self._running or not self._lines or not self._conn.is_connected:
            return
        self._next_index = 0
        self._pending = []
        self._running = True
        self._paused = False
        self.started.emit()
        self._pump()

    def pause(self) -> None:
        if not self._running or self._paused:
            return
        self._paused = True
        self._conn.feed_hold()
        self.paused_changed.emit(True)

    def resume(self) -> None:
        if not self._running or not self._paused:
            return
        self._paused = False
        self._conn.cycle_start()
        self.paused_changed.emit(False)
        self._pump()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._paused = False
        self._lines = []
        self._pending = []
        self.finished.emit(False)

    def _pump(self) -> None:
        if not self._running or self._paused:
            return
        while self._next_index < len(self._lines):
            line = self._lines[self._next_index]
            needed = len(line) + 1
            if sum(self._pending) + needed > RX_BUFFER_SIZE and self._pending:
                break
            # Book-keeping happens *before* send_line(): if the reply comes back
            # synchronously (same-thread signal delivery), _on_console_line must
            # already see consistent state, or it would re-enter _pump and resend
            # this same line forever.
            index = self._next_index
            self._pending.append(needed)
            self._next_index += 1
            self._conn.send_line(line)
            self.line_sent.emit(index, line)
            self.progress.emit(self._next_index, len(self._lines))

    def _on_console_line(self, text: str, is_outgoing: bool) -> None:
        if is_outgoing or not self._running:
            return
        if text == "ok" or text.startswith("error:"):
            if text.startswith("error:"):
                self.job_error.emit(text)
            if self._pending:
                self._pending.pop(0)
            if self._next_index >= len(self._lines) and not self._pending:
                self._running = False
                self.finished.emit(True)
                return
            # Deferred, not a direct call: keeps this reentrancy-safe even if a reply
            # ever arrives synchronously (e.g. a same-thread/mock connection).
            QTimer.singleShot(0, self._pump)
