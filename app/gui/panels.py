"""Connection bar, machine state, control/spindle/jog pads and console - Candle-style layout."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..grbl.connection import available_ports
from ..grbl.protocol import MachineState
from .. import theme

STATE_COLORS = {
    "Idle": theme.GOOD,
    "Run": theme.ACCENT,
    "Hold": theme.WARN,
    "Jog": theme.ACCENT,
    "Alarm": theme.BAD,
    "Door": theme.WARN,
    "Check": theme.FG_DIM,
    "Home": theme.ACCENT,
    "Sleep": theme.FG_DIM,
    "Disconnected": theme.FG_DIM,
}

JOG_STEPS = ["Непрерывно", "0.01", "0.1", "1", "5", "10", "50"]
JOG_FEEDS = ["10", "50", "100", "500", "800", "1500", "3000"]


class ConnectPanel(QGroupBox):
    connect_clicked = Signal(str, int)
    disconnect_clicked = Signal()

    def __init__(self, cfg: dict, parent=None) -> None:
        super().__init__("Подключение", parent)
        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)
        self.refresh_ports()
        if cfg.get("port"):
            self.port_combo.setCurrentText(cfg["port"])
        self.baud_combo = QComboBox()
        self.baud_combo.addItems(["115200", "250000", "9600", "57600"])
        self.baud_combo.setCurrentText(str(cfg.get("baud", 115200)))
        self.refresh_btn = QToolButton()
        self.refresh_btn.setText("⟳")
        self.refresh_btn.clicked.connect(self.refresh_ports)
        self.connect_btn = QPushButton("Подключить")
        self.connect_btn.setObjectName("primary")
        self.connect_btn.clicked.connect(self._on_connect)

        row = QHBoxLayout()
        row.addWidget(QLabel("Порт:"))
        row.addWidget(self.port_combo, 1)
        row.addWidget(self.refresh_btn)
        row.addWidget(QLabel("Скорость:"))
        row.addWidget(self.baud_combo)
        row.addWidget(self.connect_btn)
        self.setLayout(row)

    def refresh_ports(self) -> None:
        current = self.port_combo.currentText()
        self.port_combo.clear()
        self.port_combo.addItems(available_ports())
        if current:
            self.port_combo.setCurrentText(current)

    def _on_connect(self) -> None:
        if self.connect_btn.text() == "Подключить":
            self.connect_clicked.emit(self.port_combo.currentText().strip(), int(self.baud_combo.currentText()))
        else:
            self.disconnect_clicked.emit()

    def set_connected(self, connected: bool) -> None:
        self.connect_btn.setText("Отключить" if connected else "Подключить")
        self.connect_btn.setObjectName("danger" if connected else "primary")
        self.connect_btn.setStyle(self.connect_btn.style())
        self.port_combo.setEnabled(not connected)
        self.baud_combo.setEnabled(not connected)


class StatePanel(QGroupBox):
    """Machine + work coordinates side by side, plus the status text - like Candle's "State" box."""

    zero_clicked = Signal(str)  # "x" | "y" | "z" | "all"
    goto_zero_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__("Состояние", parent)
        self.state_badge = QLabel("Отключено")
        self.state_badge.setObjectName("stateBadge")
        self.status_line = QLineEdit()
        self.status_line.setReadOnly(True)
        self.status_line.setPlaceholderText("Статус GRBL")

        grid = QGridLayout()
        grid.addWidget(self.state_badge, 0, 0, 1, 2)
        grid.addWidget(QLabel("Статус:"), 0, 2)
        grid.addWidget(self.status_line, 0, 3)

        work_hdr = QLabel("Рабочие (Work)")
        work_hdr.setObjectName("sectionLabel")
        mach_hdr = QLabel("Станочные (Machine)")
        mach_hdr.setObjectName("sectionLabel")
        grid.addWidget(work_hdr, 1, 0, 1, 2)
        grid.addWidget(mach_hdr, 1, 2, 1, 2)

        self.work_labels: dict[str, QLabel] = {}
        self.mach_labels: dict[str, QLabel] = {}
        for i, axis in enumerate(("X", "Y", "Z")):
            row = i + 2
            name = QLabel(axis)
            name.setObjectName("sectionLabel")
            wval = QLabel("0.000")
            wval.setObjectName("dro")
            self.work_labels[axis] = wval
            zero_btn = QToolButton()
            zero_btn.setText(f"{axis}0")
            zero_btn.setToolTip(f"Обнулить рабочую координату {axis}")
            zero_btn.clicked.connect(lambda _=False, a=axis: self.zero_clicked.emit(a.lower()))
            mval = QLabel("0.000")
            mval.setObjectName("droSmall")
            self.mach_labels[axis] = mval

            grid.addWidget(name, row, 0)
            grid.addWidget(wval, row, 1)
            grid.addWidget(zero_btn, row, 2)
            grid.addWidget(mval, row, 3)

        btn_row = QHBoxLayout()
        zero_all = QPushButton("Обнулить всё")
        zero_all.clicked.connect(lambda: self.zero_clicked.emit("all"))
        goto = QPushButton("В ноль XY (G0)")
        goto.clicked.connect(self.goto_zero_clicked.emit)
        btn_row.addWidget(zero_all)
        btn_row.addWidget(goto)

        outer = QVBoxLayout()
        outer.addLayout(grid)
        outer.addLayout(btn_row)
        self.setLayout(outer)

    def update_state(self, st: MachineState) -> None:
        self.state_badge.setText(st.state or "—")
        color = STATE_COLORS.get(st.state, theme.FG_DIM)
        self.state_badge.setStyleSheet(f"background-color:{color}; color:#0b1320;")
        self.status_line.setText(st.state or "")
        wx, wy, wz = st.wpos
        mx, my, mz = st.mpos
        self.work_labels["X"].setText(f"{wx:.3f}")
        self.work_labels["Y"].setText(f"{wy:.3f}")
        self.work_labels["Z"].setText(f"{wz:.3f}")
        self.mach_labels["X"].setText(f"{mx:.3f}")
        self.mach_labels["Y"].setText(f"{my:.3f}")
        self.mach_labels["Z"].setText(f"{mz:.3f}")

    def set_disconnected(self) -> None:
        self.state_badge.setText("Отключено")
        self.state_badge.setStyleSheet(f"background-color:{theme.FG_DIM}; color:#0b1320;")
        self.status_line.clear()


