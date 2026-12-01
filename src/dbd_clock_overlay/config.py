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
    "opacity": 0.8,  # whole overlay; 1.0 = solid
    "colours": {"ring": "#c9c9c9", "accent": "#ff4d4d", "text": "#ffffff",
                "panel_bg": "#141414", "hooked": "#ffd400", "dying": "#ff3b3b",
                "caged": "#ffd400", "injured": "#ff8c00", "caption": "#ffffff"},
    # Hotkeys are lists of key names. Change them in the overlay menu.
    "hotkeys": {
        "open_menu": ["shift", "="],
        "toggle_all": ["shift", "-"],
        "next_layout": ["shift", "0"],
    },
    "map_detect": {"enabled": True, "interval_seconds": 2.0, "confirm_scans": 2, "region": None},
    "panels": {
        # enabled = feature runs; visible = shown; locked = can't be dragged/resized; scale = size
        "clock": {"enabled": True, "visible": True, "locked": False, "scale": 1.0,
                  "x": None, "y": 20, "size": 300,
                  "hide_as_killer": True, "show_numbers": True, "view": "basic"},
        "teammate_perks": {"enabled": True, "visible": True, "locked": False, "scale": 1.0,
                           "x": None, "y": None, "detail": 1, "icon_size": 40,
                           "attach_to_hud": True, "show_my_perks": False,
                           "read_delay_ms": 300, "learn_unknown_icons": True},
        "chaos_shuffle": {"enabled": False, "visible": True, "locked": False, "scale": 1.0,
                          "x": None, "y": None, "detail": 3, "icon_size": 44},
        "hud_assist": {"enabled": False, "visible": True, "interval_seconds": 0.4,
                       "outline_width": 5, "match_threshold": 0.8, "hook_bar_threshold": 0.12},
        "captions": {"enabled": False, "visible": True, "locked": False, "scale": 1.0,
                     "x": None, "y": None, "font_size": 20, "hold_seconds": 2.5, "threshold": 0.72},
        "flash_dimmer": {"enabled": False, "visible": True, "strength": 0.6,
                         "trigger_brightness": 0.82, "jump": 0.3},
    },
    # Calibrated from 1920x1080 screenshots at default HUD/UI scale; fractions work on any 16:9 screen.
    "regions": {
        # TAB player list: 4 survivor rows (the killer row is skipped).
        "scoreboard": {"rows": 4, "row_step": 0.10556,
                       "name": [0.3948, 0.1694, 0.2708, 0.0333],
                       "perk": [0.3745, 0.2111, 0.0271, 0.0500], "perk_step": 0.028125,
                       "perks_per_row": 4,
                       "own_row_probe": [0.3125, 0.1722, 0.0521, 0.0926]},
        # Map name shown at the bottom of the TAB screen.
        "scoreboard_map": [0.33, 0.80, 0.34, 0.045],
        # Survivor list on the left of the in-match HUD (row 1 = you).
        "hud_portraits": {"rows": 4, "row_step": 0.0815, "first": [0.0427, 0.3796, 0.0469, 0.0833]},
        # Timer bar drawn under a hooked survivor's name.
        "hud_status_bar": {"rows": 4, "row_step": 0.0815, "first": [0.0958, 0.4435, 0.0552, 0.0167]},
        "hud_names": {"rows": 4, "row_step": 0.0815, "first": [0.0958, 0.4190, 0.1250, 0.0315]},
        # Your own four perks, bottom right of the in-match HUD.
        "own_perks": [[0.8760, 0.7194, 0.0500, 0.0889], [0.8406, 0.7843, 0.0500, 0.0889],
                      [0.9125, 0.7843, 0.0500, 0.0889], [0.8760, 0.8491, 0.0500, 0.0889]],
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
