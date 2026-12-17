"""Assembles all panels into a Candle-style dock layout and wires GRBL <-> UI <-> API together."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QDockWidget,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QToolBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import config
from ..api.server import ApiServer
from ..grbl.connection import GrblConnection
from ..grbl.heightmap import apply_heightmap_to_gcode
from ..grbl.heightmap_probe import HeightmapProber
from ..grbl.protocol import parse_toolpath
from ..grbl.sender import JobSender
from ..grbl.transform import rotate_gcode
from ..grbl.tool_library import ToolLibrary, ToolState
from .file_panel import FilePanel
from .heightmap_panel import HeightmapPanel
from .laser_panel import LaserPanel
from .place_panel import PlacePanel
from .panels import (
    ConnectPanel,
    ConsolePanel,
    ControlPanel,
    JogPanel,
    OverridePanel,
    SpindlePanel,
    StatePanel,
)
from .settings_dialog import SettingsDialog
from .tool_library_dialog import ToolLibraryDialog
from .tool_panel import ToolPanel
from .visualizer3d import Visualizer3D

RAPID_LEVELS = (25, 50, 100)


def _scrollable(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidget(widget)
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    # The panel is never narrower than its content, so no horizontal scrolling.
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    widget.ensurePolished()
    area.setMinimumWidth(widget.minimumSizeHint().width() + 14)
    return area


def _stacked(*widgets: QWidget) -> QWidget:
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(4, 4, 4, 4)
    for w in widgets:
        layout.addWidget(w)
    layout.addStretch(1)
    return container


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("CNC Technolab")
        self.resize(1400, 900)

        self.cfg = config.load()
        self.connection = GrblConnection()
        self.job_sender = JobSender(self.connection)
        self.prober = HeightmapProber(self.connection)
        # Deliberately not loaded from config.json: every launch starts with the library check
        # ON and no tool selected, so Z stays locked until the operator consciously picks one.
        self.tool_library = ToolLibrary.load()
        self.tool_state = ToolState()
        self.api_server = ApiServer(self.connection, self.job_sender, self.cfg, self.tool_state)

        self._loaded_gcode_lines: list[str] = []
        self._original_gcode_lines: list[str] = []
        self._rotation = 0.0
        self._toolpath_bounds = (0.0, 0.0, 100.0, 100.0)
        self._current_heightmap = None
        self._use_heightmap = False

        self.connect_panel = ConnectPanel(self.cfg)
        self.state_panel = StatePanel()
        self.control_panel = ControlPanel()
        self.spindle_panel = SpindlePanel()
        self.laser_panel = LaserPanel(self.cfg)
        self.tool_panel = ToolPanel()
        self.jog_panel = JogPanel(self.cfg)
        self.override_panel = OverridePanel()
        self.heightmap_panel = HeightmapPanel()
        self.place_panel = PlacePanel()
        self.console_panel = ConsolePanel()
        self.file_panel = FilePanel()
        self.visualizer = Visualizer3D()

        self._build_central()
        self._build_docks()
        self._build_menu()
        self._wire_signals()
        self._update_z_lock()
        self._update_table_bounds()
        self._start_api()

        self.statusBar().showMessage("Готово")

    # ------------------------------------------------------------------
    def _build_central(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.connect_panel)
        layout.addWidget(self.file_panel)
        layout.addWidget(self.visualizer, 1)
        self.setCentralWidget(central)

    def _build_docks(self) -> None:
        device = _stacked(self.state_panel, self.control_panel, self.spindle_panel, self.laser_panel,
                           self.tool_panel, self.jog_panel)
        dock_device = QDockWidget("Устройство", self)
        dock_device.setObjectName("dockDevice")
        dock_device.setWidget(_scrollable(device))
        dock_device.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable |
                                 QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock_device)

        modification = _stacked(self.place_panel, self.override_panel, self.heightmap_panel)
        dock_mod = QDockWidget("Коррекция / Карта высот", self)
        dock_mod.setObjectName("dockModification")
        dock_mod.setWidget(_scrollable(modification))
        dock_mod.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable |
                              QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock_mod)

        dock_console = QDockWidget("Консоль", self)
        dock_console.setObjectName("dockConsole")
        dock_console.setWidget(self.console_panel)
        dock_console.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable |
                                  QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock_console)

        self.resizeDocks([dock_device], [360], Qt.Orientation.Horizontal)
        self.resizeDocks([dock_mod], [360], Qt.Orientation.Horizontal)
        self.resizeDocks([dock_console], [180], Qt.Orientation.Vertical)

    def _build_menu(self) -> None:
        menu = self.menuBar().addMenu("Меню")
        estop_action = menu.addAction("⛔ АВАРИЙНЫЙ СТОП  (Esc / Pause)")
        estop_action.triggered.connect(self.emergency_stop)
        menu.addSeparator()
        bar = QToolBar("Аварийный стоп", self)
        bar.setObjectName("estopBar")
        bar.setMovable(False)
        self.estop_btn = QPushButton("⛔  СТОП СТАНКА  (Esc)")
        self.estop_btn.setToolTip("Немедленно: остановить программу, затормозить и сбросить контроллер. "
                                  "Шпиндель выключается. Работает всегда, что бы ни выполнялось.")
        self.estop_btn.setMinimumHeight(44)
        self.estop_btn.setStyleSheet("QPushButton{background:#d32f2f;color:white;font-size:18px;"
                                     "font-weight:bold;border-radius:6px;padding:6px 24px}"
                                     "QPushButton:hover{background:#ff3b3b}")
        self.estop_btn.clicked.connect(self.emergency_stop)
        bar.addWidget(self.estop_btn)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
        for key in ("Esc", "Pause"):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
            sc.activated.connect(self.emergency_stop)
        settings_action = menu.addAction("Настройки…")
        settings_action.triggered.connect(self._open_settings)
        menu.addSeparator()
        exit_action = menu.addAction("Выход")
        exit_action.triggered.connect(self.close)

    def _wire_signals(self) -> None:
        c = self.connection
        self.connect_panel.connect_clicked.connect(self._on_connect)
        self.connect_panel.disconnect_clicked.connect(c.close_connection)
        c.connected_changed.connect(self._on_connected_changed)
        c.state_changed.connect(self._on_state_changed)
        c.console_line.connect(self._on_console_line_ui)
        c.error.connect(lambda msg: self.statusBar().showMessage(f"Ошибка: {msg}", 8000))
        c.alarm.connect(lambda msg: self.statusBar().showMessage(msg, 8000))

        self.console_panel.command_entered.connect(self._on_mdi_command)

        self.jog_panel.jog_requested.connect(self._on_jog)
        self.jog_panel.jog_start_continuous.connect(self._on_jog_continuous)
        self.jog_panel.jog_stop.connect(c.cancel_jog)

        self.control_panel.unlock_clicked.connect(c.unlock)
        self.control_panel.reset_clicked.connect(self.emergency_stop)
        self.control_panel.home_clicked.connect(lambda: c.send_line("$H"))
        self.control_panel.hold_clicked.connect(c.feed_hold)
        self.control_panel.resume_clicked.connect(c.cycle_start)
        self.control_panel.check_clicked.connect(lambda: c.send_line("$C"))
        self.control_panel.sleep_clicked.connect(lambda: c.send_line("$SLP"))

        self.state_panel.zero_clicked.connect(self._on_zero)
        self.state_panel.goto_zero_clicked.connect(lambda: c.send_line("G90 G0 X0 Y0"))

        self.spindle_panel.toggle_clicked.connect(self._on_spindle_toggle)
        self.spindle_panel.override_changed.connect(c.set_spindle_override)
        self.laser_panel.send_lines.connect(self._on_laser_lines)
        self.place_panel.move_requested.connect(self._on_place_move)
        self.place_panel.center_requested.connect(self._on_place_center)
        self.place_panel.rotate_requested.connect(self._on_rotate)
        self.place_panel.rotate_reset.connect(lambda: self._on_rotate(None))

        self.tool_panel.use_library_toggled.connect(self._on_tool_use_toggled)
        self.tool_panel.select_clicked.connect(self._on_tool_select_clicked)

        self.override_panel.feed_changed.connect(c.set_feed_override)
        self.override_panel.rapid_changed.connect(self._on_rapid_override)
        self.override_panel.spindle_changed.connect(c.set_spindle_override)

        self.file_panel.file_loaded.connect(self._on_file_loaded)
        self.file_panel.start_clicked.connect(self._on_start_job)
        self.file_panel.pause_clicked.connect(self.job_sender.pause)
        self.file_panel.resume_clicked.connect(self.job_sender.resume)
        self.file_panel.stop_clicked.connect(self.emergency_stop)

        js = self.job_sender
        js.started.connect(lambda: (self.file_panel.set_running(True), self.console_panel.set_enabled_for_mdi(False)))
        js.finished.connect(self._on_job_finished)
        js.progress.connect(self._on_job_progress)
        js.paused_changed.connect(self.file_panel.set_paused)
        js.job_error.connect(lambda msg: self.statusBar().showMessage(msg, 8000))

        hp = self.heightmap_panel
        hp.create_clicked.connect(self._on_heightmap_create)
        hp.stop_clicked.connect(self.prober.stop)
        hp.use_toggled.connect(self._on_heightmap_use_toggled)
        hp.map_changed.connect(self._on_heightmap_changed)
        hp.auto_border_requested.connect(self._on_heightmap_auto_border)

        pr = self.prober
        pr.progress.connect(hp.on_progress)
        pr.point_probed.connect(hp.on_point_probed)
        pr.finished.connect(hp.on_finished)
        pr.probe_error.connect(hp.on_error)
        pr.finished.connect(lambda _ok: self.console_panel.set_enabled_for_mdi(self.connection.is_connected))

    def _start_api(self) -> None:
        if not self.cfg.get("api_enabled", True):
            return
        error = self.api_server.start()
        if error:
            self.statusBar().showMessage(error, 10000)
        else:
            self.statusBar().showMessage(f"API для ИИ запущен на порту {self.cfg.get('api_port', 8787)}", 6000)

    # -- emergency stop --------------------------------------------------
    def emergency_stop(self) -> None:
        """Stop everything NOW: no more lines, feed hold, then soft reset (spindle off,
        GRBL planner buffer flushed). Works regardless of who started the job (GUI or API)."""
        self.job_sender.stop()
        try:
            if self.prober.running:
                self.prober.stop()
        except Exception:  # noqa: BLE001
            pass
        self.file_panel.set_running(False)
        if not self.connection.is_connected:
            self.statusBar().showMessage("Стоп: контроллер не подключён", 8000)
            return
        self.connection.feed_hold()
        QTimer.singleShot(250, self.connection.soft_reset)
        self.statusBar().showMessage("⛔ АВАРИЙНЫЙ СТОП: станок остановлен и сброшен. "
                                     "Перед продолжением нажмите Home ($H).", 15000)

    # -- connection ----------------------------------------------------
    def _on_connect(self, port: str, baud: int) -> None:
        if not port:
            QMessageBox.warning(self, "CNC Technolab", "Выберите COM-порт.")
            return
        self.cfg["port"] = port
        self.cfg["baud"] = baud
        self.connection.connect_to(port, baud)

    def _on_connected_changed(self, connected: bool) -> None:
        self.connect_panel.set_connected(connected)
        self.console_panel.set_enabled_for_mdi(connected and not self.job_sender.running)
        if not connected:
            self.state_panel.set_disconnected()

    def _on_state_changed(self, st) -> None:
        self.state_panel.update_state(st)
        wx, wy, wz = st.wpos
        self.visualizer.set_tool_position(wx, wy, wz)
        self._update_table_bounds(st.wco)
        self.spindle_panel.set_running(st.speed > 0)

    def _update_table_bounds(self, wco: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> None:
        wx, wy, wz = wco
        bounds = (
            self.cfg.get("table_x_min", -300.0) - wx, self.cfg.get("table_x_max", 0.0) - wx,
            self.cfg.get("table_y_min", -300.0) - wy, self.cfg.get("table_y_max", 0.0) - wy,
            self.cfg.get("table_z_min", -80.0) - wz, self.cfg.get("table_z_max", 0.0) - wz,
        )
        self.visualizer.set_table(bounds)

    def _on_mdi_command(self, text: str) -> None:
        if self.job_sender.running or self.prober.running:
            self.statusBar().showMessage("Нельзя отправлять команды вручную во время выполнения", 5000)
            return
        self.connection.send_line(text)

    # -- jog -------------------------------------------------------------
    def _z_blocked(self, dz: float) -> bool:
        if dz == 0 or not self.tool_state.z_locked():
            return False
        self.statusBar().showMessage(
            "Z заблокирован: выберите фрезу в библиотеке или отключите её использование", 6000)
        return True

    def _on_jog(self, dx: float, dy: float, dz: float, feed: float) -> None:
        if not self.connection.is_connected:
            self.statusBar().showMessage("Сначала подключитесь к контроллеру", 4000)
            return
        if self._z_blocked(dz):
            return
        self.connection.send_line(f"$J=G91 G21 X{dx:.3f} Y{dy:.3f} Z{dz:.3f} F{feed:.0f}")

    def _on_jog_continuous(self, sx: float, sy: float, sz: float, feed: float) -> None:
        if not self.connection.is_connected:
            self.statusBar().showMessage("Сначала подключитесь к контроллеру", 4000)
            return
        if self._z_blocked(sz):
            return
        far = 1000.0
        self.connection.send_line(f"$J=G91 G21 X{sx * far:.1f} Y{sy * far:.1f} Z{sz * far:.1f} F{feed:.0f}")

    def _on_tool_use_toggled(self, enabled: bool) -> None:
        self.tool_state.set_use_library(enabled)
        self._update_z_lock()

    def _on_tool_select_clicked(self) -> None:
        dlg = ToolLibraryDialog(self.tool_library, self)
        result = dlg.exec()
        if result == QDialog.DialogCode.Accepted:
            self.tool_state.set_selected(dlg.selected_tool)
        elif result == 2:  # explicit "clear selection" from the dialog
            self.tool_state.set_selected(None)
        self.tool_panel.set_tool(self.tool_state.selected)
        self._update_z_lock()

    def _update_z_lock(self) -> None:
        self.jog_panel.set_z_enabled(not self.tool_state.z_locked())

    def _on_zero(self, axis: str) -> None:
        if axis == "all":
            self.connection.send_line("G10 L20 P1 X0 Y0 Z0")
        else:
            self.connection.send_line(f"G10 L20 P1 {axis.upper()}0")

    # -- program placement (shift G54 X/Y) ------------------------------
    def _place_to(self, nx: float, ny: float) -> None:
        if not self.connection.is_connected:
            self.statusBar().showMessage("Сначала подключитесь к контроллеру", 5000)
            return
        if self.job_sender.running:
            self.statusBar().showMessage("Нельзя двигать программу во время выполнения", 5000)
            return
        if not self._loaded_gcode_lines:
            self.statusBar().showMessage("Сначала откройте файл программы", 5000)
            return
        state = str(getattr(self.connection.state, "state", "") or "")
        if not state.startswith("Idle"):
            msg = ("Станок в Alarm (error:9 = команды заблокированы): сначала нажмите Home ($H)"
                   if state.startswith("Alarm") else f"Станок сейчас «{state}»: дождитесь Idle")
            self.statusBar().showMessage(msg, 8000)
            self.place_panel.set_info(msg)
            return
        bx0, by0, bx1, by1 = self._toolpath_bounds
        tx0, tx1 = self.cfg.get("table_x_min", -300.0), self.cfg.get("table_x_max", 0.0)
        ty0, ty1 = self.cfg.get("table_y_min", -300.0), self.cfg.get("table_y_max", 0.0)
        if nx + bx0 < tx0 or nx + bx1 > tx1 or ny + by0 < ty0 or ny + by1 > ty1:
            msg = "Дальше нельзя: программа выйдет за стол"
            self.statusBar().showMessage(msg, 5000)
            self.place_panel.set_info(msg)
            return
        self.connection.send_line(f"G10 L2 P1 X{nx:.3f} Y{ny:.3f}")
        self._update_table_bounds((nx, ny, self.connection.state.wco[2]))
        info = (f"Программа: X {nx + bx0:.1f}…{nx + bx1:.1f}, Y {ny + by0:.1f}…{ny + by1:.1f} (станочные). "
                f"От левого края стола {nx + bx0 - tx0:.1f} мм, от ближнего {ny + by0 - ty0:.1f} мм")
        self.place_panel.set_info(info)
        self.statusBar().showMessage("Ноль X/Y сдвинут", 4000)

    def _on_place_move(self, dx: float, dy: float) -> None:
        wx, wy, _ = self.connection.state.wco
        self._place_to(wx + dx, wy + dy)

    def _on_place_center(self) -> None:
        bx0, by0, bx1, by1 = self._toolpath_bounds
        tx = (self.cfg.get("table_x_min", -300.0) + self.cfg.get("table_x_max", 0.0)) / 2
        ty = (self.cfg.get("table_y_min", -300.0) + self.cfg.get("table_y_max", 0.0)) / 2
        self._place_to(tx - (bx0 + bx1) / 2, ty - (by0 + by1) / 2)

    def _on_rotate(self, delta) -> None:
        if self.job_sender.running:
            self.statusBar().showMessage("Нельзя поворачивать во время выполнения", 5000)
            return
        if not self._original_gcode_lines:
            self.statusBar().showMessage("Сначала откройте файл программы", 5000)
            return
        new_rot = 0.0 if delta is None else (self._rotation + float(delta)) % 360.0
        bx0, by0, bx1, by1 = parse_toolpath(self._original_gcode_lines).bounds
        try:
            lines = rotate_gcode(self._original_gcode_lines, new_rot, (bx0 + bx1) / 2, (by0 + by1) / 2)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 8000)
            self.place_panel.set_info(str(exc))
            return
        self._rotation = new_rot
        self._loaded_gcode_lines = lines
        tp = parse_toolpath(lines)
        self._toolpath_bounds = tp.bounds
        self.visualizer.set_toolpath(tp)
        nx0, ny0, nx1, ny1 = tp.bounds
        wx, wy, _ = self.connection.state.wco
        tx0, tx1 = self.cfg.get("table_x_min", -300.0), self.cfg.get("table_x_max", 0.0)
        ty0, ty1 = self.cfg.get("table_y_min", -300.0), self.cfg.get("table_y_max", 0.0)
        info = f"Поворот {self._rotation:g}° (вокруг центра рисунка). Размер {nx1 - nx0:.1f} × {ny1 - ny0:.1f} мм."
        if self.connection.is_connected and (wx + nx0 < tx0 or wx + nx1 > tx1 or wy + ny0 < ty0 or wy + ny1 > ty1):
            info += " ⚠ Выходит за стол — сдвиньте стрелками или «По центру стола»!"
        self.place_panel.set_info(info)
        self.statusBar().showMessage(info, 6000)

    def _on_laser_lines(self, lines: list) -> None:
        if not self.connection.is_connected:
            self.statusBar().showMessage("Лазер: сначала подключитесь к контроллеру", 5000)
            return
        if self.job_sender.running and lines != ["M5"]:
            self.statusBar().showMessage("Лазер: нельзя во время выполнения программы", 5000)
            return
        for line in lines:
            self.connection.send_line(line)
        self.statusBar().showMessage("Лазер: " + "  ".join(lines), 6000)

    def _on_spindle_toggle(self, on: bool) -> None:
        self.connection.send_line("M3 S1000" if on else "M5")

    def _on_rapid_override(self, value: int) -> None:
        nearest = min(RAPID_LEVELS, key=lambda lvl: abs(lvl - value))
        self.connection.set_rapid_override(nearest)

    # -- file / job --------------------------------------------------------
    def _on_file_loaded(self, lines: list[str], path: str) -> None:
        self._loaded_gcode_lines = lines
        self._original_gcode_lines = list(lines)
        self._rotation = 0.0
        tp = parse_toolpath(lines)
        self._toolpath_bounds = tp.bounds
        self.visualizer.set_toolpath(tp)
        self.statusBar().showMessage(f"Загружено: {path} ({len(lines)} строк)", 5000)

    def _on_start_job(self) -> None:
        lines = self._loaded_gcode_lines
        if self._use_heightmap and self._current_heightmap is not None:
            lines = apply_heightmap_to_gcode(lines, self._current_heightmap)
            self.statusBar().showMessage("Применена компенсация по карте высот", 4000)
        self.job_sender.load_lines(lines)
        self.job_sender.start()

    def _on_job_finished(self, completed: bool) -> None:
        self.file_panel.set_running(False)
        self.console_panel.set_enabled_for_mdi(self.connection.is_connected)
        self.statusBar().showMessage("Программа выполнена" if completed else "Остановлено", 5000)

    def _on_job_progress(self, current: int, total: int) -> None:
        # Redraw at most 4 times a second: repainting the 3D view for every streamed line
        # starved the sender on long programs and made the machine stutter and lose steps.
        now = time.monotonic()
        if current < total and now - getattr(self, "_last_progress_ui", 0.0) < 0.25:
            return
        self._last_progress_ui = now
        self.file_panel.set_progress(current, total)
        self.visualizer.set_highlight(current)

    def _on_console_line_ui(self, text: str, is_outgoing: bool) -> None:
        # While a job runs, do not log every streamed line and every 'ok' (thousands of
        # HTML appends block the GUI thread that also feeds GRBL). Errors/alarms still show.
        if self.job_sender.running and (is_outgoing or text == "ok"):
            return
        self.console_panel.append(text, is_outgoing)

    # -- heightmap -----------------------------------------------------
    def _on_heightmap_create(self, hmap) -> None:
        if not self.connection.is_connected:
            QMessageBox.warning(self, "CNC Technolab", "Сначала подключитесь к контроллеру.")
            self.heightmap_panel.set_probing(False)
            return
        z_top, z_bottom, feed = self.heightmap_panel.probe_params()
        self.heightmap_panel.set_probing(True)
        self.console_panel.set_enabled_for_mdi(False)
        self.prober.start(hmap, z_top, z_bottom, feed)

    def _on_heightmap_use_toggled(self, enabled: bool) -> None:
        self._use_heightmap = enabled

    def _on_heightmap_changed(self, hmap) -> None:
        self._current_heightmap = hmap

    def _on_heightmap_auto_border(self) -> None:
        xmin, ymin, xmax, ymax = self._toolpath_bounds
        self.heightmap_panel.set_border_from_bounds(xmin, ymin, xmax, ymax)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.cfg, self.connection, self)
        dlg.exec()
        config.save(self.cfg)
        self._update_table_bounds(self.connection.state.wco)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        config.save(self.cfg)
        self.api_server.stop()
        self.connection.close_connection()
        super().closeEvent(event)