class ControlPanel(QGroupBox):
    """Unlock / Reset / Home / Hold / Resume / Check / Sleep - like Candle's "Control" box."""

    unlock_clicked = Signal()
    reset_clicked = Signal()
    home_clicked = Signal()
    hold_clicked = Signal()
    resume_clicked = Signal()
    check_clicked = Signal()
    sleep_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__("Управление", parent)
        grid = QGridLayout()

        def make(text, tip, signal, danger=False):
            b = QPushButton(text)
            b.setToolTip(tip)
            if danger:
                b.setObjectName("danger")
            b.clicked.connect(signal.emit)
            return b

        buttons = [
            make("Разблок. ($X)", "Снять блокировку ALARM", self.unlock_clicked),
            make("Сброс (Ctrl-X)", "Программный сброс контроллера", self.reset_clicked, danger=True),
            make("Home ($H)", "Поиск нуля станка", self.home_clicked),
            make("Пауза (!)", "Feed hold", self.hold_clicked),
            make("Продолжить (~)", "Cycle start / resume", self.resume_clicked),
            make("Check ($C)", "Режим проверки G-кода без движения", self.check_clicked),
            make("Sleep ($SLP)", "Усыпить контроллер", self.sleep_clicked),
        ]
        for i, b in enumerate(buttons):
            grid.addWidget(b, i // 2, i % 2)
        self.setLayout(grid)


class SpindlePanel(QGroupBox):
    toggle_clicked = Signal(bool)
    override_changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__("Шпиндель", parent)
        self.toggle_btn = QToolButton()
        self.toggle_btn.setText("⏻ Вкл/Выкл")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.toggled.connect(self.toggle_clicked.emit)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(10, 200)
        self.slider.setValue(100)
        self.pct_label = QLabel("100%")
        self.pct_label.setFixedWidth(40)
        self.slider.valueChanged.connect(self._on_slider)

        row = QHBoxLayout()
        row.addWidget(self.toggle_btn)
        row.addWidget(QLabel("Override:"))
        row.addWidget(self.slider, 1)
        row.addWidget(self.pct_label)
        self.setLayout(row)

    def _on_slider(self, value: int) -> None:
        self.pct_label.setText(f"{value}%")
        self.override_changed.emit(value)

    def set_running(self, running: bool) -> None:
        self.toggle_btn.blockSignals(True)
        self.toggle_btn.setChecked(running)
        self.toggle_btn.blockSignals(False)


class OverridePanel(QGroupBox):
    """Live feed/rapid/spindle override sliders used while a job is running."""

    feed_changed = Signal(int)
    rapid_changed = Signal(int)
    spindle_changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__("Коррекция во время выполнения", parent)
        grid = QGridLayout()
        self.sliders: dict[str, QSlider] = {}
        self.labels: dict[str, QLabel] = {}
        specs = [("feed", "Подача", self.feed_changed), ("rapid", "Ускоренный ход", self.rapid_changed),
                 ("spindle", "Шпиндель", self.spindle_changed)]
        for row, (key, title, signal) in enumerate(specs):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(10, 200)
            slider.setValue(100)
            label = QLabel("100%")
            label.setFixedWidth(40)
            slider.valueChanged.connect(lambda v, lbl=label: lbl.setText(f"{v}%"))
            slider.sliderReleased.connect(lambda s=slider, sig=signal: sig.emit(s.value()))
            self.sliders[key] = slider
            self.labels[key] = label
            grid.addWidget(QLabel(title + ":"), row, 0)
            grid.addWidget(slider, row, 1)
            grid.addWidget(label, row, 2)
        self.setLayout(grid)

    def set_values(self, feed: int, rapid: int, spindle: int) -> None:
        for key, value in (("feed", feed), ("rapid", rapid), ("spindle", spindle)):
            self.sliders[key].blockSignals(True)
            self.sliders[key].setValue(value)
            self.sliders[key].blockSignals(False)
            self.labels[key].setText(f"{value}%")


class JogPanel(QGroupBox):
    jog_requested = Signal(float, float, float, float)  # dx, dy, dz, feed
    jog_start_continuous = Signal(float, float, float, float)
    jog_stop = Signal()

    def __init__(self, cfg: dict, parent=None) -> None:
        super().__init__("Ручное перемещение (Jog)", parent)

        grid = QGridLayout()
        self.btn_y_plus = QPushButton("Y+")
        self.btn_y_minus = QPushButton("Y-")
        self.btn_x_plus = QPushButton("X+")
        self.btn_x_minus = QPushButton("X-")
        self.btn_z_plus = QPushButton("Z+")
        self.btn_z_minus = QPushButton("Z-")
        self.btn_stop = QPushButton("■")
        self.btn_stop.setObjectName("danger")
        self.btn_stop.setToolTip("Остановить джог")
        for b in (self.btn_x_plus, self.btn_x_minus, self.btn_y_plus, self.btn_y_minus,
                  self.btn_z_plus, self.btn_z_minus, self.btn_stop):
            b.setFixedSize(46, 38)

        grid.addWidget(self.btn_y_plus, 0, 1)
        grid.addWidget(self.btn_x_minus, 1, 0)
        grid.addWidget(self.btn_stop, 1, 1)
        grid.addWidget(self.btn_x_plus, 1, 2)
        grid.addWidget(self.btn_y_minus, 2, 1)
        grid.addWidget(self.btn_z_plus, 0, 3)
        grid.addWidget(self.btn_z_minus, 2, 3)

        self._bind_jog(self.btn_x_plus, 1, 0, 0)
        self._bind_jog(self.btn_x_minus, -1, 0, 0)
        self._bind_jog(self.btn_y_plus, 0, 1, 0)
        self._bind_jog(self.btn_y_minus, 0, -1, 0)
        self._bind_jog(self.btn_z_plus, 0, 0, 1)
        self._bind_jog(self.btn_z_minus, 0, 0, -1)
        self.btn_stop.clicked.connect(self.jog_stop.emit)

        self.step_combo = QComboBox()
        self.step_combo.addItems(JOG_STEPS)
        default_step = str(cfg.get("jog_step", 1.0)).rstrip("0").rstrip(".") or "1"
        if default_step in JOG_STEPS:
            self.step_combo.setCurrentText(default_step)
        self.feed_combo = QComboBox()
        self.feed_combo.setEditable(True)
        self.feed_combo.addItems(JOG_FEEDS)
        self.feed_combo.setCurrentText(str(int(cfg.get("jog_feed", 800))))
        self.keyboard_chk = QCheckBox("Клавиатурное управление")

        opts = QHBoxLayout()
        opts.addWidget(QLabel("Шаг:"))
        opts.addWidget(self.step_combo)
        opts.addWidget(QLabel("Подача:"))
        opts.addWidget(self.feed_combo)

        outer = QVBoxLayout()
        outer.addLayout(grid)
        outer.addLayout(opts)
        outer.addWidget(self.keyboard_chk)
        self.setLayout(outer)

    def _bind_jog(self, button: QPushButton, sx: float, sy: float, sz: float) -> None:
        button.pressed.connect(lambda: self._on_press(sx, sy, sz))
        button.released.connect(self._on_release)

    def _is_continuous(self) -> bool:
        return self.step_combo.currentText() == "Непрерывно"

    def _feed(self) -> float:
        try:
            return float(self.feed_combo.currentText())
        except ValueError:
            return 800.0

    def _on_press(self, sx: float, sy: float, sz: float) -> None:
        feed = self._feed()
        if self._is_continuous():
            self.jog_start_continuous.emit(sx, sy, sz, feed)
        else:
            try:
                step = float(self.step_combo.currentText())
            except ValueError:
                step = 1.0
            self.jog_requested.emit(sx * step, sy * step, sz * step, feed)

    def _on_release(self) -> None:
        if self._is_continuous():
            self.jog_stop.emit()

    def current_step_feed(self) -> tuple[float, float]:
        try:
            step = float(self.step_combo.currentText())
        except ValueError:
            step = 1.0
        return step, self._feed()

    def set_z_enabled(self, enabled: bool) -> None:
        self.btn_z_plus.setEnabled(enabled)
        self.btn_z_minus.setEnabled(enabled)
        tip = "" if enabled else "Сначала выберите фрезу в библиотеке (или отключите её использование)"
        self.btn_z_plus.setToolTip(tip)
        self.btn_z_minus.setToolTip(tip)


class ConsolePanel(QGroupBox):
    command_entered = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__("Консоль", parent)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Команда GRBL / G-код (Enter)")
        self.input.returnPressed.connect(self._on_enter)
        send_btn = QPushButton("Отправить")
        send_btn.clicked.connect(self._on_enter)

        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        row.addWidget(send_btn)

        outer = QVBoxLayout()
        outer.addWidget(self.log, 1)
        outer.addLayout(row)
        self.setLayout(outer)

    def _on_enter(self) -> None:
        text = self.input.text().strip()
        if text:
            self.command_entered.emit(text)
            self.input.clear()

    def append(self, text: str, is_outgoing: bool) -> None:
        color = theme.ACCENT if is_outgoing else theme.FG
        prefix = "» " if is_outgoing else "  "
        if self.log.maximumBlockCount() != 500:
            self.log.setMaximumBlockCount(500)  # keep the console light
        self.log.appendHtml(f'<span style="color:{color}">{prefix}{_escape(text)}</span>')

    def set_enabled_for_mdi(self, enabled: bool) -> None:
        self.input.setEnabled(enabled)


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
