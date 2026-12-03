"""Load/save persistent settings for CNC Technolab in config.json next to the app."""
from __future__ import annotations

import json
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = APP_DIR / "config.json"

DEFAULTS = {
    "port": "",
    "baud": 115200,
    "jog_feed": 800,
    "jog_step": 1.0,
    "jog_feed_z": 400,
    "jog_step_z": 0.5,
    "invert_x": False,
    "invert_y": False,
    "invert_z": False,
    "api_enabled": True,
    "api_port": 8787,
    "api_token": "",
    "window_geometry": None,
    # Table footprint in machine coordinates (mm) - the magnitudes default to this machine's own
    # $130/$131/$132 (max travel) read 2026-12-03; still jog to each corner and use the "Текущая"
    # buttons in Settings to confirm the actual sign/corner, which $$ alone doesn't tell you.
    "table_x_min": -195.0,
    "table_x_max": 0.0,
    "table_y_min": -295.0,
    "table_y_max": 0.0,
    "table_z_min": -32.0,
    "table_z_max": 0.0,
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            cfg.update(data)
        except (OSError, json.JSONDecodeError):
            pass
    return cfg


def save(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
