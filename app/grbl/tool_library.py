"""The tool (end mill / bit) library: a small persisted catalog the operator builds once.

Unlike the rest of config.json, *which* tool is currently selected is deliberately never
persisted - see ToolState in this module: every launch starts with no tool selected, so Z stays
locked until the operator consciously picks one (or turns the whole check off).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, Signal

APP_DIR = Path(__file__).resolve().parent.parent.parent
LIBRARY_PATH = APP_DIR / "tool_library.json"

DEFAULT_TOOLS = [
    {"name": "Концевая 3.175 мм, 2 пера", "diameter": 3.175, "flutes": 2, "kind": "end_mill", "notes": ""},
    {"name": "Концевая 6 мм, 1 перо", "diameter": 6.0, "flutes": 1, "kind": "end_mill", "notes": ""},
    {"name": "Гравер V-bit 0.2 мм, 20°", "diameter": 0.2, "flutes": 1, "kind": "v_bit", "notes": "угол 20°"},
]


@dataclass
class Tool:
    name: str
    diameter: float = 3.175
    flutes: int = 2
    kind: str = "end_mill"  # end_mill | ball_mill | v_bit | drill
    notes: str = ""
    photo: str = ""  # path to a photo, relative to the app folder

    def label(self) -> str:
        return f"{self.name} (Ø{self.diameter:g} мм)"


class ToolLibrary:
    def __init__(self) -> None:
        self.tools: list[Tool] = []

    def add(self, tool: Tool) -> None:
        self.tools.append(tool)

    def remove(self, index: int) -> None:
        if 0 <= index < len(self.tools):
            del self.tools[index]

    def save(self, path: Path = LIBRARY_PATH) -> None:
        try:
            path.write_text(json.dumps([asdict(t) for t in self.tools], indent=2, ensure_ascii=False),
                             encoding="utf-8")
        except OSError:
            pass

    @classmethod
    def load(cls, path: Path = LIBRARY_PATH) -> "ToolLibrary":
        lib = cls()
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                lib.tools = [Tool(**t) for t in data]
            except (OSError, json.JSONDecodeError, TypeError):
                lib.tools = []
        if not lib.tools:
            lib.tools = [Tool(**t) for t in DEFAULT_TOOLS]
            lib.save(path)
        return lib


class ToolState(QObject):
    """Whether manual Z jog is currently allowed. Never persisted across restarts on purpose:
    'use_library' always starts True and 'selected' always starts None (see MainWindow)."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.use_library = True
        self.selected: Tool | None = None

    def set_use_library(self, enabled: bool) -> None:
        self.use_library = enabled
        self.changed.emit()

    def set_selected(self, tool: Tool | None) -> None:
        self.selected = tool
        self.changed.emit()

    def z_locked(self) -> bool:
        return self.use_library and self.selected is None
