"""CNC Model Editor - 2D parts with exact dimensions -> GRBL G-code."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QSpinBox,
                               QGroupBox, QLabel, QListWidget, QMainWindow, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

import cam

QSS = """
QWidget{background:#1e1f22;color:#e2e3e5;font-size:12px}
QGroupBox{border:1px solid #3a3b40;border-radius:5px;margin-top:8px;padding-top:6px}
QGroupBox::title{subcontrol-origin:margin;left:8px;color:#9a9da3}
QPushButton{background:#26272b;border:1px solid #3a3b40;border-radius:4px;padding:5px 8px}
QPushButton:hover{border-color:#3aa0ff}
QDoubleSpinBox,QComboBox,QListWidget{background:#2d2e33;border:1px solid #3a3b40;border-radius:4px;padding:3px}
QToolBar QToolButton{padding:5px 10px}
"""


def spin(value, lo=-1000.0, hi=1000.0):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(2)
    s.setValue(value)
    s.setKeyboardTracking(False)
    return s


class Canvas(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.scale, self.origin = 3.0, None
        self.drag = self.pan = None
        self.setMouseTracking(True)
        self.setMinimumSize(400, 300)

    def to_px(self, x, y):
        return QPointF(self.origin.x() + x * self.scale, self.origin.y() - y * self.scale)

    def to_mm(self, p):
        return (p.x() - self.origin.x()) / self.scale, (self.origin.y() - p.y()) / self.scale

    def fit(self):
        w, h = self.win.stock_w.value(), self.win.stock_h.value()
        self.scale = min((self.width() - 80) / w, (self.height() - 80) / h)
        self.origin = QPointF((self.width() - w * self.scale) / 2, (self.height() + h * self.scale) / 2)
        self.update()

    def rect_px(self, x0, y0, x1, y1):
        return QRectF(self.to_px(x0, y1), self.to_px(x1, y0))

    def paintEvent(self, _):
        if self.origin is None:
            self.fit()
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.fillRect(self.rect(), QColor("#2d2e33"))
        w, h = self.win.stock_w.value(), self.win.stock_h.value()
        q.fillRect(self.rect_px(0, 0, w, h), QColor("#37383e"))
        q.setPen(QPen(QColor("#4a4b52"), 1))
        for x in range(0, int(w) + 1, 10):
            q.drawLine(self.to_px(x, 0), self.to_px(x, h))
        for y in range(0, int(h) + 1, 10):
            q.drawLine(self.to_px(0, y), self.to_px(w, y))
        q.setPen(QPen(QColor("#9a9da3"), 2))
        q.drawRect(self.rect_px(0, 0, w, h))
        q.drawText(self.to_px(0, 0) + QPointF(-10, 16), "0,0")
        q.drawText(self.to_px(w / 2, 0) + QPointF(-20, 18), f"{w:g} мм")
        q.drawText(self.to_px(0, h / 2) + QPointF(-52, 0), f"{h:g} мм")
        tool = self.win.tool.value()
        for i, s in enumerate(self.win.shapes):
            sel = i == self.win.list.currentRow()
            try:  # cutter track at real width
                q.setPen(QPen(QColor(58, 160, 255, 60), max(1.0, tool * self.scale),
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                for path in cam.toolpaths(s, tool):
                    if len(path) > 1:
                        q.drawPolyline(QPolygonF([self.to_px(*p) for p in path]))
            except ValueError:
                pass
            q.setPen(QPen(QColor("#ffb020" if sel else "#e2e3e5"), 2))
            box = self.rect_px(*cam.bbox(s))
            if s["type"] == "rect":
                q.drawRect(box)
                text = f"{s['w']:g} × {s['h']:g}"
            else:
                q.drawEllipse(box)
                c = self.to_px(s["x"], s["y"])
                q.drawLine(c + QPointF(-4, 0), c + QPointF(4, 0))
                q.drawLine(c + QPointF(0, -4), c + QPointF(0, 4))
                text = f"Ø{s['d']:g}"
            if sel:
                text += f"   X{s['x']:g} Y{s['y']:g}"
            q.drawText(box.topLeft() + QPointF(0, -5), text)

    def hit(self, x, y):
        tol = 5 / self.scale
        found = []
        for i, s in enumerate(self.win.shapes):
            x0, y0, x1, y1 = cam.bbox(s)
            if x0 - tol <= x <= x1 + tol and y0 - tol <= y <= y1 + tol:
                found.append(((x1 - x0) * (y1 - y0), i))
        return min(found)[1] if found else -1

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            self.pan = e.position()
            return
        x, y = self.to_mm(e.position())
        i = self.hit(x, y)
        self.win.list.setCurrentRow(i)
        if i >= 0:
            s = self.win.shapes[i]
            self.drag = (x - s["x"], y - s["y"])

    def mouseMoveEvent(self, e):
        x, y = self.to_mm(e.position())
        self.win.statusBar().showMessage(f"X {x:.1f}   Y {y:.1f} мм")
        if self.pan is not None:
            self.origin += e.position() - self.pan
            self.pan = e.position()
            self.update()
        elif self.drag and self.win.list.currentRow() >= 0:
            g = float(self.win.snap.currentText())
            s = self.win.shapes[self.win.list.currentRow()]
            s["x"] = round(round((x - self.drag[0]) / g) * g, 2)
            s["y"] = round(round((y - self.drag[1]) / g) * g, 2)
            self.win.refresh()

    def mouseReleaseEvent(self, _):
        self.drag = self.pan = None

    def wheelEvent(self, e):
        x, y = self.to_mm(e.position())
        self.scale = min(60.0, max(0.5, self.scale * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15)))
        self.origin += e.position() - self.to_px(x, y)
        self.update()


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.shapes, self.path, self.dirty = [], None, False
        self.stock_w, self.stock_h = spin(100, 1), spin(60, 1)
        self.snap = QComboBox()
        self.snap.addItems(["0.1", "0.5", "1", "5", "10"])
        self.snap.setCurrentText("1")
        self.params = {k: spin(v, lo, hi) for k, v, lo, hi in (
            ("tool", 3, 0.1, 20), ("depth", 3, 0.1, 30), ("step", 0.5, 0.05, 10), ("feed", 300, 10, 3000),
            ("plunge", 100, 5, 1000), ("safe", 5, 1, 30), ("rpm", 1000, 1, 30000))}
        self.tool = self.params["tool"]
        self.list = QListWidget()
        self.canvas = Canvas(self)
        self.setCentralWidget(self.canvas)

        bar = self.addToolBar("main")
        bar.setMovable(False)
        for title, fn, key in (("Новый", self.new, "Ctrl+N"), ("Открыть", self.open, "Ctrl+O"),
                               ("Сохранить", self.save, "Ctrl+S"), (None, None, None),
                               ("+ Прямоугольник", lambda: self.add("rect"), "R"),
                               ("+ Круг", lambda: self.add("circle"), "C"),
                               ("+ Отверстие", lambda: self.add("hole"), "H"),
                               ("Копия", self.copy, "Ctrl+D"), ("Удалить", self.delete, "Del"), (None, None, None),
                               ("Весь лист", self.canvas.fit, "F"), ("Экспорт G-code", self.export, "Ctrl+E"),
                               ("Экспорт для ЛАЗЕРА", self.export_laser, "Ctrl+L")):
            if title is None:
                bar.addSeparator()
                continue
            a = QAction(title, self)
            a.setShortcut(QKeySequence(key))
            a.setToolTip(f"{title} ({key})")
            a.triggered.connect(lambda _=False, f=fn: f())
            bar.addAction(a)

        stock = self.form("Заготовка, мм", (("Ширина X", self.stock_w), ("Высота Y", self.stock_h),
                                            ("Привязка мышью", self.snap)))
        self.fields = {k: spin(0) for k in ("x", "y", "w", "h", "d")}
        self.side = QComboBox()
        for key, title in (("outside", "Снаружи"), ("inside", "Внутри"), ("on", "По линии")):
            self.side.addItem(title, key)
        self.labels = {"x": "X (центр / левый край)", "y": "Y (центр / нижний край)",
                       "w": "Ширина", "h": "Высота", "d": "Диаметр"}
        self.props = self.form("Размеры фигуры, мм", [(self.labels[k], f) for k, f in self.fields.items()]
                               + [("Рез", self.side)])
        cutting = self.form("Фрезерование", [(t, self.params[k]) for k, t in (
            ("tool", "Фреза Ø, мм"), ("depth", "Глубина, мм"), ("step", "За проход, мм"),
            ("feed", "Подача, мм/мин"), ("plunge", "Врезание, мм/мин"), ("safe", "Безопасная Z, мм"),
            ("rpm", "Шпиндель S"))])
        export = QPushButton("Экспорт G-code для фрезера")
        export.clicked.connect(self.export)
        self.dock("Фигуры", Qt.DockWidgetArea.LeftDockWidgetArea, [stock, self.list, self.props])
        self.dock("Обработка", Qt.DockWidgetArea.RightDockWidgetArea,
                  [cutting, export, QLabel("X0 Y0 — левый нижний угол,\nZ0 — верх заготовки.")])

        self.list.currentRowChanged.connect(lambda _: self.load_props())
        for k, f in self.fields.items():
            f.valueChanged.connect(lambda v, k=k: self.set_prop(k, v))
        self.side.currentIndexChanged.connect(lambda _: self.set_prop("side", self.side.currentData()))
        for f in (self.stock_w, self.stock_h):
            f.valueChanged.connect(lambda _: (setattr(self, "dirty", True), self.canvas.fit()))
        for f in self.params.values():
            f.valueChanged.connect(lambda _: self.canvas.update())
        self.load_props()
        self.title()

    def form(self, title, rows):
        box = QGroupBox(title)
        lay = QFormLayout(box)
        for label, w in rows:
            lay.addRow(label, w)
        return box

    def dock(self, title, area, widgets):
        d = QDockWidget(title, self)
        d.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        body = QWidget()
        lay = QVBoxLayout(body)
        for w in widgets:
            lay.addWidget(w)
        if title == "Обработка":
            lay.addStretch(1)
        d.setWidget(body)
        self.addDockWidget(area, d)

    def title(self):
        self.setWindowTitle(f"CNC Model Editor — {self.path.name if self.path else 'без имени'}")

    def add(self, kind):
        w, h = self.stock_w.value(), self.stock_h.value()
        s = {"type": kind, "x": w / 2, "y": h / 2}
        if kind == "rect":
            s.update(x=10, y=10, w=max(1, w - 20), h=max(1, h - 20), side="outside")
        else:
            s["d"] = 6 if kind == "hole" else 20
            if kind == "circle":
                s["side"] = "inside"
        self.insert(s)

    def insert(self, s):
        self.shapes.append(s)
        self.dirty = True
        self.refresh()
        self.list.setCurrentRow(len(self.shapes) - 1)

    def copy(self):
        i = self.list.currentRow()
        if i >= 0:
            s = dict(self.shapes[i])
            s["x"] += 10
            self.insert(s)

    def delete(self):
        i = self.list.currentRow()
        if i >= 0:
            del self.shapes[i]
            self.dirty = True
            self.refresh()

    def describe(self, s):
        size = f"{s['w']:g}×{s['h']:g}" if s["type"] == "rect" else f"Ø{s['d']:g}"
        return f"{cam.TYPES[s['type']]} {size}  (X{s['x']:g} Y{s['y']:g})"

    def refresh(self):
        row = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems([self.describe(s) for s in self.shapes])
        self.list.setCurrentRow(min(row, len(self.shapes) - 1))
        self.list.blockSignals(False)
        self.load_props()

    def load_props(self):
        i = self.list.currentRow()
        s = self.shapes[i] if i >= 0 else None
        self.props.setEnabled(s is not None)
        for k, f in self.fields.items():
            f.blockSignals(True)
            f.setRange(0.1 if k in "whd" else -1000, 1000)
            f.setValue(s.get(k, 0) if s else 0)
            f.setEnabled(bool(s) and k in s)
            f.blockSignals(False)
        self.side.blockSignals(True)
        self.side.setEnabled(bool(s) and "side" in s)
        if s and "side" in s:
            self.side.setCurrentIndex(self.side.findData(s["side"]))
        self.side.blockSignals(False)
        self.canvas.update()

    def set_prop(self, key, value):
        i = self.list.currentRow()
        if i >= 0 and key in self.shapes[i]:
            self.shapes[i][key] = value
            self.dirty = True
            self.list.item(i).setText(self.describe(self.shapes[i]))
            self.canvas.update()

    def project(self):
        return {"stock": [self.stock_w.value(), self.stock_h.value()], "shapes": self.shapes,
                "params": {k: f.value() for k, f in self.params.items()}}

    def apply(self, data):
        self.stock_w.setValue(data["stock"][0])
        self.stock_h.setValue(data["stock"][1])
        for k, v in data["params"].items():
            self.params[k].setValue(v)
        self.shapes = data["shapes"]
        self.list.setCurrentRow(-1)
        self.refresh()
        self.dirty = False
        self.canvas.fit()

    def confirm(self):
        if not self.dirty:
            return True
        b = QMessageBox.StandardButton
        r = QMessageBox.question(self, "CNC Model Editor", "Сохранить изменения?", b.Save | b.Discard | b.Cancel)
        if r == b.Save:
            return self.save()
        return r == b.Discard

    def new(self):
        if self.confirm():
            self.shapes, self.path, self.dirty = [], None, False
            self.refresh()
            self.title()

    def open(self):
        if not self.confirm():
            return
        name, _ = QFileDialog.getOpenFileName(self, "Открыть", "", "Проект (*.cncm)")
        if name:
            try:
                self.apply(json.loads(Path(name).read_text(encoding="utf-8")))
                self.path = Path(name)
                self.title()
            except Exception as e:
                QMessageBox.warning(self, "Не открылось", str(e))

    def save(self):
        if not self.path:
            name, _ = QFileDialog.getSaveFileName(self, "Сохранить", "деталь.cncm", "Проект (*.cncm)")
            if not name:
                return False
            self.path = Path(name)
        self.path.write_text(json.dumps(self.project(), ensure_ascii=False, indent=1), encoding="utf-8")
        self.dirty = False
        self.title()
        return True

    def export(self):
        try:
            text = cam.gcode(self.shapes, self.project()["params"])
        except ValueError as e:
            QMessageBox.warning(self, "Нельзя экспортировать", str(e))
            return
        name, _ = QFileDialog.getSaveFileName(self, "Экспорт G-code", "деталь.nc", "G-code (*.nc *.gcode)")
        if name:
            Path(name).write_text(text, encoding="ascii")
            self.statusBar().showMessage(f"Сохранено: {name}", 8000)

    def export_laser(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Экспорт для лазера")
        form = QFormLayout(dlg)
        beam = spin(0.15, 0.01, 2); power = QSpinBox(); power.setRange(1, 100); power.setValue(80); power.setSuffix(" %")
        feed = spin(300, 10, 6000); passes = QSpinBox(); passes.setRange(1, 50); passes.setValue(3)
        smax = spin(12000, 1, 100000)
        for label, w in (("Ширина луча, мм", beam), ("Мощность", power), ("Скорость, мм/мин", feed),
                         ("Проходов", passes), ("Максимум S ($30)", smax)):
            form.addRow(label, w)
        form.addRow(QLabel("Z не двигается: фокус выставьте вручную.\nЛазер включается только на рабочих проходах (M4)."))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            text = cam.laser_gcode(self.shapes, beam.value(), smax.value() * power.value() / 100,
                                   feed.value(), passes.value())
        except ValueError as e:
            QMessageBox.warning(self, "Нельзя экспортировать", str(e))
            return
        name, _ = QFileDialog.getSaveFileName(self, "Экспорт для лазера", "деталь_лазер.nc", "G-code (*.nc *.gcode)")
        if name:
            Path(name).write_text(text, encoding="ascii")
            self.statusBar().showMessage(f"Сохранено (лазер): {name}", 8000)

    def closeEvent(self, e):
        e.accept() if self.confirm() else e.ignore()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.ico"))))
    w = Window()
    if len(sys.argv) > 1:
        w.path = Path(sys.argv[1])
        w.apply(json.loads(w.path.read_text(encoding="utf-8")))
        w.title()
    w.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
