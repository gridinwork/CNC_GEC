"""Settings: axis direction inversion ($3), the full GRBL $$ table, and the local AI API."""
from __future__ import annotations

import secrets

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..grbl.protocol import AXIS_INVERT_SETTING, axes_to_invert_mask, invert_mask_to_axes

SETTING_HINTS = {
    0: "шаг импульса, мкс", 1: "задержка отключения шага, мс", 2: "инверсия шаговых импульсов",
    3: "инверсия направления (X/Y/Z бит.маска)", 4: "инверсия Enable", 5: "инверсия концевиков",
    10: "маска отчёта статуса", 11: "junction deviation", 12: "допуск дуги", 13: "дюймы в отчётах",
    20: "мягкие упоры", 21: "жёсткие упоры", 22: "включить homing", 23: "инверсия направления homing",
    24: "подача homing (locate)", 25: "скорость homing (seek)", 26: "дребезг концевиков, мс",
    27: "отход после homing, мм", 30: "макс. обороты шпинделя", 31: "мин. обороты шпинделя",
    32: "режим лазера",
    100: "шагов/мм X", 101: "шагов/мм Y", 102: "шагов/мм Z",
    110: "макс. скорость X", 111: "макс. скорость Y", 112: "макс. скорость Z",
    120: "ускорение X", 121: "ускорение Y", 122: "ускорение Z",
    130: "макс. ход X, мм", 131: "макс. ход Y, мм", 132: "макс. ход Z, мм",
}


