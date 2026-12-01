"""Entry point: python -m dbd_clock_overlay  (or the built DBDClockOverlay.exe)."""
from __future__ import annotations

import argparse
import queue
import tkinter as tk

from . import __version__
from .config import load_config, save_config
from .maps import load_maps, match_map


def main() -> None:
    ap = argparse.ArgumentParser(description="DBD overlay: map clock, perks and accessibility panels")
    ap.add_argument("--demo", metavar="MAP", help="show one map's clock without scanning")
    ap.add_argument("--selftest", action="store_true", help="draw every panel with sample data, then exit")
    args = ap.parse_args()
    if args.selftest:
        return selftest()

    cfg = load_config()
    maps = sorted(load_maps(), key=lambda m: (m.realm, m.name))
    events: queue.Queue = queue.Queue()

    try:
        from .sources import Screen
        mon = Screen(cfg["monitor"]).mon
    except Exception:  # noqa: BLE001
        mon = None

    root = tk.Tk()
    root.title(f"DBD Overlay {__version__}")
    if mon is None:
        mon = {"left": 0, "top": 0, "width": root.winfo_screenwidth(), "height": root.winfo_screenheight()}

    from .ui import Overlay, library_counts

    overlay = Overlay(root, cfg, mon, on_save=lambda: save_config(cfg))
    panels = cfg["panels"]
    workers: dict[str, object] = {}

    from . import workers as w

    if args.demo:
        overlay.state["map"] = match_map(args.demo, maps)
    elif panels["clock"]["enabled"]:
        workers["map"] = w.MapWorker(events, cfg, maps)
    if panels["teammate_perks"]["enabled"]:
        workers["teammates"] = w.TeammatePerksWorker(events, cfg)
    if panels["chaos_shuffle"]["enabled"]:
        workers["own"] = w.OwnPerksWorker(events, cfg)
    if panels["hud_assist"]["enabled"]:
        workers["hud"] = w.HudWorker(events, cfg)
    if panels["flash_dimmer"]["enabled"]:
        workers["flash"] = w.FlashWorker(events, cfg)
    if panels["captions"]["enabled"]:
        workers["captions"] = w.CaptionWorker(events, cfg)
    for wk in workers.values():
        wk.start()

    counts = library_counts()
    if panels["teammate_perks"]["enabled"] and counts["perks"] == 0:
        overlay.set_status("Perk library is empty - perks show as icons until you name them "
                           "(see docs/PERK_LIBRARY.md)")

    map_index = {"i": -1}

    def step_map(d: int) -> None:
        map_index["i"] = (map_index["i"] + d) % len(maps)
        overlay.state["map"] = maps[map_index["i"]]
        overlay.redraw()

    def cycle_detail() -> None:
        for name in ("teammate_perks", "chaos_shuffle"):
            panels[name]["detail"] = panels[name]["detail"] % 3 + 1
        overlay.set_status(f"Perk detail level {panels['teammate_perks']['detail']} "
                           "(1 icons, 2 + names, 3 + summaries)")
        save_config(cfg)

    def calibrate() -> None:
        try:
            out = w.save_calibration(cfg)
            overlay.set_status(f"Calibration screenshot saved to {out}")
        except Exception as e:  # noqa: BLE001
            overlay.set_status(f"Calibration failed: {e}")

    def toggle_map_detect() -> None:
        mw = workers.get("map")
        if mw:
            (mw.paused.clear if mw.paused.is_set() else mw.paused.set)()
            overlay.set_status("Map auto-detect " + ("paused" if mw.paused.is_set() else "on"))

    def pump() -> None:
        try:
            while True:
                kind, val = events.get_nowait()
                if kind == "map":
                    overlay.state["map"] = val
                    overlay.state["teammates"] = []  # new match, old perks no longer apply
                    overlay.state["own_perks"] = []
                    if val in maps:
                        map_index["i"] = maps.index(val)
                    overlay.redraw()
                elif kind in ("teammates", "own_perks", "hud"):
                    overlay.state[kind] = val
                    overlay.redraw()
                elif kind == "caption":
                    overlay.add_caption(val)
                elif kind == "flash":
                    overlay.flash(val)
                elif kind == "status":
                    overlay.set_status(val)
                elif kind == "call":
                    val()
        except queue.Empty:
            pass
        root.after(50, pump)

    def ui(fn):
        return lambda: events.put(("call", fn))

    try:
        from pynput import keyboard

        hk = cfg["hotkeys"]
        bindings = {
            hk["toggle_all"]: ui(overlay.toggle_all),
            hk["edit_mode"]: ui(overlay.toggle_edit),
            hk["calibration_capture"]: ui(calibrate),
            hk["next_map"]: ui(lambda: step_map(1)),
            hk["previous_map"]: ui(lambda: step_map(-1)),
            hk["toggle_map_detect"]: ui(toggle_map_detect),
            hk["cycle_perk_detail"]: ui(cycle_detail),
            hk["clear_perks"]: ui(lambda: (overlay.state.update(teammates=[], own_perks=[]), overlay.redraw())),
            hk["quit"]: ui(root.destroy),
        }
        for name in overlay.PANELS:
            key = hk.get(f"toggle_{name}")
            if key:
                bindings[key] = ui(lambda n=name: overlay.toggle_panel(n))
        hotkeys = keyboard.GlobalHotKeys(bindings)
        hotkeys.daemon = True
        hotkeys.start()

        tm = workers.get("teammates")
        if tm:
            # Only listens for the TAB key so the player list is read once it is on screen.
            def on_press(key):
                if key == keyboard.Key.tab:
                    tm.trigger.set()
            tab = keyboard.Listener(on_press=on_press)
            tab.daemon = True
            tab.start()
    except Exception as e:  # noqa: BLE001
        overlay.set_status(f"Hotkeys unavailable: {e}")

    root.after(50, pump)
    root.mainloop()
    for wk in workers.values():
        wk.stop()
    save_config(cfg)


