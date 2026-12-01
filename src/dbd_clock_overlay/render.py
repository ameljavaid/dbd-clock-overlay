"""Pillow renderers for the overlay's cards: the map (Basic view) and perk strips.

Everything is drawn from our own data (map_outlines.json tile grids), supersampled for
smooth, rounded edges, in a dark Discord / Game Bar style. Output is RGBA; to_keyed()
flattens it for the transparent Tk window without pink fringes.
"""
from __future__ import annotations

import json
import math
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SS = 4  # supersampling factor

THEME = {
    "card": (16, 17, 22, 236),
    "card_edge": (255, 255, 255, 22),
    "text": (240, 241, 245, 255),
    "muted": (150, 154, 168, 255),
    "map_fill_top": (78, 92, 128, 255),
    "map_fill_bottom": (58, 68, 100, 255),
    "map_edge": (168, 190, 214, 255),
    "block_line": (255, 255, 255, 34),
    "block_num": (255, 255, 255, 70),
    "clock": (255, 255, 255, 120),
    "accent": (255, 77, 77, 255),
    "pill": (255, 255, 255, 18),
}


# ---------- fonts ----------

@lru_cache(maxsize=64)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    names = (["segoeuib.ttf", "seguisb.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


# ---------- data ----------

def _data_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    p = base / name
    return p if p.exists() else Path(__file__).parent / name


@lru_cache(maxsize=1)
def outlines() -> dict:
    try:
        return json.loads(_data_path("map_outlines.json").read_text(encoding="utf-8"))["maps"]
    except Exception:  # noqa: BLE001
        return {}


# ---------- helpers ----------

def rounded_card(w: int, h: int, radius: int = 14) -> Image.Image:
    img = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius * SS, fill=THEME["card"])
    d.rounded_rectangle((SS, SS, w * SS - 1 - SS, h * SS - 1 - SS), (radius - 1) * SS,
                        outline=THEME["card_edge"], width=SS)
    return img.resize((w, h), Image.LANCZOS)


def to_keyed(img: Image.Image, key=(255, 0, 255)) -> Image.Image:
    """Flatten RGBA for a colour-keyed window: hard outer edge (no pink halo),
    smooth everything inside."""
    a = np.asarray(img.split()[-1])
    rgb = Image.new("RGB", img.size, (12, 12, 16))
    rgb.paste(img, mask=img.split()[-1])
    arr = np.asarray(rgb).copy()
    arr[a < 110] = key
    return Image.fromarray(arr)


def _smooth_mask(grid: list[str], tile: int, pad: int) -> Image.Image:
    """Tile grid -> soft-cornered mask at supersampled resolution."""
    rows, cols = len(grid), len(grid[0])
    t = tile * SS
    w, h = cols * t + 2 * pad * SS, rows * t + 2 * pad * SS
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            if ch == "#":
                x, y = pad * SS + c * t, pad * SS + r * t
                d.rectangle((x, y, x + t - 1, y + t - 1), fill=255)
    # blur + threshold = rounded convex corners and filleted inner corners
    radius = max(2, int(t * 0.38))
    m = m.filter(ImageFilter.GaussianBlur(radius))
    return m.point(lambda v: 255 if v >= 128 else 0)


def _gradient(size: tuple[int, int], top, bottom) -> Image.Image:
    w, h = size
    ramp = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    a = np.array(top, np.float32)[None, None, :]
    b = np.array(bottom, np.float32)[None, None, :]
    arr = (a * (1 - ramp) + b * ramp).repeat(w, axis=1)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


# ---------- map card ----------

def _ray_extent(grid: list[str], cx: float, cy: float, angle: float) -> float:
    """Distance (in tiles) from the centre to the map's edge along a direction."""
    rows, cols = len(grid), len(grid[0])
    dx, dy = math.cos(angle), math.sin(angle)
    t, last_in = 0.0, 0.0
    while t < max(rows, cols) * 1.5:
        x, y = cx + dx * t, cy + dy * t
        c, r = int(math.floor(x)), int(math.floor(y))
        if 0 <= r < rows and 0 <= c < cols and grid[r][c] == "#":
            last_in = t
        elif t > last_in + 1.5:
            break
        t += 0.1
    return last_in + 0.5


def callout_positions(grid: list[str], centre: tuple[float, float] | None = None) -> dict:
    """Where each callout label sits, in tile coordinates.

    Follows the community clock system: the map is split into 12 sections around the
    central landmark (usually the shack), 12 at the top, and the area just above and
    below the centre is Top Mid / Bot Mid."""
    rows, cols = len(grid), len(grid[0])
    if centre is None:
        pts = [(c + 0.5, r + 0.5) for r, row in enumerate(grid) for c, ch in enumerate(row) if ch == "#"]
        centre = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    cx, cy = centre
    out = {"centre": (cx, cy)}
    for hour in range(1, 13):
        a = math.radians(hour * 30 - 90)
        d = _ray_extent(grid, cx, cy, a)
        k = 0.74 if hour % 3 else 0.78
        out[str(hour)] = (cx + math.cos(a) * d * k, cy + math.sin(a) * d * k)
    up, down = _ray_extent(grid, cx, cy, -math.pi / 2), _ray_extent(grid, cx, cy, math.pi / 2)
    out["top_mid"] = (cx, cy - min(up * 0.38, 2.2))
    out["bot_mid"] = (cx, cy + min(down * 0.38, 2.2))
    return out


def render_map(name: str | None, realm: str = "", callouts: dict | None = None, size: int = 280,
               show_clock: bool = True, show_numbers: bool = True, accent=None) -> Image.Image:
    """Basic view: soft-edged map shape, faint tile blocks, and the 12-section clock
    callouts around the central landmark (S = shack, M = main building)."""
    callouts = callouts or {}
    accent = accent or THEME["accent"]
    header = int(size * 0.17)
    W, H = size, size + header
    card = rounded_card(W, H)
    data = outlines().get(name or "")
    big = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)

    pad = int(size * 0.06)
    d.text((pad * SS, int(size * 0.035) * SS), (name or "Waiting for map…").upper(), fill=THEME["text"],
           font=font(int(size * 0.052) * SS, True))
    d.text((pad * SS, int(size * 0.095) * SS), realm or "Detected on the loading screen or TAB",
           fill=THEME["muted"], font=font(int(size * 0.04) * SS))
    area = (pad, header, W - pad, H - pad)
    aw, ah = area[2] - area[0], area[3] - area[1]

    if data and not data.get("indoor"):
        grid = data["grid"]
        rows, cols = len(grid), len(grid[0])
        tile = max(4, int(min(aw / cols, ah / rows) * 0.94))
        mpad = 2
        mask = _smooth_mask(grid, tile, mpad)
        mw, mh = mask.size
        ox = int((area[0] + (aw - mw / SS) / 2) * SS)
        oy = int((area[1] + (ah - mh / SS) / 2) * SS)
        big.paste(_gradient((mw, mh), THEME["map_fill_top"], THEME["map_fill_bottom"]), (ox, oy), mask)
        edge = mask.filter(ImageFilter.MaxFilter(2 * SS + 1))
        edge_arr = np.asarray(edge).astype(np.int16) - np.asarray(mask).astype(np.int16)
        big.paste(Image.new("RGBA", (mw, mh), THEME["map_edge"]), (ox, oy),
                  Image.fromarray(np.clip(edge_arr, 0, 255).astype(np.uint8)))
        t = tile * SS
        to_px = lambda tx, ty: (ox + (mpad * SS) + tx * t, oy + (mpad * SS) + ty * t)  # noqa: E731

        if show_numbers:  # faint 2x2 generation blocks
            lines = Image.new("RGBA", (mw, mh), (0, 0, 0, 0))
            ld = ImageDraw.Draw(lines)
            for br in range(0, rows, 2):
                for bc in range(0, cols, 2):
                    x0, y0 = mpad * SS + bc * t, mpad * SS + br * t
                    ld.rectangle((x0, y0, x0 + 2 * t, y0 + 2 * t), outline=THEME["block_line"], width=SS)
            clear = Image.new("RGBA", lines.size, (0, 0, 0, 0))
            big.alpha_composite(Image.composite(lines, clear, mask), (ox, oy))

        if show_clock:
            pos = callout_positions(grid, tuple(data["centre"]) if data.get("centre") else None)
            nf = font(max(8, int(size * 0.058)) * SS, True)
            sf = font(max(7, int(size * 0.036)) * SS, True)
            for hour in range(1, 13):
                x, y = to_px(*pos[str(hour)])
                d.text((x, y), str(hour), fill=THEME["text"], font=nf, anchor="mm",
                       stroke_width=SS, stroke_fill=(10, 12, 18, 200))
                label = callouts.get(str(hour))
                if label:
                    d.text((x, y + nf.size * 0.85), label, fill=accent, font=sf, anchor="mm")
            cx, cy = to_px(*pos["centre"])
            bs = size * 0.06 * SS
            d.rounded_rectangle((cx - bs, cy - bs, cx + bs, cy + bs), int(bs * 0.25), fill=(8, 8, 10, 255),
                                outline=(255, 255, 255, 90), width=SS)
            d.text((cx, cy), data.get("landmark", "S"), fill=THEME["text"], font=nf, anchor="mm")
            for key, text in (("top_mid", "TOP\nMID"), ("bot_mid", "BOT\nMID")):
                x, y = to_px(*pos[key])
                d.multiline_text((x, y), text, fill=THEME["text"], font=sf, anchor="mm", align="center",
                                 spacing=0, stroke_width=SS // 2, stroke_fill=(10, 12, 18, 200))
    else:
        cx, cy = area[0] + aw / 2, area[1] + ah / 2
        r = min(aw, ah) * 0.38
        d.ellipse(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), outline=THEME["clock"],
                  width=int(1.5 * SS))
        for hour in range(1, 13):
            a = math.radians(hour * 30 - 90)
            d.text(((cx + math.cos(a) * r * 0.8) * SS, (cy + math.sin(a) * r * 0.8) * SS), str(hour),
                   fill=THEME["text"], font=font(int(size * 0.05) * SS, hour % 3 == 0), anchor="mm")
        note = "Indoor map - clock only" if data else "No map outline yet - clock only"
        d.text((cx * SS, (area[3] - 4) * SS), note, fill=THEME["muted"], font=font(int(size * 0.035) * SS),
               anchor="mb")

    card.alpha_composite(big.resize((W, H), Image.LANCZOS))
    return card


