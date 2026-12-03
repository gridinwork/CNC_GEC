"""Parsing helpers for the GRBL 1.1 text protocol (status reports, $$ settings, errors/alarms)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

STATUS_RE = re.compile(r"^<(.*)>$")
SETTING_RE = re.compile(r"^\$(\d+)=([\-0-9.]+)")

AXIS_INVERT_SETTING = 3  # $3 = direction port invert mask (bit0=X, bit1=Y, bit2=Z)


@dataclass
class MachineState:
    state: str = "Disconnected"
    mpos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    wco: tuple[float, float, float] = (0.0, 0.0, 0.0)
    feed: float = 0.0
    speed: float = 0.0
    overrides: tuple[int, int, int] = (100, 100, 100)  # feed, rapid, spindle
    pins: str = ""
    line_number: int | None = None

    @property
    def wpos(self) -> tuple[float, float, float]:
        return (
            self.mpos[0] - self.wco[0],
            self.mpos[1] - self.wco[1],
            self.mpos[2] - self.wco[2],
        )


def parse_status(line: str, prev: MachineState) -> MachineState | None:
    """Parse a GRBL 1.1 '<...>' real-time status report into a MachineState."""
    m = STATUS_RE.match(line.strip())
    if not m:
        return None
    body = m.group(1)
    fields = body.split("|")
    st = MachineState(
        state=prev.state,
        mpos=prev.mpos,
        wco=prev.wco,
        feed=prev.feed,
        speed=prev.speed,
        overrides=prev.overrides,
        pins=prev.pins,
    )
    st.state = fields[0] if fields else prev.state
    for f in fields[1:]:
        if ":" not in f:
            continue
        key, _, val = f.partition(":")
        if key in ("MPos", "WPos"):
            try:
                x, y, z = (float(v) for v in val.split(",")[:3])
            except ValueError:
                continue
            if key == "MPos":
                st.mpos = (x, y, z)
            else:
                # WPos reported directly: derive WCO as mpos-wpos (MPos, if present, is parsed first)
                st.wco = (st.mpos[0] - x, st.mpos[1] - y, st.mpos[2] - z)
        elif key == "WCO":
            try:
                st.wco = tuple(float(v) for v in val.split(",")[:3])
            except ValueError:
                pass
        elif key == "FS":
            try:
                feed_s, speed_s = val.split(",")[:2]
                st.feed = float(feed_s)
                st.speed = float(speed_s)
            except ValueError:
                pass
        elif key == "F":
            try:
                st.feed = float(val)
            except ValueError:
                pass
        elif key == "Ov":
            try:
                st.overrides = tuple(int(v) for v in val.split(",")[:3])
            except ValueError:
                pass
        elif key == "Pn":
            st.pins = val
        elif key == "Ln":
            try:
                st.line_number = int(val)
            except ValueError:
                pass
    return st


def parse_settings(lines: list[str]) -> dict[int, str]:
    """Parse the response of '$$' into {setting_number: raw_value_string}."""
    out: dict[int, str] = {}
    for line in lines:
        m = SETTING_RE.match(line.strip())
        if m:
            out[int(m.group(1))] = m.group(2)
    return out


def invert_mask_to_axes(mask_value: str | int) -> tuple[bool, bool, bool]:
    try:
        m = int(float(mask_value))
    except (TypeError, ValueError):
        m = 0
    return bool(m & 1), bool(m & 2), bool(m & 4)


def axes_to_invert_mask(x: bool, y: bool, z: bool) -> int:
    return (1 if x else 0) | (2 if y else 0) | (4 if z else 0)


_PAREN_COMMENT_RE = re.compile(r"\([^)]*\)")


def strip_comment(raw: str) -> str:
    """Remove a trailing ';' comment and any '(...)' remarks, wherever they sit on the line."""
    line = raw.split(";")[0]
    line = _PAREN_COMMENT_RE.sub(" ", line)
    return line.strip()


GCODE_MOVE_RE = re.compile(r"([A-Za-z])\s*(-?\d*\.?\d+)")


@dataclass
class PathSegment:
    kind: str  # "rapid" | "feed" | "arc"
    start: tuple[float, float, float]
    end: tuple[float, float, float]


@dataclass
class ToolpathResult:
    segments: list[PathSegment] = field(default_factory=list)
    bounds: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # xmin,ymin,xmax,ymax


def parse_toolpath(gcode_lines: list[str]) -> ToolpathResult:
    """A small, pragmatic G-code interpreter good enough for a 2D preview (G0/G1/G2/G3, absolute mode)."""
    x = y = z = 0.0
    absolute = True
    motion = "rapid"
    segments: list[PathSegment] = []
    xmin = ymin = float("inf")
    xmax = ymax = float("-inf")

    def track(px: float, py: float) -> None:
        nonlocal xmin, ymin, xmax, ymax
        xmin, xmax = min(xmin, px), max(xmax, px)
        ymin, ymax = min(ymin, py), max(ymax, py)

    track(x, y)

    for raw in gcode_lines:
        line = strip_comment(raw)
        if not line:
            continue
        tokens = GCODE_MOVE_RE.findall(line.upper())
        if not tokens:
            continue
        words = {letter: float(val) for letter, val in tokens if letter in "XYZIJKFR"}
        gcodes = [float(val) for letter, val in tokens if letter == "G"]
        for g in gcodes:
            if g == 0:
                motion = "rapid"
            elif g == 1:
                motion = "feed"
            elif g == 2:
                motion = "arc_cw"
            elif g == 3:
                motion = "arc_ccw"
            elif g == 90:
                absolute = True
            elif g == 91:
                absolute = False
        if "X" in words or "Y" in words or "Z" in words:
            nx = words.get("X", x if absolute else 0.0)
            ny = words.get("Y", y if absolute else 0.0)
            nz = words.get("Z", z if absolute else 0.0)
            if not absolute:
                nx, ny, nz = x + nx, y + ny, z + nz
            kind = "rapid" if motion == "rapid" else ("arc" if motion.startswith("arc") else "feed")
            segments.append(PathSegment(kind, (x, y, z), (nx, ny, nz)))
            x, y, z = nx, ny, nz
            track(x, y)

    if xmin > xmax:
        xmin = ymin = xmax = ymax = 0.0
    return ToolpathResult(segments=segments, bounds=(xmin, ymin, xmax, ymax))
