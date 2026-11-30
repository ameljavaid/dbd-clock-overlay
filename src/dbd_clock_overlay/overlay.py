"""Transparent, always-on-top, click-through window that draws a clock-callout face."""
from __future__ import annotations

import math
import sys
import tkinter as tk

from .maps import MapInfo

KEY = "#ff00ff"  # colour made fully transparent


def make_click_through(win: tk.Tk) -> None:
    """Windows only: let mouse clicks pass through to the game and keep the overlay out of Alt+Tab."""
    if sys.platform != "win32":
        return
    import ctypes

    GWL_EXSTYLE = -20
    WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x80000, 0x20
    WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80, 0x8000000
    user32 = ctypes.windll.user32
    hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT
                          | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)


class ClockOverlay:
    def __init__(self, root: tk.Tk, cfg: dict) -> None:
        self.root, self.cfg = root, cfg
        size = cfg["size"]
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", cfg["opacity"])
        if sys.platform == "win32":
            root.attributes("-transparentcolor", KEY)
        root.geometry(f"{size}x{size + 40}+{cfg['x']}+{cfg['y']}")
        root.configure(bg=KEY)
        self.canvas = tk.Canvas(root, width=size, height=size + 40, bg=KEY, highlightthickness=0)
        self.canvas.pack()
        root.update_idletasks()
        make_click_through(root)
        self.visible = True
        self.current: MapInfo | None = None
        self.status = "Waiting for map…"
        self.draw()
        # Re-assert topmost now and then; some games steal it on focus.
        self._keep_on_top()

    def _keep_on_top(self) -> None:
        if self.visible:
            self.root.attributes("-topmost", True)
        self.root.after(3000, self._keep_on_top)

    def toggle(self) -> None:
        self.visible = not self.visible
        (self.root.deiconify if self.visible else self.root.withdraw)()

    def show_map(self, m: MapInfo | None, status: str = "") -> None:
        self.current, self.status = m, status
        self.draw()

    def draw(self) -> None:
        c, s = self.canvas, self.cfg["size"]
        fg, accent, text_col = self.cfg["ring_colour"], self.cfg["accent_colour"], self.cfg["text_colour"]
        c.delete("all")
        title = self.current.name if self.current else self.status
        sub = self.current.realm if self.current else ""
        c.create_text(s / 2, 12, text=title, fill=text_col, font=("Segoe UI", 12, "bold"))
        if sub:
            c.create_text(s / 2, 30, text=sub, fill=fg, font=("Segoe UI", 9))

        cx, cy = s / 2, s / 2 + 40
        r = s / 2 - 34
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=fg, width=3, fill="#111111")
        c.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill=accent, outline="")
        callouts = self.current.callouts if self.current else {}
        for hour in range(1, 13):
            ang = math.radians(hour * 30 - 90)
            x1, y1 = cx + math.cos(ang) * (r - 10), cy + math.sin(ang) * (r - 10)
            x2, y2 = cx + math.cos(ang) * r, cy + math.sin(ang) * r
            major = hour % 3 == 0
            c.create_line(x1, y1, x2, y2, fill=fg, width=3 if major else 1)
            tx, ty = cx + math.cos(ang) * (r - 24), cy + math.sin(ang) * (r - 24)
            c.create_text(tx, ty, text=str(hour), fill=text_col,
                          font=("Segoe UI", 11 if major else 9, "bold" if major else "normal"))
            label = callouts.get(str(hour))
            if label:
                lx, ly = cx + math.cos(ang) * (r - 50), cy + math.sin(ang) * (r - 50)
                c.create_line(cx, cy, cx + math.cos(ang) * (r - 34), cy + math.sin(ang) * (r - 34),
                              fill=accent, width=1, dash=(3, 3))
                c.create_text(lx, ly, text=label, fill=accent, font=("Segoe UI", 8, "bold"),
                              width=70, justify="center")