# ---------- perk strips ----------

def render_perk_strip(icons: list, names: list[str | None] | None = None, detail: int = 1,
                      icon_size: int = 40, label: str | None = None) -> Image.Image:
    """A slim rounded pill of perk icons (+ names under them at detail 2)."""
    names = names or [None] * len(icons)
    gap = max(4, icon_size // 8)
    padx, pady = gap + 2, gap
    name_h = int(icon_size * 0.32) if detail >= 2 else 0
    label_w = 0
    lf = font(max(9, int(icon_size * 0.3)), True)
    if label:
        label_w = int(ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(label, font=lf)) + gap * 2
    W = padx * 2 + label_w + len(icons) * icon_size + max(0, len(icons) - 1) * gap
    H = pady * 2 + icon_size + name_h
    card = rounded_card(W, H, radius=min(14, H // 2))
    d = ImageDraw.Draw(card)
    if label:
        d.text((padx, H / 2), label, fill=THEME["text"], font=lf, anchor="lm")
    x = padx + label_w
    nf = font(max(7, int(icon_size * 0.22)))
    for icon, nm in zip(icons, names):
        if icon is not None:
            im = Image.fromarray(np.asarray(icon)[..., :3].astype(np.uint8)).convert("RGBA").resize(
                (icon_size, icon_size), Image.LANCZOS)
            card.alpha_composite(im, (x, pady))
        if detail >= 2:
            txt = (nm or "Unknown")
            while d.textlength(txt, font=nf) > icon_size + gap and len(txt) > 3:
                txt = txt[:-2] + "…"
            d.text((x + icon_size / 2, pady + icon_size + name_h / 2 + 1), txt,
                   fill=THEME["text"] if nm else THEME["muted"], font=nf, anchor="mm")
        x += icon_size + gap
    return card
