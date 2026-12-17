"""Browse, edit and pick a tool from the library."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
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

from ..grbl.tool_library import APP_DIR, Tool, ToolLibrary

PHOTO_DIR = APP_DIR / "tool_photos"

KIND_LABELS = {"end_mill": "Концевая", "ball_mill": "Сферическая", "v_bit": "V-bit (гравер)", "drill": "Сверло"}


class ToolLibraryDialog(QDialog):
    def __init__(self, library: ToolLibrary, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Библиотека фрез")
        self.resize(820, 560)
        self._new_photo = ""
        self.library = library
        self.selected_tool: Tool | None = None

        self.list_widget = QListWidget()
        self._refresh_list()
        self.list_widget.itemDoubleClicked.connect(self._choose)
        self.photo_label = QLabel("Нет фото")
        self.photo_label.setFixedSize(260, 380)
        self.photo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo_label.setStyleSheet("background:#ffffff;color:#666;border:1px solid #555;")
        self.list_widget.currentRowChanged.connect(self._show_photo)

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
        photo_row = QHBoxLayout()
        self.photo_btn = QPushButton("Фото для новой...")
        self.photo_btn.clicked.connect(self._pick_new_photo)
        set_photo_btn = QPushButton("Сменить фото выбранной...")
        set_photo_btn.clicked.connect(self._set_selected_photo)
        photo_row.addWidget(self.photo_btn)
        photo_row.addWidget(set_photo_btn)
        form.addRow("Фото:", photo_row)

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
        top = QHBoxLayout()
        top.addWidget(self.list_widget, 1)
        top.addWidget(self.photo_label)
        outer.addLayout(top, 1)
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
                    kind=kind_key[0] if kind_key else "end_mill", notes=self.notes_edit.text().strip(),
                    photo=self._store_photo(self._new_photo))
        self._new_photo = ""
        self.photo_btn.setText("Фото для новой...")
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

    # ---- photos ----
    def _store_photo(self, src: str) -> str:
        """Copy a chosen picture into tool_photos and return its path relative to the app folder."""
        if not src:
            return ""
        PHOTO_DIR.mkdir(exist_ok=True)
        dst = PHOTO_DIR / f"tool_{time.strftime('%Y%m%d_%H%M%S')}{Path(src).suffix.lower()}"
        try:
            shutil.copy2(src, dst)
        except OSError:
            return ""
        return str(dst.relative_to(APP_DIR)).replace("\\", "/")

    def _pick_photo_file(self) -> str:
        name, _ = QFileDialog.getOpenFileName(self, "Фото фрезы", "", "Картинки (*.jpg *.jpeg *.png *.webp *.bmp)")
        return name

    def _pick_new_photo(self) -> None:
        name = self._pick_photo_file()
        if name:
            self._new_photo = name
            self.photo_btn.setText("Фото: " + Path(name).name)

    def _set_selected_photo(self) -> None:
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self.library.tools):
            return
        name = self._pick_photo_file()
        if name:
            self.library.tools[row].photo = self._store_photo(name)
            self.library.save()
            self._show_photo(row)

    def _show_photo(self, row: int) -> None:
        tool = self.library.tools[row] if 0 <= row < len(self.library.tools) else None
        path = (APP_DIR / tool.photo) if tool and tool.photo else None
        pm = QPixmap(str(path)) if path and path.exists() else QPixmap()
        if pm.isNull():
            self.photo_label.setPixmap(QPixmap())
            self.photo_label.setText("Нет фото")
            return
        self.photo_label.setPixmap(pm.scaled(self.photo_label.size() * 0.97, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
