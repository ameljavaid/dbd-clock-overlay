"""Settings: defaults merged with the user's config.json (next to the exe)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from .maps import app_dir

# Region boxes are fractions of the monitor: [left, top, width, height].
# The perk/HUD regions below are starting guesses - press F7 in game to save
# calibration screenshots, then adjust (see docs/CALIBRATION.md).
DEFAULTS: dict = {
    "monitor": 1,
    "colours": {"ring": "#c9c9c9", "accent": "#ff4d4d", "text": "#ffffff",
                "panel_bg": "#141414", "hooked": "#ffd400", "dying": "#ff3b3b",
                "caption": "#ffffff"},
    "hotkeys": {
        "toggle_all": "<f8>",
        "edit_mode": "<ctrl>+<f7>",
        "calibration_capture": "<f7>",
        "next_map": "<f9>",
        "previous_map": "<f10>",
        "toggle_map_detect": "<ctrl>+<f8>",
        "cycle_perk_detail": "<alt>+p",
        "clear_perks": "<alt>+c",
        "quit": "<ctrl>+<shift>+<f8>",
        "toggle_clock": "<alt>+1",
        "toggle_teammate_perks": "<alt>+2",
        "toggle_chaos_shuffle": "<alt>+3",
        "toggle_hud_assist": "<alt>+4",
        "toggle_captions": "<alt>+5",
        "toggle_flash_dimmer": "<alt>+6",
    },
    "map_detect": {"interval_seconds": 2.0, "confirm_scans": 2, "region": None},
    "panels": {
        # enabled = the feature runs at all; visible = shown right now (hotkeys flip this)
        "clock": {"enabled": True, "visible": True, "x": None, "y": 20, "size": 240, "opacity_note": ""},
        "teammate_perks": {"enabled": True, "visible": True, "x": 20, "y": 260,
                           "detail": 2, "icon_size": 40, "row_spacing": 74, "read_delay_ms": 350,
                           "learn_unknown_icons": True},
        "chaos_shuffle": {"enabled": False, "visible": True, "x": None, "y": None,
                          "detail": 3, "icon_size": 44, "interval_seconds": 3.0},
        "hud_assist": {"enabled": False, "visible": True, "interval_seconds": 0.4,
                       "outline_width": 5, "match_threshold": 0.8},
        "captions": {"enabled": False, "visible": True, "y_from_bottom": 220, "font_size": 20,
                     "hold_seconds": 2.5, "threshold": 0.72, "mute_hint": True},
        "flash_dimmer": {"enabled": False, "visible": True, "strength": 0.6,
                         "trigger_brightness": 0.82, "jump": 0.3},
    },
    "regions": {
        # TAB / pause screen player list. Row 1 boxes; later rows are offset by row_step.
        "scoreboard": {"rows": 4, "row_step": 0.105,
                       "name": [0.16, 0.30, 0.20, 0.04],
                       "perk": [0.40, 0.285, 0.045, 0.08], "perk_step": 0.05, "perks_per_row": 4},
        # Your own perks in the in-match HUD (bottom right), four boxes.
        "own_perks": [[0.875, 0.80, 0.045, 0.08], [0.915, 0.74, 0.045, 0.08],
                      [0.915, 0.86, 0.045, 0.08], [0.955, 0.80, 0.045, 0.08]],
        # Survivor status portraits on the left of the in-match HUD.
        "hud_portraits": {"rows": 4, "row_step": 0.085, "first": [0.02, 0.36, 0.05, 0.075]},
    },
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def config_path() -> Path:
    return app_dir() / "config.json"


def load_config(path: Path | None = None) -> dict:
    path = path or config_path()
    if path.exists():
        user = json.loads(path.read_text(encoding="utf-8"))
        user.pop("hotkeys_note", None)
        cfg = _merge(DEFAULTS, user)
    else:
        cfg = copy.deepcopy(DEFAULTS)
        save_config(cfg, path)
    return cfg


def save_config(cfg: dict, path: Path | None = None) -> None:
    (path or config_path()).write_text(json.dumps(cfg, indent=2), encoding="utf-8")
