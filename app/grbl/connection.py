"""Serial connection to a GRBL controller: a background reader thread plus a status poller.

Real-time single-byte commands (?, !, ~, Ctrl-X) are written directly to the port and never
queued behind normal G-code lines, matching GRBL's own expectations.
"""
from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover - reported to the user at startup instead
    serial = None
    list_ports = None

from .protocol import MachineState, parse_status

REALTIME_STATUS = b"?"
REALTIME_FEED_HOLD = b"!"
REALTIME_CYCLE_START = b"~"
REALTIME_SOFT_RESET = b"\x18"
REALTIME_JOG_CANCEL = b"\x85"

FEED_OV_RESET, FEED_OV_INC10, FEED_OV_DEC10, FEED_OV_INC1, FEED_OV_DEC1 = (
    b"\x90", b"\x91", b"\x92", b"\x93", b"\x94",
)
RAPID_OV_100, RAPID_OV_50, RAPID_OV_25 = b"\x95", b"\x96", b"\x97"
SPINDLE_OV_RESET, SPINDLE_OV_INC10, SPINDLE_OV_DEC10, SPINDLE_OV_INC1, SPINDLE_OV_DEC1 = (
    b"\x99", b"\x9A", b"\x9B", b"\x9C", b"\x9D",
)


def available_ports() -> list[str]:
    if list_ports is None:
        return []
    return [p.device for p in list_ports.comports()]


class _ReaderThread(QThread):
    line_received = Signal(str)
    io_error = Signal(str)

    def __init__(self, ser) -> None:
        super().__init__()
        self._ser = ser
        self._running = True

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        buf = b""
        while self._running:
            try:
                chunk = self._ser.read(256)
            except Exception as exc:  # noqa: BLE001 - surface any serial failure to the UI
                self.io_error.emit(str(exc))
                return
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                text = raw.decode("utf-8", errors="replace").strip("\r").strip()
                if text:
                    self.line_received.emit(text)


