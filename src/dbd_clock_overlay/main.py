"""Entry point: python -m dbd_clock_overlay  (or the built DBDClockOverlay.exe)."""
from __future__ import annotations

import argparse
import json
import queue
import tkinter as tk

from .maps import app_dir, load_maps
from .overlay import ClockOverlay

DEFAULTS = {
    "x": 40, "y": 200, "size": 300, "opacity": 0.85,
    "ring_colour": "#c9c9c9", "accent_colour": "#ff4d4d", "text_colour": "#ffffff",
    "scan_interval_seconds": 2.0,
    "monitor": 1,
    "scan_region": None,
    "confirm_scans": 2,
    "hotkeys": {
        "toggle_overlay": "<f8>",
        "next_map": "<f9>",
        "previous_map": "<f10>",
        "toggle_auto_detect": "<ctrl>+<f8>",
        "quit": "<ctrl>+<shift>+<f8>",
    },
}


def load_config() -> dict:
    path = app_dir() / "config.json"
    cfg = json.loads(json.dumps(DEFAULTS))
    if path.exists():
        user = json.loads(path.read_text(encoding="utf-8"))
        hk = {**cfg["hotkeys"], **user.get("hotkeys", {})}
        cfg.update(user)
        cfg["hotkeys"] = hk
    else:
        path.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
    return cfg


def main() -> None:
    ap = argparse.ArgumentParser(description="DBD clock-callout overlay")
    ap.add_argument("--demo", metavar="MAP", help="show one map without screen scanning")
    args = ap.parse_args()

    cfg = load_config()
    maps = sorted(load_maps(), key=lambda m: (m.realm, m.name))
    root = tk.Tk()
    root.title("DBD Clock Overlay")
    overlay = ClockOverlay(root, cfg)
    events: queue.Queue = queue.Queue()  # other threads -> Tk thread
    index = {"i": -1}

    def pump() -> None:
        while not events.empty():
            kind, val = events.get_nowait()
            if kind == "map":
                index["i"] = maps.index(val) if val in maps else index["i"]
                overlay.show_map(val)
            elif kind == "status":
                if not overlay.current:
                    overlay.show_map(None, val)
            elif kind == "toggle":
                overlay.toggle()
            elif kind == "step":
                index["i"] = (index["i"] + val) % len(maps)
                overlay.show_map(maps[index["i"]])
            elif kind == "quit":
                root.destroy()
                return
        root.after(100, pump)

    detector = None
    if args.demo:
        from .maps import match_map
        m = match_map(args.demo, maps)
        overlay.show_map(m, "" if m else f"No map matches '{args.demo}'")
    else:
        try:
            from .detector import MapDetector
            detector = MapDetector(
                maps, on_map=lambda m: events.put(("map", m)),
                interval=cfg["scan_interval_seconds"], monitor=cfg["monitor"],
                region=cfg["scan_region"], confirm=cfg["confirm_scans"],
                on_error=lambda msg: events.put(("status", msg)))
            detector.start()
        except ImportError as e:
            overlay.show_map(None, f"Auto-detect off ({e.name} missing)")

    def toggle_detect() -> None:
        if detector:
            if detector.enabled.is_set():
                detector.enabled.clear()
            else:
                detector.enabled.set()

    try:
        from pynput import keyboard
        hk = cfg["hotkeys"]
        listener = keyboard.GlobalHotKeys({
            hk["toggle_overlay"]: lambda: events.put(("toggle", None)),
            hk["next_map"]: lambda: events.put(("step", 1)),
            hk["previous_map"]: lambda: events.put(("step", -1)),
            hk["toggle_auto_detect"]: toggle_detect,
            hk["quit"]: lambda: events.put(("quit", None)),
        })
        listener.daemon = True
        listener.start()
    except Exception as e:  # noqa: BLE001
        print(f"Hotkeys unavailable: {e}")

    root.after(100, pump)
    root.mainloop()
    if detector:
        detector.stop()


if __name__ == "__main__":
    main()
