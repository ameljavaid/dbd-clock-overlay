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
    ap.add_argument("--selftest", action="store_true", help="draw every panel and the menu, then exit")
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

    from . import workers as w
    from .hotkeys import HotkeyEngine, is_safe, label, parse, to_names
    from .ui import Overlay, library_counts

    engine = HotkeyEngine()
    running: dict[str, w.Worker] = {}
    panels = cfg["panels"]

    def start(kind: str) -> None:
        if kind in running and running[kind].is_alive():
            return
        factory = {
            "map": lambda: w.MapWorker(events, cfg, maps),
            "tab": lambda: w.TabWorker(events, cfg, maps),
            "hud": lambda: w.HudWorker(events, cfg),
            "flash": lambda: w.FlashWorker(events, cfg),
            "captions": lambda: w.CaptionWorker(events, cfg),
        }[kind]
        running[kind] = factory()
        running[kind].start()

    def stop(kind: str) -> None:
        wk = running.pop(kind, None)
        if wk:
            wk.stop()

    def needs() -> set[str]:
        n = set()
        if panels["clock"]["enabled"] and cfg["map_detect"]["enabled"] and not args.demo:
            n.add("map")
        if panels["teammate_perks"]["enabled"] or panels["chaos_shuffle"]["enabled"] or panels["clock"]["enabled"]:
            n.add("tab")
        if panels["hud_assist"]["enabled"]:
            n.add("hud")
        if panels["flash_dimmer"]["enabled"]:
            n.add("flash")
        if panels["captions"]["enabled"]:
            n.add("captions")
        return n

    def sync_workers() -> None:
        want = needs()
        for k in list(running):
            if k not in want:
                stop(k)
        for k in want:
            start(k)
        tab = running.get("tab")
        engine.on_tab = tab.trigger.set if tab else None

    def set_map(name: str | None) -> None:
        if name is None:
            cfg["map_detect"]["enabled"] = True
            overlay.set_status("Map: auto-detect")
        else:
            cfg["map_detect"]["enabled"] = False
            overlay.state["map"] = next((m for m in maps if m.name == name), None)
            overlay.set_status(f"Map set to {name} (auto-detect off)")
        sync_workers()
        overlay.redraw()

    def calibrate() -> None:
        def go():
            try:
                out = w.save_calibration(cfg)
                events.put(("status", f"Calibration screenshot saved to {out}"))
            except Exception as e:  # noqa: BLE001
                events.put(("status", f"Calibration failed: {e}"))
        was_open = overlay.menu_open
        overlay.close_menu()  # capture the game, not the menu
        root.after(600, lambda: (go(), overlay.open_menu() if was_open else None))

    def rebind(key: str, done) -> None:
        def got(combo):
            def apply():
                if not is_safe(combo):
                    done(f"{label(combo)} - add Shift/Ctrl/Alt", False)
                    return
                cfg["hotkeys"][key] = to_names(combo)
                bind_hotkeys()
                save_config(cfg)
                done(label(combo), True)
            events.put(("call", apply))
        engine.capture_next(got)

    def hotkey_label(key: str) -> str:
        try:
            return label(parse(cfg["hotkeys"][key]))
        except Exception:  # noqa: BLE001
            return "not set"

    overlay = Overlay(root, cfg, mon, actions={
        "save": lambda: save_config(cfg),
        "enable": lambda name, on: sync_workers(),
        "rebind": rebind,
        "calibrate": calibrate,
        "quit": root.destroy,
        "set_map": set_map,
        "maps": maps,
        "hotkey_label": hotkey_label,
    })

    def bind_hotkeys() -> None:
        engine.bindings.clear()
        for key, fn in (("open_menu", overlay.toggle_menu), ("toggle_all", overlay.toggle_all),
                        ("next_layout", overlay.next_layout)):
            try:
                engine.bind(key, parse(cfg["hotkeys"][key]), lambda f=fn: events.put(("call", f)))
            except Exception:  # noqa: BLE001
                pass

    bind_hotkeys()
    try:
        engine.start_listener()
    except Exception as e:  # noqa: BLE001
        overlay.set_status(f"Keyboard listener unavailable: {e}")

    if args.demo:
        overlay.state["map"] = match_map(args.demo, maps)
    sync_workers()
    if panels["teammate_perks"]["enabled"] and library_counts()["perks"] == 0:
        overlay.set_status(f"Ready · {hotkey_label('open_menu')} opens the menu · TAB in a match reads perks")
    else:
        overlay.set_status(f"Ready · {hotkey_label('open_menu')} opens the menu")

    def new_game() -> None:
        """Match over (or a new loading screen): forget this match's perks so the next TAB reads fresh."""
        overlay.state.update(teammates=[], hud_rows=[], own_perks=[], hud=[], role=None, hud_final=False)
        if "tab" in running:
            running["tab"].locked = False

    def watch_focus() -> None:
        """Hide everything while another app is in front; show it again (same map, same perks) on return."""
        from .sources import game_in_front
        front = bool(args.demo) or game_in_front()
        if front != overlay.state.get("game_front", True):
            overlay.state["game_front"] = front
            overlay.redraw()
        root.after(400, watch_focus)

    root.after(400, watch_focus)

    def pump() -> None:
        try:
            while True:
                kind, val = events.get_nowait()
                if kind in ("map", "map_tab"):
                    if cfg["map_detect"]["enabled"] or kind == "map_tab":
                        new_match = overlay.state["map"] is None or overlay.state["map"].name != val.name
                        overlay.state["map"] = val
                        if new_match and kind == "map":  # loading screen of a new match: old perks are stale
                            new_game()
                        overlay.redraw()
                elif kind == "role":
                    if overlay.state.get("role") is None:
                        overlay.state["role"] = val
                        overlay.redraw()
                elif kind == "match_end":
                    new_game()
                    overlay.state["map"] = None
                    overlay.redraw()
                elif kind in ("teammates", "own_perks"):
                    if not overlay.state.get(kind):      # read once per match, then left alone
                        overlay.state[kind] = val
                        if kind == "teammates" and val and "tab" in running:
                            running["tab"].locked = True
                        overlay.redraw()
                elif kind == "hud_rows":
                    if not overlay.state.get("hud_final"):
                        overlay.state["hud_rows"] = val
                        overlay.redraw()
                elif kind == "hud_rows_final":
                    if not overlay.state.get("hud_final"):
                        overlay.state.update(hud_rows=val, hud_final=True)
                        overlay.redraw()
                elif kind == "hud":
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

    root.after(50, pump)
    root.mainloop()
    for k in list(running):
        stop(k)
    save_config(cfg)


