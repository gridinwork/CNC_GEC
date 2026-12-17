"""Geometric transforms of a loaded G-code program (rotation about a point in the XY plane)."""
from __future__ import annotations

import math
import re

_WORD = re.compile(r"([A-Za-z])\s*([-+]?\d*\.?\d+)")
_SKIP_G = {"10", "28", "30", "53", "92"}


def rotate_gcode(lines: list[str], degrees: float, cx: float, cy: float) -> list[str]:
    """Rotate every X/Y position (and I/J arc vectors) by `degrees` CCW about (cx, cy).
    Only absolute programs (G90) are supported; G91 raises ValueError."""
    if abs(degrees) < 1e-9:
        return list(lines)
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    x = y = 0.0
    out = []
    for raw in lines:
        line = raw.strip()
        if not line or line[0] in "(;$%":
            out.append(raw)
            continue
        code = re.sub(r"\(.*?\)", "", line.split(";")[0])
        words = _WORD.findall(code)
        gvals = {v.lstrip("0") or "0" for k, v in words if k.upper() == "G"}
        if "91" in gvals:
            raise ValueError("Программа в относительных координатах (G91): поворот не поддерживается")
        keys = {k.upper() for k, _ in words}
        if gvals & _SKIP_G or not keys & {"X", "Y", "I", "J"}:
            out.append(raw)
            continue
        d = {k.upper(): float(v) for k, v in words}
        x, y = d.get("X", x), d.get("Y", y)
        rx = cx + (x - cx) * c - (y - cy) * s
        ry = cy + (x - cx) * s + (y - cy) * c
        kept = [f"{k.upper()}{v}" for k, v in words if k.upper() not in "XYIJ"]
        xy = [f"X{rx:.3f}", f"Y{ry:.3f}"]
        if "I" in d or "J" in d:
            i, j = d.get("I", 0.0), d.get("J", 0.0)
            xy += [f"I{i * c - j * s:.3f}", f"J{i * s + j * c:.3f}"]
        out.append(" ".join(kept[:1] + xy + kept[1:]))
    return out
