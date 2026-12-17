"""Laser controls: laser mode ($32), power, test pulse, laser off."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox,
                               QVBoxLayout)


class LaserPanel(QGroupBox):
    send_lines = Signal(list)  # G-code / $ lines to send in order

    def __init__(self, cfg: dict, parent=None) -> None:
        super().__init__("Лазер", parent)
        self.cfg = cfg
        self.mode_chk = QCheckBox("Режим лазера ($32=1)")
        self.mode_chk.setToolTip("Включено: лазер горит только во время рабочих перемещений G1/G2/G3.\n"
                                 "Для фрезера выключите (шпиндель должен крутиться стоя).")
        self.mode_chk.setChecked(bool(cfg.get("laser_mode", False)))
        self.mode_chk.toggled.connect(self._on_mode)

        self.power = QSlider(Qt.Orientation.Horizontal)
        self.power.setRange(0, 100)
        self.power_spin = QSpinBox()
        self.power_spin.setRange(0, 100)
        self.power_spin.setSuffix(" %")
        self.power.valueChanged.connect(self.power_spin.setValue)
        self.power_spin.valueChanged.connect(self.power.setValue)
        self.power_spin.setValue(int(cfg.get("laser_test_power", 2)))
        self.power_spin.valueChanged.connect(lambda v: self.cfg.__setitem__("laser_test_power", v))

        self.dur = QSpinBox()
        self.dur.setRange(1, 5)
        self.dur.setSuffix(" с")
        self.dur.setValue(1)

        self.test_btn = QPushButton("Тест-импульс")
        self.test_btn.setToolTip("Короткий импульс на месте, чтобы увидеть точку и навести фокус.\n"
                                 "Ставьте 1–3 % мощности и смотрите только в защитных очках.")
        self.test_btn.clicked.connect(self._on_test)
        self.off_btn = QPushButton("ЛАЗЕР ВЫКЛ (M5)")
        self.off_btn.setObjectName("danger")
        self.off_btn.clicked.connect(lambda: self.send_lines.emit(["M5"]))

        warn = QLabel("⚠ Защитные очки под длину волны лазера! Не оставляйте лазер без присмотра.")
        warn.setWordWrap(True)
        warn.setStyleSheet("color:#ff6b6b;font-weight:bold")

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Мощность теста:"))
        row1.addWidget(self.power, 1)
        row1.addWidget(self.power_spin)
        row2 = QHBoxLayout()
        row2.addWidget(self.test_btn)
        row2.addWidget(self.dur)
        row2.addWidget(self.off_btn)
        lay = QVBoxLayout()
        lay.addWidget(self.mode_chk)
        lay.addLayout(row1)
        lay.addLayout(row2)
        lay.addWidget(warn)
        self.setLayout(lay)

    def _s_max(self) -> float:
        return float(self.cfg.get("laser_s_max", 12000))

    def _on_mode(self, on: bool) -> None:
        self.cfg["laser_mode"] = on
        # laser: motors released 250 ms after motion stops (they stay cool);
        # milling: motors always held ($1=255) so Z cannot sag under the spindle.
        self.send_lines.emit(["M5", "$32=1" if on else "$32=0", "$1=250" if on else "$1=255"])

    def _on_test(self) -> None:
        s = round(self._s_max() * self.power_spin.value() / 100)
        # In laser mode GRBL keeps the beam off while standing still, so switch it off for the pulse.
        lines = ["$32=0", f"M3 S{s}", f"G4 P{self.dur.value()}", "M5"]
        if self.mode_chk.isChecked():
            lines.append("$32=1")
        self.send_lines.emit(lines)
