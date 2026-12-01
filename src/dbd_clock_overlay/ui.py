"""The overlay: one transparent, click-through, always-on-top window covering the monitor.

Panels are drawn onto a single canvas, like the Xbox Game Bar: show/hide each one,
toggle them all, and drag them around in edit mode (Ctrl+F7).
"""
from __future__ import annotations

import json
import math
import sys
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageTk

from .maps import MapInfo, app_dir

KEY = "#ff00ff"  # this colour is made fully transparent
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x8000000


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


def load_descriptions() -> dict[str, str]:
    """perk_library/descriptions.json: {"Perk Name": "short summary in your own words"}."""
    p = app_dir() / "perk_library" / "descriptions.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:  # noqa: BLE001
        return {}


class Overlay:
    PANELS = ("clock", "teammate_perks", "chaos_shuffle", "hud_assist", "captions", "flash_dimmer")

    def __init__(self, root: tk.Tk, cfg: dict, monitor_rect: dict, on_save) -> None:
        self.root, self.cfg, self.on_save = root, cfg, on_save
        self.W, self.H = monitor_rect["width"], monitor_rect["height"]
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.geometry(f"{self.W}x{self.H}+{monitor_rect['left']}+{monitor_rect['top']}")
        root.configure(bg=KEY)
        if sys.platform == "win32":
            root.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(root, width=self.W, height=self.H, bg=KEY, highlightthickness=0)
        self.canvas.pack()
        root.update_idletasks()
        set_click_through(root, True)

        # flash dimmer: a separate semi-transparent black window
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
        self.edit = False
        self.state = {"map": None, "teammates": [], "own_perks": [], "hud": [], "captions": [],
                      "status": "", "status_t": 0.0}
        self.descriptions = load_descriptions()
        self._images: list[ImageTk.PhotoImage] = []
        self._drag: tuple[str, int, int] | None = None
        self._drag_origin = (0, 0)
        self._last_pos: dict[str, tuple[int, int]] = {}
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self._keep_on_top()
        self.redraw()

    # ---------- state ----------
    def pcfg(self, name: str) -> dict:
        return self.cfg["panels"][name]

    def shown(self, name: str) -> bool:
        p = self.pcfg(name)
        return self.all_visible and p["enabled"] and p["visible"]

    def toggle_all(self) -> None:
        self.all_visible = not self.all_visible
        self.redraw()

    def toggle_panel(self, name: str) -> None:
        p = self.pcfg(name)
        if not p["enabled"]:
            self.set_status(f"{name.replace('_', ' ').title()} is switched off in config.json")
            return
        p["visible"] = not p["visible"]
        self.redraw()

    def toggle_edit(self) -> None:
        self.edit = not self.edit
        set_click_through(self.root, not self.edit)
        if not self.edit:
            self.on_save()
        self.set_status("EDIT MODE: drag panels, Ctrl+F7 to finish" if self.edit else "Layout saved")

    def set_status(self, msg: str) -> None:
        self.state["status"], self.state["status_t"] = msg, time.time()
        self.redraw()
        self.root.after(5000, self.redraw)

    def flash(self, on: bool) -> None:
        if on and self.shown("flash_dimmer"):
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
        self.root.attributes("-topmost", True)
        self.root.after(3000, self._keep_on_top)

    # ---------- drawing ----------
    def redraw(self) -> None:
        c = self.canvas
        c.delete("all")
        self._images.clear()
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
            c.create_text(self.W / 2, 30, text=msg, fill="#ffffff", font=("Segoe UI", 12, "bold"))
        if self.edit:
            c.create_rectangle(2, 2, self.W - 2, self.H - 2, outline="#00c8ff", width=3)

    def _pos(self, name: str, default_xy: tuple[int, int]) -> tuple[int, int]:
        p = self.pcfg(name)
        x = p.get("x") if p.get("x") is not None else default_xy[0]
        y = p.get("y") if p.get("y") is not None else default_xy[1]
        self._last_pos[name] = (int(x), int(y))
        return int(x), int(y)

    def _frame(self, name: str, x0, y0, x1, y1) -> None:
        col = self.cfg["colours"]
        self.canvas.create_rectangle(x0, y0, x1, y1, fill=col["panel_bg"], outline="#333333",
                                     width=1, stipple="gray75", tags=(f"panel:{name}",))
        if self.edit:
            self.canvas.create_rectangle(x0, y0, x1, y1, outline="#00c8ff", width=2, dash=(4, 3),
                                         tags=(f"panel:{name}",))
            self.canvas.create_text(x0 + 4, y0 - 8, text=name, anchor="w", fill="#00c8ff",
                                    font=("Segoe UI", 9, "bold"), tags=(f"panel:{name}",))

    def _clock(self) -> None:
        c, col, p = self.canvas, self.cfg["colours"], self.pcfg("clock")
        s = p["size"]
        x, y = self._pos("clock", (self.W - s - 20, 20))
        m: MapInfo | None = self.state["map"]
        self._frame("clock", x, y, x + s, y + s + 40)
        tag = ("panel:clock",)
        c.create_text(x + s / 2, y + 14, text=m.name if m else "Waiting for map…", fill=col["text"],
                      font=("Segoe UI", 11, "bold"), width=s - 10, tags=tag)
        if m:
            c.create_text(x + s / 2, y + 32, text=m.realm, fill=col["ring"], font=("Segoe UI", 8), tags=tag)
        cx, cy, r = x + s / 2, y + 40 + s / 2, s / 2 - 16
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=col["ring"], width=3, tags=tag)
        c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=col["accent"], outline="", tags=tag)
        callouts = m.callouts if m else {}
        for hour in range(1, 13):
            a = math.radians(hour * 30 - 90)
            major = hour % 3 == 0
            c.create_line(cx + math.cos(a) * (r - 9), cy + math.sin(a) * (r - 9),
                          cx + math.cos(a) * r, cy + math.sin(a) * r, fill=col["ring"],
                          width=3 if major else 1, tags=tag)
            c.create_text(cx + math.cos(a) * (r - 21), cy + math.sin(a) * (r - 21), text=str(hour),
                          fill=col["text"], font=("Segoe UI", 10 if major else 8, "bold" if major else "normal"),
                          tags=tag)
            label = callouts.get(str(hour))
            if label:
                c.create_text(cx + math.cos(a) * (r - 46), cy + math.sin(a) * (r - 46), text=label,
                              fill=col["accent"], font=("Segoe UI", 8, "bold"), width=64, tags=tag)

    def _icon(self, rgb, size: int):
        img = ImageTk.PhotoImage(Image.fromarray(rgb).resize((size, size)))
        self._images.append(img)
        return img

    def _perk_rows(self, name: str, rows: list[tuple[str | None, list]], title: str) -> None:
        """rows: [(player name or None, [PerkSlot, ...])]"""
        c, col, p = self.canvas, self.cfg["colours"], self.pcfg(name)
        detail, isz = p["detail"], p["icon_size"]
        x, y = self._pos(name, (self.W - 460, self.H - 330) if name == "chaos_shuffle" else (20, 260))
        tag = (f"panel:{name}",)
        if not rows:
            if self.edit:
                self._frame(name, x, y, x + 260, y + 40)
                c.create_text(x + 8, y + 20, text=f"{title} (no data yet)", anchor="w",
                              fill=col["text"], font=("Segoe UI", 10), tags=tag)
            return
        col_w = isz + (130 if detail >= 2 else 6)
        width = 110 + col_w * max(len(r[1]) for r in rows) if detail < 3 else 110 + 2 * col_w + 260
        spacing = p.get("row_spacing", isz + 30)
        heights = []
        for _, perks in rows:
            if detail >= 3:
                heights.append(max(spacing, len(perks) * (isz + 34) + 8))
            else:
                heights.append(spacing)
        self._frame(name, x, y, x + width, y + sum(heights) + 26)
        c.create_text(x + 8, y + 12, text=title, anchor="w", fill=col["ring"],
                      font=("Segoe UI", 9, "bold"), tags=tag)
        yy = y + 26
        for (player, perks), h in zip(rows, heights):
            if player:
                c.create_text(x + 8, yy + isz / 2, text=player, anchor="w", fill=col["text"],
                              font=("Segoe UI", 10, "bold"), width=96, tags=tag)
            for i, slot in enumerate(perks):
                if detail >= 3:
                    px, py = x + 110, yy + i * (isz + 34)
                else:
                    px, py = x + 110 + i * col_w, yy
                if slot.icon is not None:
                    c.create_image(px, py, image=self._icon(slot.icon, isz), anchor="nw", tags=tag)
                if detail >= 2:
                    c.create_text(px + isz + 6, py + (10 if detail >= 3 else isz / 2),
                                  text=slot.name or "Unknown perk", anchor="w",
                                  fill=col["text"] if slot.name else "#999999",
                                  font=("Segoe UI", 9, "bold"), width=124 if detail < 3 else 360, tags=tag)
                if detail >= 3:
                    desc = self.descriptions.get(slot.name or "", "No summary yet - add one in descriptions.json")
                    c.create_text(px + isz + 6, py + 26, text=desc, anchor="nw", fill="#cfcfcf",
                                  font=("Segoe UI", 8), width=360, tags=tag)
            yy += h

    def _teammates(self) -> None:
        rows = [(r.name, r.perks) for r in self.state["teammates"]]
        self._perk_rows("teammate_perks", rows, "TEAM PERKS  (TAB to read)")

    def _own_perks(self) -> None:
        perks = self.state["own_perks"]
        self._perk_rows("chaos_shuffle", [(None, perks)] if perks else [], "CHAOS SHUFFLE - YOUR PERKS")

    def _hud(self) -> None:
        col, p = self.cfg["colours"], self.pcfg("hud_assist")
        labels = {"hooked": ("HOOKED", col["hooked"]), "dying": ("DOWN", col["dying"]),
                  "caged": ("CAGED", col["hooked"]), "injured": ("INJURED", "#ff8c00")}
        for box, state in self.state["hud"]:
            if state not in labels:
                continue
            text, colour = labels[state]
            l, t, w, h = box
            x0, y0, x1, y1 = l * self.W, t * self.H, (l + w) * self.W, (t + h) * self.H
            self.canvas.create_rectangle(x0, y0, x1, y1, outline=colour, width=p["outline_width"])
            self.canvas.create_text(x1 + 8, (y0 + y1) / 2, text=text, anchor="w", fill=colour,
                                    font=("Segoe UI", 14, "bold"))

    def _captions(self) -> None:
        p, col = self.pcfg("captions"), self.cfg["colours"]
        now = time.time()
        live = [(h, t) for h, t in self.state["captions"] if now - t < p["hold_seconds"]]
        self.state["captions"] = live
        y = self.H - p["y_from_bottom"]
        for i, (hit, _) in enumerate(reversed(live)):
            arrow = {"left": "◀  ", "right": "", "centre": ""}[hit.direction]
            tail = "  ▶" if hit.direction == "right" else ""
            text = f"{arrow}[{hit.caption.upper()}]{tail}"
            yy = y - i * (p["font_size"] + 16)
            self.canvas.create_rectangle(self.W / 2 - 260, yy - p["font_size"], self.W / 2 + 260,
                                         yy + p["font_size"], fill="#000000", outline="", stipple="gray50")
            self.canvas.create_text(self.W / 2, yy, text=text, fill=col["caption"],
                                    font=("Segoe UI", p["font_size"], "bold"))

    # ---------- edit-mode dragging ----------
    def _panel_at(self, x, y) -> str | None:
        for item in reversed(self.canvas.find_overlapping(x, y, x, y)):
            for t in self.canvas.gettags(item):
                if t.startswith("panel:"):
                    return t.split(":", 1)[1]
        return None

    def _drag_start(self, e) -> None:
        if self.edit:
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
        if not self._drag:
            return
        name = self._drag[0]
        dx, dy = e.x - self._drag_origin[0], e.y - self._drag_origin[1]
        if name in self._last_pos:
            x, y = self._last_pos[name]
            self.pcfg(name)["x"], self.pcfg(name)["y"] = int(x + dx), int(y + dy)
        self._drag = None
        self.redraw()


def library_counts() -> dict[str, int]:
    base = app_dir()
    lib = base / "perk_library"
    return {"perks": len(list(lib.glob("*.png"))) if lib.exists() else 0,
            "unknown": len(list((lib / "_unknown").glob("*.png"))) if (lib / "_unknown").exists() else 0}


__all__ = ["Overlay", "library_counts", "Path"]
