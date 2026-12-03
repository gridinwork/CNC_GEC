"""Browse, edit and pick a tool from the library."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..grbl.tool_library import Tool, ToolLibrary

KIND_LABELS = {"end_mill": "Концевая", "ball_mill": "Сферическая", "v_bit": "V-bit (гравер)", "drill": "Сверло"}


class ToolLibraryDialog(QDialog):
    def __init__(self, library: ToolLibrary, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Библиотека фрез")
        self.resize(480, 420)
        self.library = library
        self.selected_tool: Tool | None = None

        self.list_widget = QListWidget()
        self._refresh_list()
        self.list_widget.itemDoubleClicked.connect(self._choose)

        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.diam_edit = QDoubleSpinBox(); self.diam_edit.setRange(0.01, 100); self.diam_edit.setValue(3.175); self.diam_edit.setSuffix(" мм")
        self.flutes_edit = QSpinBox(); self.flutes_edit.setRange(1, 10); self.flutes_edit.setValue(2)
        self.kind_combo = QComboBox(); self.kind_combo.addItems(list(KIND_LABELS.values()))
        self.notes_edit = QLineEdit()
        form.addRow("Название:", self.name_edit)
        form.addRow("Диаметр:", self.diam_edit)
        form.addRow("Число перьев:", self.flutes_edit)
        form.addRow("Тип:", self.kind_combo)
        form.addRow("Заметка:", self.notes_edit)

        add_btn = QPushButton("Добавить в библиотеку")
        add_btn.clicked.connect(self._add)
        remove_btn = QPushButton("Удалить выбранную")
        remove_btn.clicked.connect(self._remove)

        choose_btn = QPushButton("Выбрать эту фрезу")
        choose_btn.setObjectName("primary")
        choose_btn.clicked.connect(self._choose)
        clear_btn = QPushButton("Снять выбор (заблокировать Z)")
        clear_btn.setObjectName("danger")
        clear_btn.clicked.connect(self._clear_selection)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.clicked.connect(self.reject)

        btn_row = QHBoxLayout()
        btn_row.addWidget(choose_btn)
        btn_row.addWidget(clear_btn)
        btn_row.addWidget(cancel_btn)

        edit_row = QHBoxLayout()
        edit_row.addWidget(add_btn)
        edit_row.addWidget(remove_btn)

        outer = QVBoxLayout()
        outer.addWidget(self.list_widget, 1)
        outer.addLayout(form)
        outer.addLayout(edit_row)
        outer.addLayout(btn_row)
        self.setLayout(outer)

    def _refresh_list(self) -> None:
        self.list_widget.clear()
        for tool in self.library.tools:
            item = QListWidgetItem(tool.label())
            self.list_widget.addItem(item)

    def _add(self) -> None:
        name = self.name_edit.text().strip() or "Без названия"
        kind_key = [k for k, v in KIND_LABELS.items() if v == self.kind_combo.currentText()]
        tool = Tool(name=name, diameter=self.diam_edit.value(), flutes=self.flutes_edit.value(),
                    kind=kind_key[0] if kind_key else "end_mill", notes=self.notes_edit.text().strip())
        self.library.add(tool)
        self.library.save()
        self._refresh_list()

    def _remove(self) -> None:
        row = self.list_widget.currentRow()
        if row >= 0:
            self.library.remove(row)
            self.library.save()
            self._refresh_list()

    def _choose(self) -> None:
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self.library.tools):
            return
        self.selected_tool = self.library.tools[row]
        self.accept()

    def _clear_selection(self) -> None:
        self.selected_tool = None
        self.done(2)  # distinct result code: "explicitly cleared" vs plain Cancel