class GrblConnection(QObject):
    connected_changed = Signal(bool)
    state_changed = Signal(object)  # MachineState
    console_line = Signal(str, bool)  # text, is_outgoing
    # object, not dict: PySide6 tries to convert a `dict` signal payload to a C++ QVariantMap,
    # which requires string keys - our {int: str} settings dict fails that copy-convert silently.
    settings_received = Signal(object)  # {number: raw_value}
    alarm = Signal(str)
    error = Signal(str)

    # Emitted to ask for a connect/disconnect from any thread (e.g. the API server's worker
    # thread): connected with Qt.QueuedConnection below, so the actual work (and the QTimer it
    # starts) always runs on this object's own thread, never the caller's.
    _connect_requested = Signal(str, int)
    _disconnect_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ser = None
        self._reader: _ReaderThread | None = None
        self._write_lock = threading.Lock()
        self._state = MachineState()
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(250)
        self._poll_timer.timeout.connect(self._poll_status)
        self._settings_buffer: list[str] = []
        self._collecting_settings = False
        self._connect_requested.connect(self.connect_to, Qt.ConnectionType.QueuedConnection)
        self._disconnect_requested.connect(self.close_connection, Qt.ConnectionType.QueuedConnection)

    def connect_to_threadsafe(self, port: str, baud: int = 115200) -> None:
        """Safe to call from any thread (used by the HTTP API): always runs on this object's
        own thread, so the status-poll QTimer and reader thread are created there, not on the
        caller's thread."""
        self._connect_requested.emit(port, baud)

    def disconnect_threadsafe(self) -> None:
        self._disconnect_requested.emit()

    @property
    def is_connected(self) -> bool:
        return self._ser is not None and self._ser.is_open

    @property
    def state(self) -> MachineState:
        return self._state

    def connect_to(self, port: str, baud: int = 115200) -> None:
        if serial is None:
            self.error.emit("Модуль pyserial не установлен")
            return
        if self.is_connected:
            self.close_connection()
        try:
            self._ser = serial.Serial(port, baudrate=baud, timeout=0.2)
        except Exception as exc:  # noqa: BLE001
            self.error.emit(f"Не удалось открыть {port}: {exc}")
            self._ser = None
            return
        time.sleep(1.8)  # Arduino resets on DTR toggle; GRBL needs a moment to boot
        try:
            self._ser.reset_input_buffer()
        except Exception:  # noqa: BLE001
            pass
        self._reader = _ReaderThread(self._ser)
        self._reader.line_received.connect(self._on_line)
        self._reader.io_error.connect(self._on_io_error)
        self._reader.start()
        self._poll_timer.start()
        self.connected_changed.emit(True)
        self.console_line.emit(f"-- подключено к {port} @ {baud} --", False)

    def close_connection(self) -> None:
        self._poll_timer.stop()
        if self._reader is not None:
            self._reader.stop()
            self._reader.wait(1000)
            self._reader = None
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:  # noqa: BLE001
                pass
        self._ser = None
        self._state = MachineState()
        self.connected_changed.emit(False)
        self.state_changed.emit(self._state)
        self.console_line.emit("-- отключено --", False)

    # -- outgoing --------------------------------------------------------
    def send_line(self, text: str) -> None:
        if not self.is_connected:
            return
        line = text.strip()
        if not line:
            return
        with self._write_lock:
            try:
                self._ser.write((line + "\n").encode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                self.error.emit(str(exc))
                return
        self.console_line.emit(line, True)

    def send_realtime(self, byte: bytes) -> None:
        if not self.is_connected:
            return
        with self._write_lock:
            try:
                self._ser.write(byte)
            except Exception as exc:  # noqa: BLE001
                self.error.emit(str(exc))

    def request_status(self) -> None:
        self.send_realtime(REALTIME_STATUS)

    def feed_hold(self) -> None:
        self.send_realtime(REALTIME_FEED_HOLD)

    def cycle_start(self) -> None:
        self.send_realtime(REALTIME_CYCLE_START)

    def soft_reset(self) -> None:
        self.send_realtime(REALTIME_SOFT_RESET)

    def unlock(self) -> None:
        self.send_line("$X")

    def request_settings(self) -> None:
        self._collecting_settings = True
        self._settings_buffer = []
        self.send_line("$$")

    def write_setting(self, number: int, value: str) -> None:
        self.send_line(f"${number}={value}")

    def cancel_jog(self) -> None:
        self.send_realtime(REALTIME_JOG_CANCEL)

    def _step_override(self, target_percent: float, reset: bytes, inc10: bytes, dec10: bytes,
                        inc1: bytes, dec1: bytes) -> None:
        target = max(10, min(200, round(target_percent)))
        self.send_realtime(reset)
        delta = target - 100
        steps10, rem = divmod(abs(delta), 10)
        for _ in range(steps10):
            self.send_realtime(inc10 if delta > 0 else dec10)
        for _ in range(rem):
            self.send_realtime(inc1 if delta > 0 else dec1)

    def set_feed_override(self, percent: float) -> None:
        self._step_override(percent, FEED_OV_RESET, FEED_OV_INC10, FEED_OV_DEC10, FEED_OV_INC1, FEED_OV_DEC1)

    def set_spindle_override(self, percent: float) -> None:
        self._step_override(percent, SPINDLE_OV_RESET, SPINDLE_OV_INC10, SPINDLE_OV_DEC10,
                             SPINDLE_OV_INC1, SPINDLE_OV_DEC1)

    def set_rapid_override(self, level: int) -> None:
        self.send_realtime({100: RAPID_OV_100, 50: RAPID_OV_50, 25: RAPID_OV_25}.get(level, RAPID_OV_100))

    # -- incoming ----------------------------------------------------------
    def _poll_status(self) -> None:
        self.request_status()

    def _on_io_error(self, message: str) -> None:
        self.error.emit(message)
        self.close_connection()

    def _on_line(self, text: str) -> None:
        if text.startswith("<") and text.endswith(">"):
            new_state = parse_status(text, self._state)
            if new_state is not None:
                self._state = new_state
                self.state_changed.emit(new_state)
            return
        self.console_line.emit(text, False)
        if text.startswith("ALARM"):
            self.alarm.emit(text)
        if self._collecting_settings:
            if text.startswith("$"):
                self._settings_buffer.append(text)
                return
            if text == "ok":
                from .protocol import parse_settings

                self.settings_received.emit(parse_settings(self._settings_buffer))
                self._collecting_settings = False
                self._settings_buffer = []
