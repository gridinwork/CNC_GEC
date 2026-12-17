"""A small local HTTP/JSON API so an AI assistant (or any script) can drive the machine.

Runs in its own thread via http.server.ThreadingHTTPServer. All state-changing calls are handed
off to the Qt GrblConnection/JobSender objects, which are thread-safe for this purpose: writes go
through a lock, and signals emitted from this thread are queued automatically to the GUI thread.

Endpoints (JSON in/out), all except /status and /ports require header  X-Api-Token: <token>:
  GET  /status                      -> machine state, connection, job progress
  GET  /ports                       -> available serial ports
  GET  /settings                    -> last known GRBL $$ table (request a refresh first in the app)
  POST /connect   {port, baud}      -> open the serial connection
  POST /disconnect {}               -> close it
  POST /command   {line}            -> send one raw line (G-code or $ command)
  POST /jog       {dx, dy, dz, feed}-> relative jog
  POST /job/load  {gcode: [lines]}  -> load a job without touching the file dialog
  POST /job/start {}  /pause {} /resume {} /stop {}
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ..grbl.connection import available_ports
from ..grbl.protocol import MachineState


class ApiState:
    """Shared, thread-safe snapshot the HTTP handler reads from and writes commands into."""

    def __init__(self, connection, job_sender, cfg: dict, tool_state) -> None:
        self.connection = connection
        self.job_sender = job_sender
        self.cfg = cfg
        self.tool_state = tool_state
        self._lock = threading.Lock()
        self._last_state = MachineState()
        self._last_settings: dict[int, str] = {}
        self._job_progress = (0, 0)
        connection.state_changed.connect(self._on_state)
        connection.settings_received.connect(self._on_settings)
        job_sender.progress.connect(self._on_progress)

    def _on_state(self, st: MachineState) -> None:
        with self._lock:
            self._last_state = st

    def _on_settings(self, settings: dict) -> None:
        with self._lock:
            self._last_settings = dict(settings)

    def _on_progress(self, current: int, total: int) -> None:
        with self._lock:
            self._job_progress = (current, total)

    def snapshot(self) -> dict:
        with self._lock:
            st = self._last_state
            current, total = self._job_progress
        return {
            "connected": self.connection.is_connected,
            "state": st.state,
            "work_position": {"x": st.wpos[0], "y": st.wpos[1], "z": st.wpos[2]},
            "machine_position": {"x": st.mpos[0], "y": st.mpos[1], "z": st.mpos[2]},
            "feed": st.feed,
            "spindle_speed": st.speed,
            "overrides": {"feed": st.overrides[0], "rapid": st.overrides[1], "spindle": st.overrides[2]},
            "job": {"running": self.job_sender.running, "paused": self.job_sender.paused,
                    "current_line": current, "total_lines": total},
            "tool": {
                "z_locked": self.tool_state.z_locked(),
                "use_library": self.tool_state.use_library,
                "selected": self.tool_state.selected.label() if self.tool_state.selected else None,
            },
        }

    def settings_snapshot(self) -> dict:
        with self._lock:
            return dict(self._last_settings)


def make_handler(state: ApiState):
    class Handler(BaseHTTPRequestHandler):
        server_version = "CNCTechnolabAPI/1.0"

        def log_message(self, fmt, *args):  # noqa: A003 - silence default stderr logging
            pass

        def _send_json(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            token = state.cfg.get("api_token") or ""
            if not token:
                return True
            return self.headers.get("X-Api-Token") == token

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", 0) or 0)
            if length <= 0:
                return {}
            try:
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return {}

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            if self.path == "/status":
                self._send_json(200, state.snapshot())
            elif self.path == "/ports":
                self._send_json(200, {"ports": available_ports()})
            elif self.path == "/settings":
                if not self._authorized():
                    self._send_json(401, {"error": "unauthorized"})
                    return
                self._send_json(200, {"settings": state.settings_snapshot()})
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._authorized():
                self._send_json(401, {"error": "unauthorized"})
                return
            body = self._read_json()
            conn = state.connection
            job = state.job_sender
            try:
                if self.path == "/connect":
                    conn.connect_to_threadsafe(body.get("port", ""), int(body.get("baud", 115200)))
                    self._send_json(200, {"ok": True})
                elif self.path == "/disconnect":
                    conn.disconnect_threadsafe()
                    self._send_json(200, {"ok": True})
                elif self.path == "/command":
                    line = str(body.get("line", "")).strip()
                    if not line:
                        self._send_json(400, {"error": "missing 'line'"})
                        return
                    conn.send_line(line)
                    self._send_json(200, {"ok": True})
                elif self.path == "/jog":
                    dx, dy, dz = float(body.get("dx", 0)), float(body.get("dy", 0)), float(body.get("dz", 0))
                    if dz != 0 and state.tool_state.z_locked():
                        self._send_json(409, {"error": "z_locked: выберите фрезу в библиотеке "
                                                        "или отключите её использование в настройках"})
                        return
                    feed = float(body.get("feed", state.cfg.get("jog_feed", 800)))
                    conn.send_line(f"$J=G91 G21 X{dx:.3f} Y{dy:.3f} Z{dz:.3f} F{feed:.0f}")
                    self._send_json(200, {"ok": True})
                elif self.path == "/job/load":
                    lines = body.get("gcode") or []
                    job.load_lines([str(x) for x in lines])
                    self._send_json(200, {"ok": True, "lines": job.total_lines})
                elif self.path == "/job/start":
                    job.start()
                    self._send_json(200, {"ok": True})
                elif self.path == "/job/pause":
                    job.pause()
                    self._send_json(200, {"ok": True})
                elif self.path == "/job/resume":
                    job.resume()
                    self._send_json(200, {"ok": True})
                elif self.path == "/job/stop":
                    job.stop()
                    conn.feed_hold()  # estop: also halt what is already buffered in GRBL
                    threading.Timer(0.25, conn.soft_reset).start()
                    self._send_json(200, {"ok": True})
                else:
                    self._send_json(404, {"error": "not found"})
            except Exception as exc:  # noqa: BLE001 - never crash the API thread on bad input
                self._send_json(500, {"error": str(exc)})

    return Handler


class ApiServer:
    def __init__(self, connection, job_sender, cfg: dict, tool_state) -> None:
        self.state = ApiState(connection, job_sender, cfg, tool_state)
        self.cfg = cfg
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> str | None:
        if self._httpd is not None:
            return None
        port = int(self.cfg.get("api_port", 8787))
        try:
            self._httpd = ThreadingHTTPServer(("0.0.0.0", port), make_handler(self.state))
        except OSError as exc:
            return f"Не удалось запустить API на порту {port}: {exc}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return None

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
