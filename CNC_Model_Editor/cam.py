"""Geometry and GRBL G-code. Units: mm. X0 Y0 = lower-left of stock, Z0 = top of stock."""
import math

TYPES = {"hole": "Отверстие", "circle": "Круг (контур)", "rect": "Прямоугольник"}


def bbox(s):
    if s["type"] == "rect":
        return s["x"], s["y"], s["x"] + s["w"], s["y"] + s["h"]
    r = s["d"] / 2
    return s["x"] - r, s["y"] - r, s["x"] + r, s["y"] + r


def circle(cx, cy, r):
    n = max(36, int(2 * math.pi * r / 0.5))
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]


def toolpaths(s, tool):
    """Closed paths (or a single point = drilling) for one shape."""
    t = tool / 2
    if s["type"] == "hole":
        if s["d"] < tool - 1e-6:
            raise ValueError(f"Отверстие Ø{s['d']:g} меньше фрезы Ø{tool:g}")
        rmax = s["d"] / 2 - t
        if rmax < 1e-3:
            return [[(s["x"], s["y"])]]
        n = math.ceil(rmax / (tool * 0.45))  # concentric rings clear the whole hole
        paths = [circle(s["x"], s["y"], rmax * i / n) for i in range(1, n + 1)]
        return [[(s["x"], s["y"])]] + paths
    side = s.get("side", "outside")
    off = {"outside": t, "inside": -t, "on": 0}[side]
    if s["type"] == "circle":
        r = s["d"] / 2 + off
        if r <= 0:
            raise ValueError(f"Круг Ø{s['d']:g} слишком мал для фрезы Ø{tool:g}")
        return [circle(s["x"], s["y"], r)]
    x0, y0, x1, y1 = bbox(s)
    if side == "outside":  # rounded corners keep the part's corners sharp
        p = []
        for cx, cy, a0 in ((x1, y0, -90), (x1, y1, 0), (x0, y1, 90), (x0, y0, 180)):
            for i in range(13):
                a = math.radians(a0 + i * 7.5)
                p.append((cx + t * math.cos(a), cy + t * math.sin(a)))
        return [p + [p[0]]]
    x0, y0, x1, y1 = x0 - off, y0 - off, x1 + off, y1 - off if False else y1 + off
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"Прямоугольник {s['w']:g}×{s['h']:g} слишком мал для фрезы Ø{tool:g}")
    return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]


def laser_gcode(shapes, beam, s_power, feed, passes):
    """Laser cutting/engraving: no Z moves (focus is set by hand), beam offset like a tool of
    diameter `beam`, M4 dynamic power so the beam is off on rapids and dims on slowdowns."""
    if not shapes:
        raise ValueError("Нет фигур")
    if feed <= 0 or passes < 1 or s_power <= 0:
        raise ValueError("Мощность, подача и число проходов должны быть больше нуля")
    out = ["(CNC Model Editor - LASER)", f"(beam {beam:g} mm  S{s_power:.0f}  F{feed:.0f}  passes {passes})",
           "G21 G90 G17 G94", "M5", f"M4 S{s_power:.0f}"]
    order = sorted(shapes, key=lambda s: 0 if s["type"] == "hole" else 2 if s.get("side") == "outside" else 1)
    for s in order:
        if s["type"] == "hole":
            s = {"type": "circle", "x": s["x"], "y": s["y"], "d": s["d"], "side": "inside"}
        for _ in range(passes):
            for path in toolpaths(s, beam):
                if len(path) < 2:
                    continue
                x, y = path[0]
                out.append(f"G0 X{x:.3f} Y{y:.3f}")
                out.append(f"G1 X{path[1][0]:.3f} Y{path[1][1]:.3f} F{feed:.0f}")
                out += [f"G1 X{x:.3f} Y{y:.3f}" for x, y in path[2:]]
    out += ["M5", "G0 X0 Y0", "M2"]
    return "\n".join(out) + "\n"


def gcode(shapes, p):
    for k in ("tool", "depth", "step", "feed", "plunge", "safe"):
        if p[k] <= 0:
            raise ValueError(f"Параметр {k} должен быть больше нуля")
    if not shapes:
        raise ValueError("Нет фигур")
    passes = math.ceil(p["depth"] / p["step"] - 1e-9)
    depths = [-min(p["depth"], p["step"] * (i + 1)) for i in range(passes)]
    out = ["(CNC Model Editor)", f"(tool D{p['tool']:g}  depth {p['depth']:g})",
           "G21 G90 G17 G94", f"G0 Z{p['safe']:.3f}", f"M3 S{p['rpm']:.0f}", "G4 P3"]
    # holes first, then inner cuts, outer contours last so the part stays held
    order = sorted(shapes, key=lambda s: 0 if s["type"] == "hole" else 2 if s.get("side") == "outside" else 1)
    for s in order:
        paths = toolpaths(s, p["tool"])
        for z in depths:
            for path in paths:
                x, y = path[0]
                out += [f"G0 Z{p['safe']:.3f}", f"G0 X{x:.3f} Y{y:.3f}", f"G1 Z{z:.3f} F{p['plunge']:.0f}"]
                if len(path) > 1:
                    out.append(f"G1 X{path[1][0]:.3f} Y{path[1][1]:.3f} F{p['feed']:.0f}")
                    out += [f"G1 X{x:.3f} Y{y:.3f}" for x, y in path[2:]]
        out.append(f"G0 Z{p['safe']:.3f}")
    out += ["M5", "G0 X0 Y0", "M2"]
    return "\n".join(out) + "\n"
