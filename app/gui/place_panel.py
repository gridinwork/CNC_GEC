"""Move / rotate the loaded program on the table: arrows shift the work zero (G54), rotation
transforms the program itself about its own centre."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout)


class PlacePanel(QGroupBox):
    move_requested = Signal(float, float)  # dx, dy in mm (+X right, +Y away from you)
    center_requested = Signal()
    rotate_requested = Signal(float)       # degrees, + = counter-clockwise
    rotate_reset = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__("Положение программы на столе", parent)
        self.step = QComboBox()
        self.step.addItems(["0.5", "1", "5", "10", "20", "50"])
        self.step.setCurrentText("5")
        grid = QGridLayout()
        for text, dx, dy, r, c in (("▲", 0, 1, 0, 1), ("◀", -1, 0, 1, 0), ("▶", 1, 0, 1, 2), ("▼", 0, -1, 2, 1)):
            b = QPushButton(text)
            b.setMinimumWidth(44)
            b.clicked.connect(lambda _=False, dx=dx, dy=dy: self._move(dx, dy))
            grid.addWidget(b, r, c)
        center = QPushButton("По центру стола")
        center.clicked.connect(self.center_requested.emit)
        grid.addWidget(center, 1, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("Шаг, мм:"))
        row.addWidget(self.step)
        row.addStretch(1)

        rot1 = QHBoxLayout()
        ccw = QPushButton("⟲ 90°")
        ccw.setToolTip("Повернуть на 90° против часовой стрелки")
        ccw.clicked.connect(lambda: self.rotate_requested.emit(90.0))
        cw = QPushButton("⟳ 90°")
        cw.setToolTip("Повернуть на 90° по часовой стрелке")
        cw.clicked.connect(lambda: self.rotate_requested.emit(-90.0))
        reset = QPushButton("Исходный")
        reset.setToolTip("Вернуть программу без поворота")
        reset.clicked.connect(self.rotate_reset.emit)
        rot1.addWidget(QLabel("Поворот:"))
        rot1.addWidget(ccw)
        rot1.addWidget(cw)
        rot1.addWidget(reset)
        rot2 = QHBoxLayout()
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-360, 360)
        self.angle.setDecimals(1)
        self.angle.setValue(15)
        self.angle.setSuffix("°")
        go = QPushButton("Повернуть на угол")
        go.setToolTip("+ против часовой, − по часовой стрелке")
        go.clicked.connect(lambda: self.rotate_requested.emit(self.angle.value()))
        rot2.addWidget(self.angle)
        rot2.addWidget(go, 1)

        self.info = QLabel("Стрелки двигают программу по столу (ноль X/Y), поворот крутит её вокруг своего центра.")
        self.info.setWordWrap(True)
        lay = QVBoxLayout()
        lay.addLayout(row)
        lay.addLayout(grid)
        lay.addLayout(rot1)
        lay.addLayout(rot2)
        lay.addWidget(self.info)
        self.setLayout(lay)

    def _move(self, sx: int, sy: int) -> None:
        s = float(self.step.currentText())
        self.move_requested.emit(sx * s, sy * s)

    def set_info(self, text: str) -> None:
        self.info.setText(text)
