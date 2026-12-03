"""Heightmap group box: border/grid/probe parameters, create/load/save, progress and preview."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from ..grbl.heightmap import HeightMap
from .heightmap_view import HeightmapGridView


class HeightmapPanel(QGroupBox):
    create_clicked = Signal(HeightMap)  # requests probing with this (not-yet-measured) map
    stop_clicked = Signal()
    use_toggled = Signal(bool)
    map_changed = Signal(object)  # HeightMap | None
    auto_border_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__("Карта высот (Heightmap)", parent)
        self.hmap: HeightMap | None = None
        self.map_path: str | None = None

        self.use_chk = QCheckBox("Использовать карту при выполнении программы")
        self.use_chk.toggled.connect(self.use_toggled.emit)

        self.path_label = QLineEdit("Нет файла")
        self.path_label.setReadOnly(True)
        open_btn = QPushButton("Открыть…")
        open_btn.clicked.connect(self._open)
        save_btn = QPushButton("Сохранить…")
        save_btn.clicked.connect(self._save)

        file_row = QHBoxLayout()
        file_row.addWidget(QLabel("Файл:"))
        file_row.addWidget(self.path_label, 1)
        file_row.addWidget(open_btn)
        file_row.addWidget(save_btn)

        # border
        self.border_x = QDoubleSpinBox(); self.border_x.setRange(-10000, 10000); self.border_x.setSuffix(" мм")
        self.border_y = QDoubleSpinBox(); self.border_y.setRange(-10000, 10000); self.border_y.setSuffix(" мм")
        self.border_w = QDoubleSpinBox(); self.border_w.setRange(1, 10000); self.border_w.setValue(100); self.border_w.setSuffix(" мм")
        self.border_h = QDoubleSpinBox(); self.border_h.setRange(1, 10000); self.border_h.setValue(100); self.border_h.setSuffix(" мм")
        border_grid = QGridLayout()
        border_grid.addWidget(QLabel("X:"), 0, 0); border_grid.addWidget(self.border_x, 0, 1)
        border_grid.addWidget(QLabel("Y:"), 0, 2); border_grid.addWidget(self.border_y, 0, 3)
        border_grid.addWidget(QLabel("Ширина:"), 1, 0); border_grid.addWidget(self.border_w, 1, 1)
        border_grid.addWidget(QLabel("Высота:"), 1, 2); border_grid.addWidget(self.border_h, 1, 3)
        auto_btn = QPushButton("Авто (по загруженной программе)")
        auto_btn.clicked.connect(self.auto_border_requested.emit)
        border_grid.addWidget(auto_btn, 2, 0, 1, 4)
        border_box = QGroupBox("Границы области")
        border_box.setLayout(border_grid)

        # probe grid
        self.grid_x = QDoubleSpinBox(); self.grid_x.setRange(1, 1000); self.grid_x.setValue(10); self.grid_x.setSuffix(" мм")
        self.grid_y = QDoubleSpinBox(); self.grid_y.setRange(1, 1000); self.grid_y.setValue(10); self.grid_y.setSuffix(" мм")
        self.z_top = QDoubleSpinBox(); self.z_top.setRange(-100, 100); self.z_top.setValue(5); self.z_top.setSuffix(" мм")
        self.z_bottom = QDoubleSpinBox(); self.z_bottom.setRange(-200, 100); self.z_bottom.setValue(-10); self.z_bottom.setSuffix(" мм")
        self.probe_feed = QDoubleSpinBox(); self.probe_feed.setRange(1, 2000); self.probe_feed.setValue(100); self.probe_feed.setSuffix(" мм/мин")
        grid_grid = QGridLayout()
        grid_grid.addWidget(QLabel("Шаг X:"), 0, 0); grid_grid.addWidget(self.grid_x, 0, 1)
        grid_grid.addWidget(QLabel("Шаг Y:"), 0, 2); grid_grid.addWidget(self.grid_y, 0, 3)
        grid_grid.addWidget(QLabel("Zt (безопасная высота):"), 1, 0, 1, 2); grid_grid.addWidget(self.z_top, 1, 2, 1, 2)
        grid_grid.addWidget(QLabel("Zb (глубина поиска):"), 2, 0, 1, 2); grid_grid.addWidget(self.z_bottom, 2, 2, 1, 2)
        grid_grid.addWidget(QLabel("Подача щупа F:"), 3, 0, 1, 2); grid_grid.addWidget(self.probe_feed, 3, 2, 1, 2)
        grid_box = QGroupBox("Сетка пробирования")
        grid_box.setLayout(grid_grid)

        self.create_btn = QPushButton("▶ Создать (пробировать)")
        self.create_btn.setObjectName("primary")
        self.create_btn.clicked.connect(self._on_create)
        self.stop_btn = QPushButton("⏹ Стоп")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_clicked.emit)
        self.progress = QProgressBar()

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.create_btn)
        btn_row.addWidget(self.stop_btn)

        self.view = HeightmapGridView()
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)

        outer = QVBoxLayout()
        outer.addWidget(self.use_chk)
        outer.addLayout(file_row)
        outer.addWidget(border_box)
        outer.addWidget(grid_box)
        outer.addLayout(btn_row)
        outer.addWidget(self.progress)
        outer.addWidget(self.view, 1)
        outer.addWidget(self.status_label)
        self.setLayout(outer)

    def set_border_from_bounds(self, xmin: float, ymin: float, xmax: float, ymax: float) -> None:
        self.border_x.setValue(xmin)
        self.border_y.setValue(ymin)
        self.border_w.setValue(max(xmax - xmin, 1.0))
        self.border_h.setValue(max(ymax - ymin, 1.0))

    def _on_create(self) -> None:
        hmap = HeightMap(
            origin_x=self.border_x.value(), origin_y=self.border_y.value(),
            width=self.border_w.value(), height=self.border_h.value(),
            step_x=self.grid_x.value(), step_y=self.grid_y.value(),
        )
        self.hmap = hmap
        self.view.set_heightmap(hmap)
        self.progress.setMaximum(hmap.cols * hmap.rows)
        self.progress.setValue(0)
        self.status_label.setText(f"Пробирование: {hmap.cols}x{hmap.rows} точек…")
        self.create_clicked.emit(hmap)

    def probe_params(self) -> tuple[float, float, float]:
        return self.z_top.value(), self.z_bottom.value(), self.probe_feed.value()

    def set_probing(self, running: bool) -> None:
        self.create_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)

    def on_point_probed(self, ix: int, iy: int, z: float) -> None:
        self.view.update()

    def on_progress(self, done: int, total: int) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)

    def on_finished(self, completed: bool) -> None:
        self.set_probing(False)
        if completed and self.hmap is not None:
            self.status_label.setText(f"Готово: {len(self.hmap.points)} точек измерено.")
            self.map_changed.emit(self.hmap)
        else:
            self.status_label.setText("Пробирование остановлено.")

    def on_error(self, message: str) -> None:
        self.status_label.setText(message)

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Открыть карту высот", "", "Heightmap (*.json)")
        if not path:
            return
        self.hmap = HeightMap.load(path)
        self.map_path = path
        self.path_label.setText(Path(path).name)
        self.view.set_heightmap(self.hmap)
        self.status_label.setText(f"Загружено {len(self.hmap.points)} точек из {Path(path).name}")
        self.map_changed.emit(self.hmap)

    def _save(self) -> None:
        if self.hmap is None:
            self.status_label.setText("Сначала создайте или откройте карту.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить карту высот", "heightmap.json", "Heightmap (*.json)")
        if not path:
            return
        self.hmap.save(path)
        self.map_path = path
        self.path_label.setText(Path(path).name)
        self.status_label.setText(f"Сохранено в {Path(path).name}")