def selftest() -> None:
    """Draw every panel (all detail levels, list and HUD layouts) and the menu, then exit."""
    import copy

    import numpy as np

    from .audio_match import Hit
    from .config import DEFAULTS
    from .hotkeys import HotkeyEngine, parse
    from .ui import Overlay
    from .workers import PerkSlot, PlayerRow

    cfg = copy.deepcopy(DEFAULTS)
    for p in cfg["panels"].values():
        p["enabled"] = True
    root = tk.Tk()
    mon = {"left": 0, "top": 0, "width": root.winfo_screenwidth(), "height": root.winfo_screenheight()}
    maps = load_maps()
    ov = Overlay(root, cfg, mon, actions={"save": lambda: None, "enable": lambda n, o: None,
                                          "rebind": lambda k, d: d("Shift + =", True), "calibrate": lambda: None,
                                          "quit": lambda: None, "set_map": lambda n: None, "maps": maps,
                                          "hotkey_label": lambda k: "Shift + ="})
    rng = np.random.default_rng(1)
    icon = lambda: rng.integers(0, 255, (54, 52, 3), dtype=np.uint8)  # noqa: E731
    rows = [PlayerRow(f"Player {i}", [PerkSlot(f"Perk {i}{j}" if j else None, icon()) for j in range(4)],
                      is_you=(i == 0)) for i in range(4)]
    ov.state.update(map=maps[0], teammates=rows, own_perks=rows[0].perks,
                    hud_rows=[None, rows[2], rows[1], rows[3]],
                    hud=[([0.0427, 0.4611, 0.0469, 0.0833], "hooked"), ([0.0427, 0.5426, 0.0469, 0.0833], "dying")])
    ov.add_caption(Hit("Gun cocks", 0.9, "right"))
    for attach in (True, False):
        cfg["panels"]["teammate_perks"]["attach_to_hud"] = attach
        for level in (1, 2, 3):
            cfg["panels"]["teammate_perks"]["detail"] = level
            cfg["panels"]["chaos_shuffle"]["detail"] = level
            ov.redraw()
            root.update()
    ov.open_menu()
    root.update()
    ov._set("clock", "scale", 1.5)
    ov._set("clock", "locked", True)
    ov._reset_layout()
    ov.close_menu()
    ov.toggle_all()
    ov.flash(True)
    ov.flash(False)
    root.update()
    e = HotkeyEngine()
    hits = []
    e.bind("open_menu", parse(["shift", "="]), lambda: hits.append(1))
    e.down(0xA0), e.down(0xBB), e.up(0xBB), e.up(0xA0)
    assert hits == [1], hits
    items = len(ov.canvas.find_all())
    root.destroy()
    print(f"selftest ok ({items} canvas items)")


if __name__ == "__main__":
    main()
