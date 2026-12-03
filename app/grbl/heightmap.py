"""Height map data: a grid of probed Z points over a rectangular border, with bilinear lookup.

The compensation offset at any (x, y) is the probed height there minus a baseline (the height at
the grid point nearest the work-coordinate origin), so a job cut with "use heightmap" follows the
real surface instead of an assumed-flat one, while Z0 at the origin stays exactly where it was set.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass
class HeightMap:
    origin_x: float = 0.0
    origin_y: float = 0.0
    width: float = 100.0
    height: float = 100.0
    step_x: float = 10.0
    step_y: float = 10.0
    points: dict[tuple[int, int], float] = field(default_factory=dict)  # (ix, iy) -> measured Z

    @property
    def cols(self) -> int:
        return max(int(round(self.width / self.step_x)) + 1, 2)

    @property
    def rows(self) -> int:
        return max(int(round(self.height / self.step_y)) + 1, 2)

    def grid_points(self) -> list[tuple[int, int, float, float]]:
        """All (ix, iy, x, y) probe locations, in a boustrophedon (zig-zag) order to minimise travel."""
        out = []
        for iy in range(self.rows):
            y = self.origin_y + iy * self.step_y
            col_range = range(self.cols) if iy % 2 == 0 else range(self.cols - 1, -1, -1)
            for ix in col_range:
                x = self.origin_x + ix * self.step_x
                out.append((ix, iy, x, y))
        return out

    def set_point(self, ix: int, iy: int, z: float) -> None:
        self.points[(ix, iy)] = z

    def is_complete(self) -> bool:
        return len(self.points) >= self.cols * self.rows

    def _baseline(self) -> float:
        if not self.points:
            return 0.0
        # Prefer the point nearest the work origin (0, 0); otherwise average everything measured.
        best = None
        best_dist = None
        for (ix, iy), z in self.points.items():
            x = self.origin_x + ix * self.step_x
            y = self.origin_y + iy * self.step_y
            d = x * x + y * y
            if best_dist is None or d < best_dist:
                best_dist, best = d, z
        return best if best is not None else sum(self.points.values()) / len(self.points)

    def offset_at(self, x: float, y: float) -> float:
        """Bilinear-interpolated Z compensation at (x, y); 0 outside the probed area or if empty."""
        if not self.points:
            return 0.0
        fx = (x - self.origin_x) / self.step_x
        fy = (y - self.origin_y) / self.step_y
        ix0 = max(0, min(self.cols - 2, int(fx)))
        iy0 = max(0, min(self.rows - 2, int(fy)))
        tx = max(0.0, min(1.0, fx - ix0))
        ty = max(0.0, min(1.0, fy - iy0))

        def z(ix: int, iy: int) -> float:
            return self.points.get((ix, iy), self._baseline())

        z00, z10 = z(ix0, iy0), z(ix0 + 1, iy0)
        z01, z11 = z(ix0, iy0 + 1), z(ix0 + 1, iy0 + 1)
        top = z00 + (z10 - z00) * tx
        bottom = z01 + (z11 - z01) * tx
        z_here = top + (bottom - top) * ty
        return z_here - self._baseline()

    def to_dict(self) -> dict:
        return {
            "origin_x": self.origin_x, "origin_y": self.origin_y,
            "width": self.width, "height": self.height,
            "step_x": self.step_x, "step_y": self.step_y,
            "points": [[ix, iy, z] for (ix, iy), z in self.points.items()],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "HeightMap":
        hm = cls(
            origin_x=data.get("origin_x", 0.0), origin_y=data.get("origin_y", 0.0),
            width=data.get("width", 100.0), height=data.get("height", 100.0),
            step_x=data.get("step_x", 10.0), step_y=data.get("step_y", 10.0),
        )
        for ix, iy, z in data.get("points", []):
            hm.points[(int(ix), int(iy))] = float(z)
        return hm

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, path: str) -> "HeightMap":
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))


def apply_heightmap_to_gcode(lines: list[str], hmap: HeightMap, max_segment: float = 5.0) -> list[str]:
    """Rewrite straight-move lines so long XY segments are chopped into pieces no longer than
    max_segment (mm) and each piece's Z carries the interpolated heightmap offset added on top of
    whatever Z the original program already specified."""
    from .protocol import GCODE_MOVE_RE, strip_comment

    out: list[str] = []
    x = y = z = 0.0
    absolute = True
    motion = "rapid"

    for raw in lines:
        line = strip_comment(raw)
        if not line:
            out.append(raw)
            continue
        tokens = GCODE_MOVE_RE.findall(line.upper())
        if not tokens:
            out.append(raw)
            continue
        words = {letter: float(val) for letter, val in tokens if letter in "XYZIJKFR"}
        gcodes = [float(val) for letter, val in tokens if letter == "G"]
        for g in gcodes:
            if g == 0:
                motion = "rapid"
            elif g == 1:
                motion = "feed"
            elif g in (2, 3):
                motion = "arc"
            elif g == 90:
                absolute = True
            elif g == 91:
                absolute = False

        has_move = "X" in words or "Y" in words or "Z" in words
        nx = words.get("X", x if absolute else 0.0)
        ny = words.get("Y", y if absolute else 0.0)
        nz = words.get("Z", z if absolute else 0.0)
        if not absolute:
            nx, ny, nz = x + nx, y + ny, z + nz

        is_cutting_xy_move = has_move and motion == "feed" and ("X" in words or "Y" in words)
        if not is_cutting_xy_move:
            # Rapids, arcs, Z-only moves and non-move lines pass through unmodified;
            # compensation only matters for XY cutting moves (G1), which is what a
            # surface-following job actually needs.
            out.append(raw)
        else:
            feed = words.get("F")
            dist = ((nx - x) ** 2 + (ny - y) ** 2) ** 0.5
            steps = max(1, int(dist // max_segment) + 1)
            for i in range(1, steps + 1):
                t = i / steps
                px = x + (nx - x) * t
                py = y + (ny - y) * t
                pz = z + (nz - z) * t + hmap.offset_at(px, py)
                seg = f"G1 X{px:.3f} Y{py:.3f} Z{pz:.3f}"
                if i == 1 and feed is not None:
                    seg += f" F{feed:.0f}"
                out.append(seg)

        if has_move:
            x, y, z = nx, ny, nz

    return out
