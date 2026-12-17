"""Checkbox + tool indicator: gates manual Z jog until a tool is picked from the library."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..grbl.tool_library import Tool
from .tool_icon import ToolIconWidget


class ToolPanel(QGroupBox):
    use_library_toggled = Signal(bool)
    select_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__("Фреза", parent)
        self.use_chk = QCheckBox("Библиотека фрез (защита Z)")
        self.use_chk.setToolTip("Использовать библиотеку фрез: Z заблокирован, пока фреза не выбрана")
        self.use_chk.setChecked(True)
        self.use_chk.toggled.connect(self.use_library_toggled.emit)

        self.icon = ToolIconWidget()
        self.label = QLabel("Фреза не выбрана")
        self.select_btn = QPushButton("Выбрать фрезу…")
        self.select_btn.clicked.connect(self.select_clicked.emit)

        self.label.setWordWrap(True)

        row = QHBoxLayout()
        row.addWidget(self.icon)
        row.addWidget(self.label, 1)
        row.addWidget(self.select_btn)

        outer = QVBoxLayout()
        outer.addWidget(self.use_chk)
        outer.addLayout(row)
        self.setLayout(outer)

    def set_tool(self, tool: Tool | None) -> None:
        if tool is None:
            self.icon.set_crossed(True)
            self.label.setText("Фреза не выбрана — Z заблокирован")
        else:
            self.icon.set_crossed(False)
            self.label.setText(tool.label())
