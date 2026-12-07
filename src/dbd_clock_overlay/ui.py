"""The overlay window and the Shift+= menu.

One transparent, click-through, always-on-top window covers the monitor and every
panel is drawn on it. Opening the menu (Shift+= by default) makes the overlay
clickable like the Xbox Game Bar or Discord overlay: drag panels to move them,
scroll over a panel to resize it, lock them, pick colours and rebind hotkeys.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import tkinter as tk
from tkinter import colorchooser

from PIL import Image, ImageTk

from .maps import MapInfo, app_dir

KEY = "#ff00ff"  # this colour is made fully transparent
BG, BG2, FG, MUTED, ACCENT = "#1b1b1f", "#26262c", "#f2f2f2", "#a0a0a8", "#e23b3b"
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x8000000

PANEL_TITLES = {"clock": "Map Clock", "teammate_perks": "Teammate Perks", "chaos_shuffle": "Chaos Shuffle",
                "captions": "Sound Captions", "hud_assist": "HUD Assist", "flash_dimmer": "Flash Dimmer"}
MOVABLE = ("clock", "teammate_perks", "chaos_shuffle", "captions")


def _hwnd(win: tk.Misc) -> int:
    import ctypes

    return ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()


def set_click_through(win: tk.Misc, on: bool) -> None:
    if sys.platform != "win32":
        return
    import ctypes

    u = ctypes.windll.user32
    h = _hwnd(win)
    style = u.GetWindowLongW(h, GWL_EXSTYLE) | WS_EX_LAYERED | WS_EX_TOOLWINDOW
    style = (style | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE) if on else (style & ~WS_EX_TRANSPARENT & ~WS_EX_NOACTIVATE)
    u.SetWindowLongW(h, GWL_EXSTYLE, style)


def foreground_window() -> int | None:
    if sys.platform != "win32":
        return None
    import ctypes

    return ctypes.windll.user32.GetForegroundWindow()


def restore_foreground(hwnd: int | None) -> None:
    if sys.platform == "win32" and hwnd:
        import ctypes

        ctypes.windll.user32.SetForegroundWindow(hwnd)


def load_descriptions() -> dict[str, str]:
    """perk_library/descriptions.json: {"Perk Name": "short summary in your own words"}."""
    p = app_dir() / "perk_library" / "descriptions.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:  # noqa: BLE001
        return {}


def library_counts() -> dict[str, int]:
    lib = app_dir() / "perk_library"
    return {"perks": len(list(lib.glob("*.png"))) if lib.exists() else 0,
            "unknown": len(list((lib / "_unknown").glob("*.png"))) if (lib / "_unknown").exists() else 0}


class Overlay:
    PANELS = tuple(PANEL_TITLES)

    def __init__(self, root: tk.Tk, cfg: dict, monitor_rect: dict, actions: dict) -> None:
        """actions: callbacks from the app - save, enable(name, on), rebind(name), calibrate,
        quit, set_map(name or None), maps (list[MapInfo]), hotkey_label(name)."""
        self.root, self.cfg, self.actions = root, cfg, actions
        self.W, self.H = monitor_rect["width"], monitor_rect["height"]
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.geometry(f"{self.W}x{self.H}+{monitor_rect['left']}+{monitor_rect['top']}")
        root.configure(bg=KEY)
        if sys.platform == "win32":
            root.attributes("-transparentcolor", KEY)
        root.attributes("-alpha", float(cfg.get("opacity", 0.8)))
        self.canvas = tk.Canvas(root, width=self.W, height=self.H, bg=KEY, highlightthickness=0)
        self.canvas.pack()
        root.update_idletasks()
        set_click_through(root, True)

        self.dim = tk.Toplevel(root)
        self.dim.overrideredirect(True)
        self.dim.geometry(f"{self.W}x{self.H}+{monitor_rect['left']}+{monitor_rect['top']}")
        self.dim.configure(bg="black")
        self.dim.attributes("-topmost", True)
        self.dim.attributes("-alpha", cfg["panels"]["flash_dimmer"]["strength"])
        self.dim.update_idletasks()
        set_click_through(self.dim, True)
        self.dim.withdraw()

        self.all_visible = True
        self.menu_open = False
        self.menu_frame: tk.Frame | None = None
        self.menu_vars: dict[str, tk.Variable] = {}
        self._prev_fg: int | None = None
        self.state = {"map": None, "role": None, "teammates": [], "hud_rows": [], "own_perks": [], "hud": [],
                      "captions": [], "status": "", "status_t": 0.0}
        self.descriptions = load_descriptions()
        self._images: list[ImageTk.PhotoImage] = []
        self._drag: tuple[str, int, int] | None = None
        self._drag_origin = (0, 0)
        self._last_pos: dict[str, tuple[int, int]] = {}
        self._card_cache: dict[str, tuple] = {}
        self._clock_geo = None
        self.edit_callouts = False
        self._clock_variant: dict = {}      # map name -> which layout (Coal Tower / Coal Tower II ...)
        self._callout_drag: str | None = None
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self.canvas.bind("<MouseWheel>", self._wheel)
        root.bind("<Escape>", lambda e: self.close_menu())
        self._keep_on_top()
        self.redraw()

    # ---------- state ----------
    def pcfg(self, name: str) -> dict:
        return self.cfg["panels"][name]

    def scale(self, name: str) -> float:
        return float(self.pcfg(name).get("scale", 1.0))

    def shown(self, name: str) -> bool:
        p = self.pcfg(name)
        in_game = self.menu_open or self.state.get("game_front", True)    # hidden while you're in another app
        return in_game and (self.all_visible or self.menu_open) and p["enabled"] and p["visible"]

    def next_layout(self) -> None:
        """Maps with more than one version (Coal Tower I/II, Badham I-V): step to the next one."""
        from .render import callout_variants
        m = self.state.get("map")
        if not m or len(callout_variants(m.name)) < 2:
            return
        self._clock_variant[m.name] = (self._clock_variant.get(m.name, 0) + 1) % len(callout_variants(m.name))
        self._card_cache.pop("clock", None)
        self.redraw()

    def toggle_all(self) -> None:
        self.all_visible = not self.all_visible
        self.set_status("Overlay hidden" if not self.all_visible else "Overlay shown")

    def set_status(self, msg: str) -> None:
        self.state["status"], self.state["status_t"] = msg, time.time()
        self.redraw()
        self.root.after(5100, self.redraw)

    def flash(self, on: bool) -> None:
        if on and self.shown("flash_dimmer") and not self.menu_open:
            self.dim.deiconify()
            self.dim.attributes("-topmost", True)
            self.root.lift()
        else:
            self.dim.withdraw()

    def add_caption(self, hit) -> None:
        self.state["captions"].append((hit, time.time()))
        self.state["captions"] = self.state["captions"][-3:]
        self.redraw()
        self.root.after(int(self.pcfg("captions")["hold_seconds"] * 1000) + 50, self.redraw)

    def _keep_on_top(self) -> None:
        if not self.menu_open:
            self.root.attributes("-topmost", True)
        self.root.after(3000, self._keep_on_top)

    # ---------- menu ----------
    def toggle_menu(self) -> None:
        self.close_menu() if self.menu_open else self.open_menu()

    def open_menu(self) -> None:
        if self.menu_open:
            return
        self._prev_fg = foreground_window()
        self.menu_open = True
        self.dim.withdraw()
        set_click_through(self.root, False)
        self.root.attributes("-alpha", 1.0)  # menu solid and readable
        self._build_menu()
        self.redraw()
        self.root.focus_force()

    def close_menu(self) -> None:
        if not self.menu_open:
            return
        self.menu_open = False
        if self.menu_frame is not None:
            self.menu_frame.destroy()
            self.menu_frame = None
        set_click_through(self.root, True)
        self.root.attributes("-alpha", float(self.cfg.get("opacity", 0.8)))
        self.actions["save"]()
        self.redraw()
        restore_foreground(self._prev_fg)

    def _label(self, parent, text, size=10, bold=False, fg=FG, **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", BG), fg=fg,
                        font=("Segoe UI", size, "bold" if bold else "normal"), **kw)

    def _check(self, parent, var, cmd, bg=BG):
        return tk.Checkbutton(parent, variable=var, command=cmd, bg=bg, fg=FG, selectcolor=BG2,
                              activebackground=bg, activeforeground=FG, highlightthickness=0, bd=0)

    def _button(self, parent, text, cmd, accent=False):
        return tk.Button(parent, text=text, command=cmd, bg=ACCENT if accent else BG2, fg=FG,
                         activebackground="#3a3a42", activeforeground=FG, relief="flat",
                         font=("Segoe UI", 9, "bold" if accent else "normal"), padx=10, pady=3, bd=0)

    def _build_menu(self) -> None:
        from . import __version__

        f = tk.Frame(self.canvas, bg=BG, padx=18, pady=14, highlightthickness=1,
                     highlightbackground="#444450")
        self.menu_frame = f
        head = tk.Frame(f, bg=BG)
        head.grid(row=0, column=0, columnspan=8, sticky="we", pady=(0, 8))
        self._label(head, "DBD Overlay", 15, True).pack(side="left")
        self._label(head, f"  v{__version__}", 9, fg=MUTED).pack(side="left", pady=(6, 0))
        self._button(head, f"Close  ({self.actions['hotkey_label']('open_menu')})", self.close_menu,
                     accent=True).pack(side="right")
        self._label(f, "Drag a panel to move it · scroll over it to resize · lock to stop changes",
                    9, fg=MUTED).grid(row=1, column=0, columnspan=8, sticky="w", pady=(0, 10))

        cols = ["Panel", "On", "Show", "Lock", "Size", "Options"]
        for c, t in enumerate(cols):
            self._label(f, t, 9, True, fg=MUTED).grid(row=2, column=c, sticky="w", padx=6)
        r = 3
        self.menu_vars.clear()
        for name, title in PANEL_TITLES.items():
            p = self.pcfg(name)
            self._label(f, title, 10, True).grid(row=r, column=0, sticky="w", padx=6, pady=3)
            on = tk.BooleanVar(value=p["enabled"])
            self._check(f, on, lambda n=name, v=on: self._set_enabled(n, v.get())).grid(row=r, column=1)
            vis = tk.BooleanVar(value=p["visible"])
            self._check(f, vis, lambda n=name, v=vis: self._set(n, "visible", v.get())).grid(row=r, column=2)
            if name in MOVABLE:
                lock = tk.BooleanVar(value=p.get("locked", False))
                self._check(f, lock, lambda n=name, v=lock: self._set(n, "locked", v.get())).grid(row=r, column=3)
                size = tk.Scale(f, from_=50, to=200, orient="horizontal", length=120, showvalue=True,
                                bg=BG, fg=FG, troughcolor=BG2, highlightthickness=0, bd=0,
                                font=("Segoe UI", 7),
                                command=lambda v, n=name: self._set(n, "scale", int(v) / 100))
                size.set(int(self.scale(name) * 100))
                size.grid(row=r, column=4, padx=6)
                self.menu_vars[f"{name}.size"] = size  # type: ignore[assignment]
            opts = tk.Frame(f, bg=BG)
            opts.grid(row=r, column=5, sticky="w", padx=6)
            self._panel_options(opts, name)
            r += 1

        # colours
        self._label(f, "Colours", 11, True).grid(row=r, column=0, sticky="w", pady=(14, 4), padx=6)
        r += 1
        cf = tk.Frame(f, bg=BG)
        cf.grid(row=r, column=0, columnspan=8, sticky="w", padx=6)
        for key, text in (("hooked", "Hooked outline"), ("dying", "Down outline"), ("caged", "Caged outline"),
                          ("injured", "Injured outline"), ("caption", "Caption text"), ("accent", "Clock accent")):
            self._colour_button(cf, key, text).pack(side="left", padx=(0, 8))
        r += 1

        # hotkeys
        self._label(f, "Hotkeys", 11, True).grid(row=r, column=0, sticky="w", pady=(14, 4), padx=6)
        r += 1
        hf = tk.Frame(f, bg=BG)
        hf.grid(row=r, column=0, columnspan=8, sticky="w", padx=6)
        for key, text in (("open_menu", "Open this menu"), ("toggle_all", "Hide / show all panels"),
                          ("next_layout", "Next map layout (I / II…)")):
            row = tk.Frame(hf, bg=BG)
            row.pack(anchor="w", pady=2)
            self._label(row, f"{text}:", 10, width=22, anchor="w").pack(side="left")
            lab = self._label(row, self.actions["hotkey_label"](key), 10, True, fg="#ffd400", width=16, anchor="w")
            lab.pack(side="left")
            self._button(row, "Change", lambda k=key, l=lab: self._rebind(k, l)).pack(side="left", padx=6)
        self._label(hf, "TAB (reads the player list) is not a hotkey - the overlay only watches for it.",
                    8, fg=MUTED).pack(anchor="w", pady=(4, 0))
        r += 1

        # tools
        tf = tk.Frame(f, bg=BG)
        tf.grid(row=r, column=0, columnspan=8, sticky="we", pady=(16, 0), padx=6)
        self._label(tf, "Overlay opacity", 9, fg=MUTED).pack(side="left")
        op = tk.Scale(tf, from_=30, to=100, orient="horizontal", length=110, bg=BG, fg=FG, troughcolor=BG2,
                      highlightthickness=0, bd=0, font=("Segoe UI", 7),
                      command=lambda v: self.cfg.__setitem__("opacity", int(v) / 100))
        op.set(int(float(self.cfg.get("opacity", 0.8)) * 100))
        op.pack(side="left", padx=(4, 14))
        self._button(tf, "Save calibration screenshot", self.actions["calibrate"]).pack(side="left")
        self._button(tf, "Reset layout", self._reset_layout).pack(side="left", padx=8)
        self._button(tf, "Open data folder", lambda: os.startfile(str(app_dir())) if sys.platform == "win32"
                     else None).pack(side="left")
        self._button(tf, "Quit overlay", self.actions["quit"]).pack(side="right")
        r += 1
        self._label(f, "Free & open source · not affiliated with Behaviour Interactive · ko-fi.com/e30ame",
                    8, fg=MUTED).grid(row=r, column=0, columnspan=8, sticky="w", pady=(12, 0), padx=6)

        f.update_idletasks()
        self.canvas.create_window(self.W / 2, self.H / 2, window=f, anchor="center", tags=("menu",))

    def _panel_options(self, parent, name: str) -> None:
        p = self.pcfg(name)
        if name == "clock":
            values = ["Auto-detect"] + [m.name for m in self.actions["maps"]]
            var = tk.StringVar(value="Auto-detect" if self.cfg["map_detect"]["enabled"] or not self.state["map"]
                               else self.state["map"].name)
            om = tk.OptionMenu(parent, var, *values, command=lambda v: self.actions["set_map"](
                None if v == "Auto-detect" else v))
            om.configure(bg=BG2, fg=FG, activebackground="#3a3a42", highlightthickness=0, relief="flat",
                         font=("Segoe UI", 9), width=24)
            om["menu"].configure(bg=BG2, fg=FG)
            om.pack(side="left")
            ev = tk.BooleanVar(value=self.edit_callouts)

            def toggle_edit(v=ev):
                self.edit_callouts = v.get()
                self.redraw()
            self._check(parent, ev, toggle_edit).pack(side="left", padx=(8, 0))
            self._label(parent, "Edit callouts", 9).pack(side="left")
            self._button(parent, "Reset map", self._reset_callouts).pack(side="left", padx=(6, 0))
            self._button(parent, "Next layout (I / II…)", self.next_layout).pack(side="left", padx=(6, 0))
            for key, txt in (("hide_as_killer", "Hide when I'm killer"), ("show_numbers", "Tile grid")):
                v = tk.BooleanVar(value=p.get(key, True))
                self._check(parent, v, lambda k=key, vv=v: self._set(name, k, vv.get())).pack(side="left",
                                                                                              padx=(8, 0))
                self._label(parent, txt, 9).pack(side="left")
        if name in ("teammate_perks", "chaos_shuffle"):
            self._label(parent, "Detail", 9, fg=MUTED).pack(side="left")
            var = tk.IntVar(value=p["detail"])
            for lvl, txt in ((1, "Icons"), (2, "+ Names"), (3, "+ Summaries")):
                tk.Radiobutton(parent, text=txt, value=lvl, variable=var, bg=BG, fg=FG, selectcolor=BG2,
                               activebackground=BG, activeforeground=FG, font=("Segoe UI", 9),
                               command=lambda n=name, v=var: self._set(n, "detail", v.get())).pack(side="left")
        if name == "teammate_perks":
            for key, txt in (("attach_to_hud", "Next to HUD names"), ("show_my_perks", "Include mine")):
                v = tk.BooleanVar(value=p.get(key, False))
                self._check(parent, v, lambda k=key, vv=v: self._set(name, k, vv.get())).pack(side="left")
                self._label(parent, txt, 9).pack(side="left")
        if name == "flash_dimmer":
            self._label(parent, "Strength", 9, fg=MUTED).pack(side="left")
            s = tk.Scale(parent, from_=20, to=90, orient="horizontal", length=100, bg=BG, fg=FG,
                         troughcolor=BG2, highlightthickness=0, bd=0, font=("Segoe UI", 7),
                         command=lambda v: (self._set("flash_dimmer", "strength", int(v) / 100),
                                            self.dim.attributes("-alpha", int(v) / 100)))
            s.set(int(p["strength"] * 100))
            s.pack(side="left")
        if name == "captions":
            self._label(parent, "Clips go in sound_captions/", 8, fg=MUTED).pack(side="left")
        if name == "hud_assist":
            self._label(parent, "Hooked: automatic · others need examples", 8, fg=MUTED).pack(side="left")

    def _colour_button(self, parent, key: str, text: str):
        frame = tk.Frame(parent, bg=BG)
        sw = tk.Label(frame, bg=self.cfg["colours"][key], width=2)
        sw.pack(side="left")

        def pick():
            _, hexv = colorchooser.askcolor(color=self.cfg["colours"][key], parent=self.root, title=text)
            if hexv:
                self.cfg["colours"][key] = hexv
                sw.configure(bg=hexv)
                self.redraw()

        self._button(frame, text, pick).pack(side="left", padx=(4, 0))
        return frame

    def _rebind(self, key: str, lab: tk.Label) -> None:
        lab.configure(text="Press keys…", fg="#00c8ff")

        def done(text: str, ok: bool):
            lab.configure(text=text, fg="#ffd400" if ok else ACCENT)

        self.actions["rebind"](key, done)

    def _reset_callouts(self) -> None:
        m = self.state["map"]
        if not m:
            return self.set_status("No map selected")
        from .render import load_user_layouts, user_layouts_path
        import json as _json
        data = load_user_layouts()
        data.pop(m.name, None)
        user_layouts_path().write_text(_json.dumps(data, indent=1), encoding="utf-8")
        self._card_cache.pop("clock", None)
        self.set_status(f"{m.name}: callouts reset to default")

    def _set(self, name: str, key: str, value) -> None:
        self.pcfg(name)[key] = value
        if name == "clock":
            self._card_cache.pop("clock", None)
        self.redraw()

    def _set_enabled(self, name: str, on: bool) -> None:
        self.pcfg(name)["enabled"] = on
        self.actions["enable"](name, on)
        self.redraw()

    def _reset_layout(self) -> None:
        for name in MOVABLE:
            p = self.pcfg(name)
            p["x"], p["y"], p["scale"] = None, (20 if name == "clock" else None), 1.0
            w = self.menu_vars.get(f"{name}.size")
            if w is not None:
                w.set(100)  # type: ignore[attr-defined]
        self.redraw()

    # ---------- drawing ----------
    def redraw(self) -> None:
        c = self.canvas
        c.delete("panel")
        c.delete("deco")
        self._images.clear()
        if self.menu_open:
            c.create_rectangle(0, 0, self.W, self.H, fill="#000000", stipple="gray50", outline="",
                               tags=("deco",))
        if self.shown("clock"):
            self._clock()
        if self.shown("teammate_perks"):
            self._teammates()
        if self.shown("chaos_shuffle"):
            self._own_perks()
        if self.shown("hud_assist"):
            self._hud()
        if self.shown("captions"):
            self._captions()
        msg = self.state["status"]
        if msg and time.time() - self.state["status_t"] < 5:
            c.create_rectangle(self.W / 2 - 360, 14, self.W / 2 + 360, 46, fill="#000000", stipple="gray75",
                               outline="", tags=("deco",))
            c.create_text(self.W / 2, 30, text=msg, fill="#ffffff", font=("Segoe UI", 11, "bold"), tags=("deco",))
        c.tag_raise("menu")

    def _tag(self, name: str) -> tuple[str, str]:
        return ("panel", f"panel:{name}")

    def _pos(self, name: str, default_xy: tuple[float, float]) -> tuple[int, int]:
        p = self.pcfg(name)
        x = p.get("x") if p.get("x") is not None else default_xy[0]
        y = p.get("y") if p.get("y") is not None else default_xy[1]
        self._last_pos[name] = (int(x), int(y))
        return int(x), int(y)

    def _frame(self, name: str, x0, y0, x1, y1, bg=True) -> None:
        tag = self._tag(name)
        if bg:
            self.canvas.create_rectangle(x0, y0, x1, y1, fill=self.cfg["colours"]["panel_bg"], outline="#333333",
                                         width=1, stipple="gray75", tags=tag)
        if self.menu_open and name in MOVABLE:
            locked = self.pcfg(name).get("locked")
            colour = "#888888" if locked else "#00c8ff"
            self.canvas.create_rectangle(x0 - 3, y0 - 3, x1 + 3, y1 + 3, outline=colour, width=2, dash=(5, 3),
                                         tags=tag)
            self.canvas.create_text(x0, y0 - 14, anchor="w", fill=colour, font=("Segoe UI", 9, "bold"),
                                    text=PANEL_TITLES[name] + ("  🔒" if locked else "  ✥ drag · scroll to resize"),
                                    tags=tag)

    def _clock(self) -> None:
        name = "clock"
        p = self.pcfg(name)
        if p.get("hide_as_killer", True) and self.state.get("role") == "killer" and not self.menu_open:
            return
        s = int(p["size"] * self.scale(name))
        m: MapInfo | None = self.state["map"]
        from .render import callout_key
        variant = self._clock_variant.get(m.name if m else None, 0)
        new_style = callout_key(m.name if m else None, variant) is not None
        key = (m.name if m else None, s, p.get("show_numbers", True), self.cfg["colours"]["accent"],
               tuple(sorted((m.callouts if m else {}).items())), variant)
        if self._card_cache.get(name, (None,))[0] != key:
            from .render import render_callout_map, render_map, to_keyed
            if new_style:
                img = render_callout_map(m.name, s, variant=variant)
            else:
                hexc = self.cfg["colours"]["accent"].lstrip("#")
                accent = tuple(int(hexc[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
                img = render_map(m.name if m else None, m.realm if m else "", m.callouts if m else {}, s,
                                 show_numbers=p.get("show_numbers", True), accent=accent)
            self._card_cache[name] = (key, ImageTk.PhotoImage(to_keyed(img)), img.size)
        _, photo, (w, h) = self._card_cache[name]
        x, y = self._pos(name, (self.W - w - 20, 20))
        self.canvas.create_image(x, y, image=photo, anchor="nw", tags=self._tag(name))
        self._frame(name, x, y, x + w, y + h, bg=False)
        from .render import map_geometry
        self._clock_geo = (x, y, w, h, m.name if m else None, map_geometry(m.name if m else None, s))
        if self.menu_open and self.edit_callouts:
            self.canvas.create_text(x + w / 2, y + h + 12, text="Drag a number, S/M or Top/Bot Mid onto a tile",
                                    fill="#ffd400", font=("Segoe UI", 9, "bold"), tags=self._tag(name))

    def _icon(self, rgb, size: int):
        img = ImageTk.PhotoImage(Image.fromarray(rgb).resize((size, size)))
        self._images.append(img)
        return img

    def _perk_list(self, name: str, rows: list[tuple[str | None, list]], title: str,
                   default_xy: tuple[float, float]) -> None:
        """Panel layout: one row per player, icons (+ names, + summaries)."""
        c, col, p = self.canvas, self.cfg["colours"], self.pcfg(name)
        sc = self.scale(name)
        detail, isz = p["detail"], int(p["icon_size"] * sc)
        x, y = self._pos(name, default_xy)
        tag = self._tag(name)
        fs = max(7, int(9 * sc))
        if not rows:
            if self.menu_open:
                self._frame(name, x, y, x + int(260 * sc), y + int(40 * sc))
                c.create_text(x + 8, y + 20 * sc, text=f"{title} - waiting for data", anchor="w",
                              fill=col["text"], font=("Segoe UI", fs), tags=tag)
            return
        name_w = int(110 * sc) if any(r[0] for r in rows) else 0
        if detail == 1:
            col_w, row_h = isz + 6, isz + 10
        elif detail == 2:
            col_w, row_h = isz + int(120 * sc), isz + 10
        else:
            col_w, row_h = int(380 * sc), (isz + int(30 * sc))
        if detail < 3:
            width = name_w + col_w * max(len(r[1]) for r in rows) + 16
            heights = [row_h for _ in rows]
        else:
            width = name_w + col_w + 16
            heights = [max(1, len(r[1])) * row_h + 6 for r in rows]
        self._frame(name, x, y, x + width, y + sum(heights) + int(26 * sc))
        c.create_text(x + 8, y + 12 * sc, text=title, anchor="w", fill=col["ring"],
                      font=("Segoe UI", max(7, int(8 * sc)), "bold"), tags=tag)
        yy = y + int(26 * sc)
        for (player, perks), h in zip(rows, heights):
            if player:
                c.create_text(x + 8, yy + isz / 2, text=player, anchor="w", fill=col["text"],
                              font=("Segoe UI", fs, "bold"), width=name_w - 10, tags=tag)
            for i, slot in enumerate(perks):
                px, py = ((x + name_w + 8, yy + i * row_h) if detail >= 3 else (x + name_w + 8 + i * col_w, yy))
                if slot.icon is not None:
                    c.create_image(px, py, image=self._icon(slot.icon, isz), anchor="nw", tags=tag)
                if detail >= 2:
                    c.create_text(px + isz + 6, py + (fs + 2 if detail >= 3 else isz / 2), anchor="w",
                                  text=slot.name or "Unknown perk", fill=col["text"] if slot.name else "#999999",
                                  font=("Segoe UI", fs, "bold"), width=col_w - isz - 12, tags=tag)
                if detail >= 3:
                    desc = self.descriptions.get(slot.name or "", "No summary yet")
                    c.create_text(px + isz + 6, py + fs * 2 + 6, text=desc, anchor="nw", fill="#cfcfcf",
                                  font=("Segoe UI", max(6, fs - 1)), width=col_w - isz - 12, tags=tag)
            yy += h

    def _teammates(self) -> None:
        name, p = "teammate_perks", self.pcfg("teammate_perks")
        rows = [r for r in self.state["teammates"] if p.get("show_my_perks") or not r.is_you]
        hud_rows = self.state["hud_rows"]
        if p.get("attach_to_hud") and hud_rows and p["detail"] < 3:
            return self._teammates_on_hud(hud_rows)
        self._perk_list(name, [(r.name, r.perks) for r in rows], "TEAM PERKS",
                        (20, int(self.H * 0.12)))

    def _teammates_on_hud(self, hud_rows) -> None:
        """Rounded perk strips drawn beside each survivor's name in the in-match HUD."""
        from .render import render_perk_strip, to_keyed

        name = "teammate_perks"
        p, sc = self.pcfg(name), self.scale(name)
        isz = int(p["icon_size"] * sc)
        spec = self.cfg["regions"]["hud_portraits"]
        step = spec["row_step"] * self.H
        centre0 = (spec["first"][1] + spec["first"][3] / 2) * self.H
        # level with the middle of the hook-stage marks beside each status icon (measured at 1080p:
        # 9 px above the portrait centre), starting just right of those marks
        x, y = self._pos(name, (self.W * 0.128, centre0 + step - self.H * 0.0085))
        tag = self._tag(name)
        drawn = False
        for idx, row in enumerate(hud_rows):
            if idx == 0 or row is None:
                continue
            strip = render_perk_strip([s.icon for s in row.perks], [s.name for s in row.perks],
                                      p["detail"], isz)
            photo = ImageTk.PhotoImage(to_keyed(strip))
            self._images.append(photo)
            yy = y + (idx - 1) * step - strip.height / 2
            self.canvas.create_image(x, yy, image=photo, anchor="nw", tags=tag)
            self._frame(name, x, yy, x + strip.width, yy + strip.height, bg=False)
            drawn = True
        if not drawn and self.menu_open:
            self._frame(name, x, y - isz / 2, x + 4 * (isz + 6), y + isz / 2)

    def _own_perks(self) -> None:
        perks = self.state["own_perks"]
        self._perk_list("chaos_shuffle", [(None, perks)] if perks else [], "CHAOS SHUFFLE - YOUR PERKS",
                        (self.W - 520, int(self.H * 0.38)))

    def _hud(self) -> None:
        col, p = self.cfg["colours"], self.pcfg("hud_assist")
        labels = {"hooked": "HOOKED", "dying": "DOWN", "caged": "CAGED", "injured": "INJURED"}
        for box, state in self.state["hud"]:
            if state not in labels:
                continue
            colour = col.get(state, "#ffd400")
            l, t, w, h = box
            x0, y0, x1, y1 = l * self.W, t * self.H, (l + w) * self.W, (t + h) * self.H
            self.canvas.create_oval(x0, y0, x1, y1, outline=colour, width=p["outline_width"], tags=("panel",))
            self.canvas.create_text(x0 + (x1 - x0) / 2, y1 + 10, text=labels[state], fill=colour,
                                    font=("Segoe UI", 12, "bold"), tags=("panel",))

    def _captions(self) -> None:
        name, p, col = "captions", self.pcfg("captions"), self.cfg["colours"]
        sc = self.scale(name)
        fs = max(8, int(p["font_size"] * sc))
        now = time.time()
        live = [(h, t) for h, t in self.state["captions"] if now - t < p["hold_seconds"]]
        self.state["captions"] = live
        cx, y = self._pos(name, (self.W / 2, self.H - 220))
        tag = self._tag(name)
        half = int(280 * sc)
        if self.menu_open:
            self._frame(name, cx - half, y - fs * 3, cx + half, y + fs, bg=False)
            if not live:
                self.canvas.create_text(cx, y - fs, text="[ SOUND CAPTIONS APPEAR HERE ]", fill=col["caption"],
                                        font=("Segoe UI", fs, "bold"), tags=tag)
        for i, (hit, _) in enumerate(reversed(live)):
            left = "◀  " if hit.direction == "left" else ""
            right = "  ▶" if hit.direction == "right" else ""
            yy = y - i * (fs + 16)
            self.canvas.create_rectangle(cx - half, yy - fs, cx + half, yy + fs, fill="#000000", outline="",
                                         stipple="gray50", tags=tag)
            self.canvas.create_text(cx, yy, text=f"{left}[{hit.caption.upper()}]{right}", fill=col["caption"],
                                    font=("Segoe UI", fs, "bold"), tags=tag)

    # ---------- moving & resizing (menu open only) ----------
    def _panel_at(self, x, y) -> str | None:
        for item in reversed(self.canvas.find_overlapping(x - 2, y - 2, x + 2, y + 2)):
            for t in self.canvas.gettags(item):
                if t.startswith("panel:"):
                    n = t.split(":", 1)[1]
                    if n in MOVABLE and not self.pcfg(n).get("locked"):
                        return n
        return None

    def _tile_at(self, ex, ey):
        if not self._clock_geo or not self._clock_geo[5]:
            return None
        x, y, w, h, name, g = self._clock_geo
        if not (x <= ex <= x + w and y <= ey <= y + h):
            return None
        return name, g, (ex - x - g["ox"]) / g["tile"], (ey - y - g["oy"]) / g["tile"]

    def _drag_start(self, e) -> None:
        if self.menu_open and self.edit_callouts:
            hit = self._tile_at(e.x, e.y)
            if hit:
                from .render import layout_for
                name, g, tx, ty = hit
                lay = layout_for(name) or {}
                best = min(lay.items(), key=lambda kv: (kv[1][0] - tx) ** 2 + (kv[1][1] - ty) ** 2, default=None)
                if best and (best[1][0] - tx) ** 2 + (best[1][1] - ty) ** 2 < 1.6 ** 2:
                    self._callout_drag = best[0]
                    self.set_status(f"Moving {best[0].replace('_', ' ').upper()} - release on a tile")
                return
        if self.menu_open:
            name = self._panel_at(e.x, e.y)
            if name:
                self._drag = (name, e.x, e.y)
                self._drag_origin = (e.x, e.y)

    def _drag_move(self, e) -> None:
        if not self._drag:
            return
        name, lx, ly = self._drag
        self.canvas.move(f"panel:{name}", e.x - lx, e.y - ly)
        self._drag = (name, e.x, e.y)

    def _drag_end(self, e) -> None:
        if self._callout_drag:
            key, self._callout_drag = self._callout_drag, None
            hit = self._tile_at(e.x, e.y)
            if hit:
                from .render import load_user_layouts, save_user_layout
                name, g, tx, ty = hit
                c, r = int(tx), int(ty)
                if 0 <= r < g["rows"] and 0 <= c < g["cols"] and g["grid"][r][c] == "#":
                    lay = load_user_layouts().get(name, {})
                    lay[key] = [(c // 2) * 2 + 1.0, (r // 2) * 2 + 1.0]
                    save_user_layout(name, lay)
                    self._card_cache.pop("clock", None)
                    self.set_status(f"{key.replace('_', ' ').upper()} saved for {name}")
                else:
                    self.set_status("That spot is outside the map - try again")
            self.redraw()
            return
        if not self._drag:
            return
        name = self._drag[0]
        dx, dy = e.x - self._drag_origin[0], e.y - self._drag_origin[1]
        if name in self._last_pos:
            x, y = self._last_pos[name]
            self.pcfg(name)["x"], self.pcfg(name)["y"] = int(x + dx), int(y + dy)
        self._drag = None
        self.redraw()

    def _wheel(self, e) -> None:
        if not self.menu_open:
            return
        name = self._panel_at(e.x, e.y)
        if not name:
            return
        new = min(2.0, max(0.5, round(self.scale(name) + (0.1 if e.delta > 0 else -0.1), 2)))
        self.pcfg(name)["scale"] = new
        w = self.menu_vars.get(f"{name}.size")
        if w is not None:
            w.set(int(new * 100))  # type: ignore[attr-defined]
        self.redraw()
