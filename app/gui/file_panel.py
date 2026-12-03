"""Load a G-code file and run it as a job: start / pause / resume / stop with progress."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)


class FilePanel(QGroupBox):
    file_loaded = Signal(list, str)  # lines, path
    start_clicked = Signal()
    pause_clicked = Signal()
    resume_clicked = Signal()
    stop_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__("Программа (G-код)", parent)
        self.path_label = QLabel("Файл не загружен")
        self.path_label.setWordWrap(True)
        open_btn = QPushButton("Открыть файл…")
        open_btn.clicked.connect(self._open_file)

        self.progress = QProgressBar()
        self.progress.setValue(0)

        self.start_btn = QPushButton("▶ Старт")
        self.start_btn.setObjectName("primary")
        self.start_btn.setEnabled(False)
        self.start_btn.clicked.connect(self.start_clicked.emit)
        self.pause_btn = QPushButton("⏸ Пауза")
        self.pause_btn.setEnabled(False)
        self.pause_btn.clicked.connect(self._on_pause_resume)
        self.stop_btn = QPushButton("⏹ Стоп")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_clicked.emit)

        top = QHBoxLayout()
        top.addWidget(open_btn)
        top.addWidget(self.path_label, 1)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.start_btn)
        btn_row.addWidget(self.pause_btn)
        btn_row.addWidget(self.stop_btn)

        outer = QVBoxLayout()
        outer.addLayout(top)
        outer.addWidget(self.progress)
        outer.addLayout(btn_row)
        self.setLayout(outer)
        self._paused = False

    def _open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Открыть G-код", "", "G-код (*.nc *.ngc *.gcode *.tap *.txt);;Все файлы (*)")
        if not path:
            return
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        self.path_label.setText(path)
        self.progress.setMaximum(max(len(lines), 1))
        self.progress.setValue(0)
        self.start_btn.setEnabled(True)
        self.file_loaded.emit(lines, path)

    def _on_pause_resume(self) -> None:
        if self._paused:
            self.resume_clicked.emit()
        else:
            self.pause_clicked.emit()

    def set_running(self, running: bool) -> None:
        self.start_btn.setEnabled(not running)
        self.pause_btn.setEnabled(running)
        self.stop_btn.setEnabled(running)
        if not running:
            self._paused = False
            self.pause_btn.setText("⏸ Пауза")

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.pause_btn.setText("▶ Продолжить" if paused else "⏸ Пауза")

    def set_progress(self, current: int, total: int) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(current)