def selftest() -> None:
    """Draw every panel with fake data and exit - used by CI on Windows."""
    import copy

    import numpy as np

    from .audio_match import Hit
    from .config import DEFAULTS
    from .ui import Overlay
    from .workers import PerkSlot, PlayerRow

    cfg = copy.deepcopy(DEFAULTS)
    for p in cfg["panels"].values():
        p["enabled"] = True
    root = tk.Tk()
    mon = {"left": 0, "top": 0, "width": root.winfo_screenwidth(), "height": root.winfo_screenheight()}
    ov = Overlay(root, cfg, mon, on_save=lambda: None)
    rng = np.random.default_rng(1)
    icon = lambda: rng.integers(0, 255, (48, 48, 3), dtype=np.uint8)  # noqa: E731
    maps = load_maps()
    ov.state["map"] = maps[0]
    ov.state["teammates"] = [PlayerRow(f"Player {i}", [PerkSlot(f"Perk {i}{j}" if j else None, icon())
                                                       for j in range(4)]) for i in range(1, 4)]
    ov.state["own_perks"] = [PerkSlot(f"Perk {j}", icon()) for j in range(4)]
    ov.state["hud"] = [([0.02, 0.36, 0.05, 0.075], "hooked"), ([0.02, 0.445, 0.05, 0.075], "dying")]
    ov.add_caption(Hit("Gun cocks", 0.9, "right"))
    for level in (1, 2, 3):
        cfg["panels"]["teammate_perks"]["detail"] = level
        cfg["panels"]["chaos_shuffle"]["detail"] = level
        ov.redraw()
        root.update()
    ov.toggle_edit()
    ov.redraw()
    ov.toggle_panel("clock")
    ov.toggle_all()
    ov.flash(True)
    ov.flash(False)
    root.update()
    items = len(ov.canvas.find_all())
    root.destroy()
    print(f"selftest ok ({items} canvas items)")


if __name__ == "__main__":
    main()