class SettingsDialog(QDialog):
    def __init__(self, cfg: dict, connection, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Настройки CNC Technolab")
        self.resize(560, 480)
        self.cfg = cfg
        self.conn = connection
        self._settings_cache: dict[int, str] = {}

        tabs = QTabWidget()
        tabs.addTab(self._build_table_tab(), "Стол")
        tabs.addTab(self._build_axes_tab(), "Оси")
        tabs.addTab(self._build_jog_tab(), "Jog по умолчанию")
        tabs.addTab(self._build_grbl_tab(), "Параметры GRBL ($$)")
        tabs.addTab(self._build_api_tab(), "API для ИИ")

        close_btn = QPushButton("Закрыть")
        close_btn.setObjectName("primary")
        close_btn.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)

        outer = QVBoxLayout()
        outer.addWidget(tabs)
        outer.addLayout(btn_row)
        self.setLayout(outer)

        self.conn.settings_received.connect(self._on_settings_received)
        if self.conn.is_connected:
            self.conn.request_settings()

    # -- table -------------------------------------------------------------
    def _build_table_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.addWidget(QLabel(
            "Реальные размеры стола (в станочных координатах Machine). Проще всего:\n"
            "подключитесь, подвиньте фрезу к одному краю стола по X, нажмите «Текущая X→мин»,\n"
            "подвиньте к другому краю — «Текущая X→макс», так же для Y. Потом «Сохранить»."
        ))

        self.table_x_min = QDoubleSpinBox(); self.table_x_min.setRange(-100000, 100000); self.table_x_min.setSuffix(" мм")
        self.table_x_max = QDoubleSpinBox(); self.table_x_max.setRange(-100000, 100000); self.table_x_max.setSuffix(" мм")
        self.table_y_min = QDoubleSpinBox(); self.table_y_min.setRange(-100000, 100000); self.table_y_min.setSuffix(" мм")
        self.table_y_max = QDoubleSpinBox(); self.table_y_max.setRange(-100000, 100000); self.table_y_max.setSuffix(" мм")
        self.table_z_min = QDoubleSpinBox(); self.table_z_min.setRange(-100000, 100000); self.table_z_min.setSuffix(" мм")
        self.table_z_max = QDoubleSpinBox(); self.table_z_max.setRange(-100000, 100000); self.table_z_max.setSuffix(" мм")
        for box, key in ((self.table_x_min, "table_x_min"), (self.table_x_max, "table_x_max"),
                          (self.table_y_min, "table_y_min"), (self.table_y_max, "table_y_max"),
                          (self.table_z_min, "table_z_min"), (self.table_z_max, "table_z_max")):
            box.setValue(float(self.cfg.get(key, 0.0)))

        grid = QGridLayout()
        self._add_axis_row(grid, 0, "X:", self.table_x_min, self.table_x_max)
        self._add_axis_row(grid, 1, "Y:", self.table_y_min, self.table_y_max)
        self._add_axis_row(grid, 2, "Z:", self.table_z_min, self.table_z_max)
        layout.addLayout(grid)

        save_btn = QPushButton("Сохранить")
        save_btn.setObjectName("primary")
        save_btn.clicked.connect(self._save_table)
        layout.addWidget(save_btn)
        layout.addStretch(1)
        return w

    def _add_axis_row(self, grid: "QGridLayout", row: int, label: str,
                       min_box: QDoubleSpinBox, max_box: QDoubleSpinBox) -> None:
        axis = label.rstrip(":")
        grab_min = QPushButton("Текущая →мин")
        grab_min.clicked.connect(lambda: self._grab_current(axis, min_box))
        grab_max = QPushButton("Текущая →макс")
        grab_max.clicked.connect(lambda: self._grab_current(axis, max_box))
        grid.addWidget(QLabel(label), row, 0)
        grid.addWidget(QLabel("мин:"), row, 1)
        grid.addWidget(min_box, row, 2)
        grid.addWidget(grab_min, row, 3)
        grid.addWidget(QLabel("макс:"), row, 4)
        grid.addWidget(max_box, row, 5)
        grid.addWidget(grab_max, row, 6)

    def _grab_current(self, axis: str, box: QDoubleSpinBox) -> None:
        if not self.conn.is_connected:
            return
        mpos = self.conn.state.mpos
        value = {"X": mpos[0], "Y": mpos[1], "Z": mpos[2]}.get(axis, 0.0)
        box.setValue(value)

    def _save_table(self) -> None:
        self.cfg["table_x_min"] = self.table_x_min.value()
        self.cfg["table_x_max"] = self.table_x_max.value()
        self.cfg["table_y_min"] = self.table_y_min.value()
        self.cfg["table_y_max"] = self.table_y_max.value()
        self.cfg["table_z_min"] = self.table_z_min.value()
        self.cfg["table_z_max"] = self.table_z_max.value()

    # -- axes --------------------------------------------------------------
    def _build_axes_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.addWidget(QLabel(
            "Если при нажатии X+/Y+/Z+ ось едет в обратную сторону — отметьте её здесь.\n"
            "Это меняет настройку GRBL $3 (инверсия направления) на самом контроллере."
        ))
        self.chk_x = QCheckBox("Инвертировать X")
        self.chk_y = QCheckBox("Инвертировать Y")
        self.chk_z = QCheckBox("Инвертировать Z")
        self.chk_x.setChecked(bool(self.cfg.get("invert_x")))
        self.chk_y.setChecked(bool(self.cfg.get("invert_y")))
        self.chk_z.setChecked(bool(self.cfg.get("invert_z")))
        for c in (self.chk_x, self.chk_y, self.chk_z):
            layout.addWidget(c)
        apply_btn = QPushButton("Применить к контроллеру")
        apply_btn.setObjectName("primary")
        apply_btn.clicked.connect(self._apply_axis_invert)
        self.axis_status = QLabel("")
        layout.addWidget(apply_btn)
        layout.addWidget(self.axis_status)
        layout.addStretch(1)
        return w

    def _apply_axis_invert(self) -> None:
        self.cfg["invert_x"] = self.chk_x.isChecked()
        self.cfg["invert_y"] = self.chk_y.isChecked()
        self.cfg["invert_z"] = self.chk_z.isChecked()
        mask = axes_to_invert_mask(self.cfg["invert_x"], self.cfg["invert_y"], self.cfg["invert_z"])
        if self.conn.is_connected:
            self.conn.write_setting(AXIS_INVERT_SETTING, str(mask))
            self.axis_status.setText(f"Отправлено на контроллер: $3={mask}")
        else:
            self.axis_status.setText("Контроллер не подключён — сохранено только локально, будет отправлено при подключении.")

    # -- jog defaults --------------------------------------------------------
    def _build_jog_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.jog_step = QDoubleSpinBox()
        self.jog_step.setRange(0.01, 500)
        self.jog_step.setValue(self.cfg.get("jog_step", 1.0))
        self.jog_feed = QDoubleSpinBox()
        self.jog_feed.setRange(1, 20000)
        self.jog_feed.setValue(self.cfg.get("jog_feed", 800))
        form.addRow("Шаг по умолчанию, мм:", self.jog_step)
        form.addRow("Подача по умолчанию, мм/мин:", self.jog_feed)
        save_btn = QPushButton("Сохранить")
        save_btn.clicked.connect(self._save_jog)
        form.addRow(save_btn)
        return w

    def _save_jog(self) -> None:
        self.cfg["jog_step"] = self.jog_step.value()
        self.cfg["jog_feed"] = self.jog_feed.value()

    # -- GRBL $$ table --------------------------------------------------------
    def _build_grbl_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        refresh_btn = QPushButton("Запросить $$ с контроллера")
        refresh_btn.clicked.connect(self._refresh_grbl_settings)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["$", "Значение", "Описание"])
        self.table.itemChanged.connect(self._on_table_item_changed)
        layout.addWidget(refresh_btn)
        layout.addWidget(self.table, 1)
        return w

    def _refresh_grbl_settings(self) -> None:
        if self.conn.is_connected:
            self.conn.request_settings()

    def _on_settings_received(self, settings: dict) -> None:
        self._settings_cache = settings
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for number in sorted(settings):
            row = self.table.rowCount()
            self.table.insertRow(row)
            num_item = QTableWidgetItem(f"${number}")
            num_item.setFlags(num_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, num_item)
            self.table.setItem(row, 1, QTableWidgetItem(settings[number]))
            hint_item = QTableWidgetItem(SETTING_HINTS.get(number, ""))
            hint_item.setFlags(hint_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 2, hint_item)
        self.table.blockSignals(False)
        if AXIS_INVERT_SETTING in settings:
            x, y, z = invert_mask_to_axes(settings[AXIS_INVERT_SETTING])
            self.chk_x.setChecked(x)
            self.chk_y.setChecked(y)
            self.chk_z.setChecked(z)

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 1:
            return
        number_text = self.table.item(item.row(), 0).text().lstrip("$")
        try:
            number = int(number_text)
        except ValueError:
            return
        if self.conn.is_connected:
            self.conn.write_setting(number, item.text().strip())

    # -- API -------------------------------------------------------------------
    def _build_api_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.api_enabled = QCheckBox("Включить локальный HTTP API")
        self.api_enabled.setChecked(bool(self.cfg.get("api_enabled", True)))
        self.api_port = QSpinBox()
        self.api_port.setRange(1024, 65535)
        self.api_port.setValue(int(self.cfg.get("api_port", 8787)))
        self.api_token = QLineEdit(self.cfg.get("api_token", ""))
        self.api_token.setReadOnly(True)
        gen_btn = QPushButton("Сгенерировать новый токен")
        gen_btn.clicked.connect(self._gen_token)
        form.addRow(self.api_enabled)
        form.addRow("Порт:", self.api_port)
        form.addRow("Токен (заголовок X-Api-Token):", self.api_token)
        form.addRow(gen_btn)
        form.addRow(QLabel(
            "Изменения API применяются после перезапуска программы.\n"
            "Эндпойнты: GET /status, GET /settings, POST /command, POST /jog, POST /job/start|pause|resume|stop."
        ))
        save_btn = QPushButton("Сохранить")
        save_btn.clicked.connect(self._save_api)
        form.addRow(save_btn)
        return w

    def _gen_token(self) -> None:
        self.api_token.setText(secrets.token_hex(16))

    def _save_api(self) -> None:
        self.cfg["api_enabled"] = self.api_enabled.isChecked()
        self.cfg["api_port"] = self.api_port.value()
        self.cfg["api_token"] = self.api_token.text().strip()
