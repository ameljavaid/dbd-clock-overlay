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
    "card": (8, 8, 10, 236),
    "card_edge": (255, 255, 255, 22),
    "text": (240, 241, 245, 255),
    "muted": (150, 154, 168, 255),
    "map_fill_top": (70, 70, 74, 255),
    "map_fill_bottom": (48, 48, 52, 255),
    "map_edge": (200, 200, 205, 255),
    "block_line": (255, 255, 255, 46),
    "block_num": (255, 255, 255, 70),
    "clock": (255, 255, 255, 120),
    "accent": (255, 77, 77, 255),
    "pill": (255, 255, 255, 18),
}


# ---------- fonts ----------

_FONT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "fonts"


@lru_cache(maxsize=64)
def map_font(size: int) -> ImageFont.FreeTypeFont:
    """Montserrat ExtraBold (bundled, SIL Open Font Licence): bold, plain, modern - the callout map's numbers and labels."""
    try:
        return ImageFont.truetype(str(_FONT_DIR / "Montserrat-ExtraBold.ttf"), size)
    except OSError:
        from .clock_style import font as embedded
        return embedded(size)


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Inter Display (bundled, SIL Open Font Licence): clean modern figures that look the same on
    every PC. Falls back to the system font if the bundled file is missing."""
    try:
        return ImageFont.truetype(str(_FONT_DIR / ("InterDisplay-Bold.otf" if bold else "InterDisplay-SemiBold.otf")), size)
    except OSError:
        pass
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
        from .outline_data import MAPS
        return MAPS
    except Exception:  # noqa: BLE001
        try:
            return json.loads(_data_path("map_outlines.json").read_text(encoding="utf-8"))["maps"]
        except Exception:  # noqa: BLE001
            return {}


def user_layouts_path() -> Path:
    from .maps import app_dir
    return app_dir() / "callout_layouts.json"


def load_user_layouts() -> dict:
    p = user_layouts_path()
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:  # noqa: BLE001
        return {}


def save_user_layout(name: str, layout: dict) -> None:
    data = load_user_layouts()
    data[name] = layout
    user_layouts_path().write_text(json.dumps(data, indent=1), encoding="utf-8")


def layout_for(name: str) -> dict | None:
    """Callout positions in tile coordinates: bundled per-map layout, with the player's
    own edits (callout_layouts.json next to the exe) on top."""
    m = outlines().get(name)
    if not m:
        return None
    base = dict(m.get("layout") or {})
    if not base:
        base = auto_layout(m["grid"], m.get("landmarks"))
    base.update(load_user_layouts().get(name, {}))
    return base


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


def coarse(grid: list[str]) -> list[str]:
    """Measured squares are 8 m; DBD's map tiles are 2x2 of those (16 m). Merge them."""
    rows, cols = len(grid), len(grid[0])
    out = []
    for r in range(0, rows, 2):
        line = ""
        for c in range(0, cols, 2):
            cells = [grid[rr][cc] for rr in (r, r + 1) for cc in (c, c + 1) if rr < rows and cc < cols]
            line += "#" if sum(ch == "#" for ch in cells) * 2 >= len(cells) else "."
        out.append(line)
    return out


def auto_layout(grid: list[str], landmarks: dict | None = None) -> dict:
    """Default per-map layout in tile coordinates.

    The clock's 12 sections run around the map's centre. The shack (S) and main building
    (M) sit where they really are; whichever number would have used that tile is
    replaced by the letter (the community convention). Top/Bot Mid sit above/below
    the centre. Each label gets its own 16 m map tile."""
    landmarks = landmarks or {}
    pos = callout_positions(grid)
    g2 = coarse(grid)
    R, C = len(g2), len(g2[0])
    taken: set[tuple[int, int]] = set()

    def nearest(x, y, avoid=True):
        best = None
        for r in range(R):
            for c in range(C):
                if g2[r][c] != "#" or (avoid and (c, r) in taken):
                    continue
                dd = (2 * c + 1 - x) ** 2 + (2 * r + 1 - y) ** 2
                if best is None or dd < best[0]:
                    best = (dd, c, r)
        return best

    out: dict = {}
    for mark in ("S", "M"):
        if mark in landmarks:
            fx, fy = landmarks[mark]
            hit = nearest(fx * len(grid[0]), fy * len(grid))
            if hit:
                taken.add((hit[1], hit[2]))
                out[mark] = [2 * hit[1] + 1.0, 2 * hit[2] + 1.0]
    # numbers: the one whose spot falls on (or next to) a landmark tile is replaced
    replaced = set()
    for mark in ("S", "M"):
        if mark in out:
            lc, lr = int(out[mark][0] // 2), int(out[mark][1] // 2)
            dists = sorted((((pos[str(h)][0] / 2 - lc - 0.5) ** 2 + (pos[str(h)][1] / 2 - lr - 0.5) ** 2), str(h))
                           for h in range(1, 13) if str(h) not in replaced)
            if dists and dists[0][0] <= 2.3:
                replaced.add(dists[0][1])
    for k in ["top_mid", "bot_mid"] + [str(h) for h in (12, 3, 6, 9, 1, 2, 4, 5, 7, 8, 10, 11)]:
        if k in replaced:
            continue
        hit = nearest(*pos[k])
        if hit:
            taken.add((hit[1], hit[2]))
            out[k] = [2 * hit[1] + 1.0, 2 * hit[2] + 1.0]
    return out


def zone_boxes(grid: list[str], layout: dict, max_cells: int = 2) -> dict:
    """One box per callout, built from whole map tiles (16 m). A box grows outward by one
    more tile only where that doesn't touch another callout's box."""
    g2 = coarse(grid)
    R, C = len(g2), len(g2[0])
    keys = [k for k in ("S", "M", "top_mid", "bot_mid") if k in layout] + \
           [str(h) for h in range(1, 13) if str(h) in layout]
    home = {k: (int(layout[k][0] // 2), int(layout[k][1] // 2)) for k in keys}
    centre = layout.get("S") or layout.get("M") or [C, R]
    claimed: dict[tuple[int, int], str] = {v: k for k, v in home.items()}
    boxes: dict[str, list[int]] = {}
    for k in keys:
        c, r = home[k]
        cells = [(c, r)]
        if k.isdigit():
            ox, oy = (2 * c + 1) - centre[0], (2 * r + 1) - centre[1]
            dirs = sorted([(1, 0), (-1, 0), (0, 1), (0, -1)], key=lambda d: -(d[0] * ox + d[1] * oy))[:2]
            for dx, dy in dirs:
                if len(cells) >= max_cells:
                    break
                n = (c + dx, r + dy)
                if not (0 <= n[0] < C and 0 <= n[1] < R) or g2[n[1]][n[0]] != "#" or n in claimed:
                    continue
                if any(claimed.get((n[0] + ex, n[1] + ey), k) != k for ex, ey in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    continue
                cells.append(n)
                claimed[n] = k
        xs = [x for x, _ in cells]
        ys = [y for _, y in cells]
        boxes[k] = [2 * min(xs), 2 * min(ys), 2 * (max(xs) + 1), 2 * (max(ys) + 1)]
    return boxes


def _box_shape(d, x0, y0, x1, y1, hard: bool, colour, width, fill=None):
    """Chamfered box (indoor, hard lines) or rounded box (outdoor, soft lines)."""
    if hard:
        ch = min(x1 - x0, y1 - y0) * 0.18
        pts = [(x0 + ch, y0), (x1 - ch, y0), (x1, y0 + ch), (x1, y1 - ch), (x1 - ch, y1), (x0 + ch, y1),
               (x0, y1 - ch), (x0, y0 + ch)]
        d.polygon(pts, fill=fill, outline=colour, width=width)
    else:
        d.rounded_rectangle((x0, y0, x1, y1), radius=min(x1 - x0, y1 - y0) * 0.28, fill=fill, outline=colour,
                            width=width)


def map_geometry(name: str | None, size: int) -> dict | None:
    """Where the map's tiles land inside the rendered card (for the editor's hit-testing)."""
    data = outlines().get(name or "")
    if not data:
        return None
    header = int(size * 0.17)
    pad = int(size * 0.06)
    W, H = size, size + header
    aw, ah = W - 2 * pad, H - pad - header
    rows, cols = len(data["grid"]), len(data["grid"][0])
    tile = max(4, int(min(aw / cols, ah / rows) * 0.94))
    mpad = 2
    mw = (cols * tile * SS + 2 * mpad * SS) / SS
    mh = (rows * tile * SS + 2 * mpad * SS) / SS
    ox = int((pad + (aw - mw) / 2) * SS) / SS + mpad
    oy = int((header + (ah - mh) / 2) * SS) / SS + mpad
    return {"ox": ox, "oy": oy, "tile": tile, "cols": cols, "rows": rows, "grid": data["grid"]}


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

    if data and not data.get("clock_only"):
        grid = data["grid"]
        hard = bool(data.get("indoor"))
        rows, cols = len(grid), len(grid[0])
        tile = max(4, int(min(aw / cols, ah / rows) * 0.94))
        mpad = 2
        if hard:  # indoor: crisp walls
            t0 = tile * SS
            mask = Image.new("L", (cols * t0 + 2 * mpad * SS, rows * t0 + 2 * mpad * SS), 0)
            md = ImageDraw.Draw(mask)
            for r, row in enumerate(grid):
                for c, ch in enumerate(row):
                    if ch == "#":
                        x, y = mpad * SS + c * t0, mpad * SS + r * t0
                        md.rectangle((x, y, x + t0 - 1, y + t0 - 1), fill=255)
        else:
            mask = _smooth_mask(grid, tile, mpad)
        mw, mh = mask.size
        ox = int((area[0] + (aw - mw / SS) / 2) * SS)
        oy = int((area[1] + (ah - mh / SS) / 2) * SS)
        big.paste(_gradient((mw, mh), THEME["map_fill_top"], THEME["map_fill_bottom"]), (ox, oy), mask)
        edge = mask.filter(ImageFilter.MaxFilter((3 if hard else 2) * SS + 1))
        edge_arr = np.asarray(edge).astype(np.int16) - np.asarray(mask).astype(np.int16)
        big.paste(Image.new("RGBA", (mw, mh), THEME["map_edge"] if not hard else (12, 12, 14, 255)), (ox, oy),
                  Image.fromarray(np.clip(edge_arr, 0, 255).astype(np.uint8)))
        t = tile * SS
        to_px = lambda tx, ty: (ox + (mpad * SS) + tx * t, oy + (mpad * SS) + ty * t)  # noqa: E731

        if show_clock:
            pos = layout_for(name) or auto_layout(grid)
            boxes = zone_boxes(grid, pos)
            line_col = (12, 12, 14, 255) if hard else (215, 215, 220, 200)
            lw = int((2.4 if hard else 1.6) * SS)
            inset = t * 0.22
            for k, (bx0, by0, bx1, by1) in boxes.items():
                x0, y0 = to_px(bx0, by0)
                x1, y1 = to_px(bx1, by1)
                _box_shape(d, x0 + inset, y0 + inset, x1 - inset, y1 - inset, hard, line_col, lw,
                           fill=(8, 8, 10, 255) if k in ("S", "M") else (255, 255, 255, 14))
            nf = font(max(8, int(size * 0.06)) * SS, True)
            sf = font(max(7, int(size * 0.036)) * SS, True)
            for k, v in pos.items():
                if k not in boxes and k not in ("S", "M", "top_mid", "bot_mid") and not k.isdigit():
                    continue
                bx0, by0, bx1, by1 = boxes.get(k, [v[0] - 0.5, v[1] - 0.5, v[0] + 0.5, v[1] + 0.5])
                x, y = to_px((bx0 + bx1) / 2, (by0 + by1) / 2)
                if k.isdigit():
                    d.text((x, y), k, fill=THEME["text"], font=nf, anchor="mm",
                           stroke_width=SS, stroke_fill=(10, 12, 18, 200))
                    label = callouts.get(k)
                    if label:
                        d.text((x, y + nf.size * 0.85), label, fill=accent, font=sf, anchor="mm")
                elif k in ("S", "M"):
                    d.text((x, y), k, fill=THEME["text"], font=nf, anchor="mm")
                elif k in ("top_mid", "bot_mid"):
                    d.multiline_text((x, y), "TOP\nMID" if k == "top_mid" else "BOT\nMID", fill=THEME["text"],
                                     font=sf, anchor="mm", align="center", spacing=0,
                                     stroke_width=SS // 2, stroke_fill=(10, 12, 18, 200))
    else:
        cx, cy = area[0] + aw / 2, area[1] + ah / 2
        r = min(aw, ah) * 0.38
        d.ellipse(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), outline=THEME["clock"],
                  width=int(1.5 * SS))
        for hour in range(1, 13):
            a = math.radians(hour * 30 - 90)
            d.text(((cx + math.cos(a) * r * 0.8) * SS, (cy + math.sin(a) * r * 0.8) * SS), str(hour),
                   fill=THEME["text"], font=font(int(size * 0.05) * SS, hour % 3 == 0), anchor="mm")
        note = "Multi-floor map - layout coming soon" if data else "No map outline yet - clock only"
        d.text((cx * SS, (area[3] - 4) * SS), note, fill=THEME["muted"], font=font(int(size * 0.035) * SS),
               anchor="mb")

    card.alpha_composite(big.resize((W, H), Image.LANCZOS))
    return card


# ---------- minimap (no card, no title) ----------

MINI = {
    "map": (0, 0, 0, 102),          # black, 60% transparent
    "edge": (255, 255, 255, 255),   # solid outline around the map's shape
    "box": (0, 0, 0, 153),          # number boxes, black, 40% transparent
    "box_line": (255, 255, 255, 128),  # box outlines, white, 50% transparent
    "mark": (0, 0, 0, 153),         # S / M boxes match the number boxes
    "text": (255, 255, 255, 255),   # numbers and letters, white
}


def render_minimap(name: str | None, width: int = 300, callouts: dict | None = None) -> Image.Image:
    """The map on its own, for the top-right corner: black see-through shape, lighter boxed
    tiles, white numbers, M/S where the main building and shack are."""
    data = outlines().get(name or "")
    if not data or data.get("clock_only"):
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    grid = data["grid"]
    hard = bool(data.get("indoor"))
    rows, cols = len(grid), len(grid[0])
    tile = max(4, width // cols)
    pad = 3
    t = tile * SS
    if hard:
        mask = Image.new("L", (cols * t + 2 * pad * SS, rows * t + 2 * pad * SS), 0)
        md = ImageDraw.Draw(mask)
        for r, row in enumerate(grid):
            for c, ch in enumerate(row):
                if ch == "#":
                    md.rectangle((pad * SS + c * t, pad * SS + r * t, pad * SS + (c + 1) * t - 1,
                                  pad * SS + (r + 1) * t - 1), fill=255)
    else:
        mask = _smooth_mask(grid, tile, pad)
    W, H = mask.size
    big = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    big.paste(Image.new("RGBA", (W, H), MINI["map"]), (0, 0), mask)
    edge = mask.filter(ImageFilter.MaxFilter(2 * SS + 1))
    e = np.clip(np.asarray(edge).astype(np.int16) - np.asarray(mask).astype(np.int16), 0, 255).astype(np.uint8)
    big.alpha_composite(Image.composite(Image.new("RGBA", (W, H), MINI["edge"]), Image.new("RGBA", (W, H), (0, 0, 0, 0)),
                                        Image.fromarray(e)))
    d = ImageDraw.Draw(big)
    to_px = lambda tx, ty: (pad * SS + tx * t, pad * SS + ty * t)  # noqa: E731
    lay = layout_for(name) or auto_layout(grid, data.get("landmarks"))
    boxes = zone_boxes(grid, lay)
    inset = t * 0.16        # keeps boxes off the map edge and evenly spaced
    for k, (bx0, by0, bx1, by1) in boxes.items():
        x0, y0 = to_px(bx0, by0)
        x1, y1 = to_px(bx1, by1)
        mark = k in ("S", "M")
        _box_shape(d, x0 + inset, y0 + inset, x1 - inset, y1 - inset, hard,
                   MINI["box_line"], int(2 * SS), fill=MINI["mark"] if mark else MINI["box"])
    big_f = font(int(tile * 0.95) * SS, True)
    small_f = font(int(tile * 0.42) * SS, True)
    mid_f = font(int(tile * 0.7) * SS, True)
    for k, (bx0, by0, bx1, by1) in boxes.items():
        x, y = to_px((bx0 + bx1) / 2, (by0 + by1) / 2)
        if k in ("top_mid", "bot_mid"):
            d.text((x, y - tile * 0.36 * SS), "TOP" if k == "top_mid" else "BOT", fill=MINI["text"], font=small_f,
                   anchor="mm")
            d.text((x, y + tile * 0.16 * SS), "MID", fill=MINI["text"], font=mid_f, anchor="mm")
        else:
            d.text((x, y), k, fill=MINI["text"], font=big_f, anchor="mm")
    return big.resize((W // SS, H // SS), Image.LANCZOS)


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


# ---------- clean perk icons (processed live from the player's own screen) ----------

def clean_perk_icon(rgb, size: int = 32) -> Image.Image:
    """Turn a gritty perk crop from the player's screen into a flat, high-contrast icon:
    keeps only the bright artwork, removes speckle and the textured background, and
    places it on a plain dark diamond. Nothing is stored or shipped - it's a live filter."""
    im = Image.fromarray(np.asarray(rgb)[..., :3].astype(np.uint8)).convert("L").resize((96, 96), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32)
    yy, xx = np.mgrid[:96, :96]
    inside = (np.abs(yy - 48) + np.abs(xx - 48)) < 40          # within the diamond, away from its rim
    # local contrast: artwork vs the icon's own background, so grit doesn't split shapes
    bg = np.asarray(Image.fromarray(a.astype(np.uint8)).filter(ImageFilter.GaussianBlur(10))).astype(np.float32)
    glyph = ((a > 140) & (a - bg > 25) | (a > 200)) & inside
    g = Image.fromarray((glyph * 255).astype(np.uint8))
    g = g.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))   # join the gritty pieces
    g = g.filter(ImageFilter.GaussianBlur(1.6)).point(lambda v: 255 if v > 110 else 0)   # smooth edges
    g = g.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))   # remove leftover specks
    S = 96 * 2
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    c = S / 2
    r = S * 0.48
    d.polygon([(c, c - r), (c + r, c), (c, c + r), (c - r, c)], fill=(12, 12, 14, 200),
              outline=(255, 255, 255, 70), width=3)
    out.paste(Image.new("RGBA", (S, S), (255, 255, 255, 255)), (0, 0), g.resize((S, S), Image.LANCZOS))
    return out.resize((size, size), Image.LANCZOS)


def _fit_perk_diamond(a: np.ndarray) -> tuple[float, float, float, float]:
    """Find the perk's diamond in a screen crop: centre, the radius out to the outer edge of its black
    rim, and the radius of the coloured face. In diamond coordinates (u = x + y, v = x - y) the perk
    is a square, so its four edges are just the extents of the perk's pixels (rim + face), taken from
    the one connected shape in the middle of the crop. Rank pips (bright) and the background (mid grey)
    are not part of it."""
    from scipy import ndimage
    f = a.astype(np.int16)
    h, w = f.shape[:2]
    lum = f.mean(2)
    bg = np.median(np.r_[lum[0], lum[-1], lum[:, 0], lum[:, -1]])
    sat = f.max(2) - f.min(2)
    face = sat > 18
    rim = lum < min(22, bg - 14)                       # the rim is near-black; the drop shadow and background are not
    body = ndimage.binary_fill_holes(ndimage.binary_closing(rim, iterations=1))
    lab, n = ndimage.label(body)
    if not n:
        raise ValueError("no perk found")
    sizes = ndimage.sum(body, lab, range(1, n + 1))
    keep = lab == (1 + int(np.argmax(sizes)))
    ys, xs = np.nonzero(keep)
    u, v = xs + ys + 1.0, xs - ys + 0.0
    u0, u1 = np.percentile(u, [0.4, 99.6])
    v0, v1 = np.percentile(v, [0.4, 99.6])
    uc, vc = (u0 + u1) / 2, (v0 + v1) / 2
    r = (u1 - u0 + v1 - v0) / 4 + 0.5                  # same size both ways: the rim comes out even all round
    cx, cy = (uc + vc) / 2 + 0.5, (uc - vc) / 2
    fy, fx = np.nonzero(face & keep)
    if len(fx) > 30:
        fu, fv = fx + fy + 1.0, fx - fy + 0.0
        rf = min(r - 0.8, (np.percentile(fu, 99) - np.percentile(fu, 1) + np.percentile(fv, 99) - np.percentile(fv, 1)) / 4)
    else:
        rf = r * 0.88
    return cx, cy, r, rf


def perk_icon(rgb, size: int = 30) -> Image.Image:
    """The perk exactly as read from the player's screen, cut tight to the outer edge of its black
    outline, so no background, frame or rank pips show around it. No box, no strip."""
    a = np.asarray(rgb)[..., :3].astype(np.uint8)
    h, w = a.shape[:2]
    try:
        cx, cy, r, rf = _fit_perk_diamond(a)
        # the rim is plain black in game: paint over rank pips / glare that cross it
        yy, xx = np.mgrid[0:h, 0:w]
        rim = (np.abs(xx + 0.5 - cx) + np.abs(yy + 0.5 - cy)) > rf + 0.3
        a = a.copy()
        a[rim & (a.astype(np.int16).mean(2) > 40)] = (14, 12, 16)
    except Exception:  # noqa: BLE001
        cx, cy, r = w / 2, h / 2, min(w, h) * 0.47
    # square crop round the diamond, so the output is centred whatever the crop was
    side = 2 * r + 2
    box = (cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2)
    S = 6 * size
    im = Image.fromarray(a).convert("RGBA").transform((S, S), Image.EXTENT, box, Image.BICUBIC)
    m = Image.new("L", (S, S), 0)
    k = S / side
    c, rr = S / 2, (r - 0.35) * k                         # a hair inside the rim's outer edge: no grey halo
    ImageDraw.Draw(m).polygon([(c, c - rr), (c + rr, c), (c, c + rr), (c - rr, c)], fill=255)
    im.putalpha(m)
    return im.resize((size, size), Image.LANCZOS)


# ---------- callout maps (wiki border, traced callouts spaced like a clock face) ----------

def _callout_maps() -> dict:
    from .callout_data import MAPS
    return MAPS


def callout_variants(name: str | None) -> list[str]:
    """Map name as read from the screen -> its layout keys ('Coal Tower' -> Coal Tower, Coal Tower II)."""
    if not name:
        return []
    maps = _callout_maps()
    out = [k for k in maps if k == name]
    out += sorted(k for k in maps if k.startswith(name + " ") and k[len(name) + 1:] in ("I", "II", "III", "IV", "V",
                                                                                         "East Wing", "West Wing"))
    return out


def callout_key(name: str | None, variant: int = 0) -> str | None:
    v = callout_variants(name)
    return v[variant % len(v)] if v else None


CALLOUT_BOX = 300        # the layouts are designed at this size; everything scales from it


ROMAN = ("I", "II", "III", "IV", "V")


def render_callout_map(name: str | None, width: int = 300, variant: int = 0, show_box: bool = True,
                       show_buildings: bool | None = None) -> Image.Image:
    """The corner map: a faint square panel, the map's shape scaled to fill it (soft outline, thin on
    straights, a touch heavier on bends) and the clock numbers. Maps with more than one layout get a small
    'I / II' tag (Shift+0 steps through them); maps with two floors show both floors, each labelled.
    Returns a 1x1 image for unknown maps."""
    from . import callout_data
    key = callout_key(name, variant)
    if not key:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    from . import clock_style
    img = clock_style.render_map(key, width, panel=show_box)        # Amel's style (v2)
    n = len(callout_variants(name))
    if n > 1:
        _variant_tag(img, ROMAN[variant % n] + " / " + ROMAN[n - 1], width / CALLOUT_BOX)
    return img


def _variant_tag(img: Image.Image, text: str, k: float) -> None:
    """Small 'II / III' pill in the panel's top-left corner, so it's clear which layout is showing."""
    dr = ImageDraw.Draw(img)
    f = map_font(max(7, int(10 * k)))
    w = dr.textlength(text, font=f)
    x0, y0 = 9 * k, 8 * k
    dr.rounded_rectangle((x0, y0, x0 + w + 14 * k, y0 + 19 * k), radius=9 * k, fill=(0, 0, 0, 120),
                         outline=(255, 255, 255, 110), width=max(1, int(k)))
    dr.text((x0 + 7 * k + w / 2, y0 + 9.5 * k), text, fill=(255, 255, 255, 230), font=f, anchor="mm")


def _render_floors(floors: list, width: int, show_box: bool, show_buildings: bool) -> Image.Image:
    """Two (or more) floors, one under the other, each at the full width of the corner box with its label
    above it - so both floors stay readable. The panel grows taller to fit."""
    W = int(width)
    k = W / CALLOUT_BOX
    pad, lab_h, gap = 10 * k, 14 * k, 6 * k
    subs = []
    for fl in floors:
        im = _render_callout(fl, W, False, show_buildings, side_labels=False)
        bb = im.getbbox() or (0, 0, W, W)
        sub = im.crop(bb)
        sc = min((W - 2 * pad) / sub.width, (W * 0.92) / sub.height)
        subs.append((fl.get("label", ""), sub.resize((max(1, int(sub.width * sc)), max(1, int(sub.height * sc))), Image.LANCZOS)))
    H = int(pad * 2 + sum(lab_h + s.height for _, s in subs) + gap * (len(subs) - 1))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(out)
    if show_box:
        dr.rounded_rectangle((1, 1, W - 1, H - 1), radius=10 * k, fill=(0, 0, 0, 36), outline=(255, 255, 255, 70),
                             width=max(1, int(k)))
    lab_f = map_font(max(6, int(10 * k)))
    y = pad
    for label, s_ in subs:
        dr.text((W / 2, y + lab_h / 2), label, fill=(255, 255, 255, 210), font=lab_f, anchor="mm")
        y += lab_h
        out.alpha_composite(s_, (int((W - s_.width) / 2), int(y)))
        y += s_.height + gap
    return out


def _render_callout(d: dict, width: int, show_box: bool, show_buildings: bool, side_labels: bool = True) -> Image.Image:
    g = d["grid"]
    rows, cols = len(g), len(g[0])
    k = width / CALLOUT_BOX
    S = 2            # supersampling: enough for clean edges, quick enough to redraw on a map change
    Wd = Hd = int(width) * S
    t = (CALLOUT_BOX - 42) / max(cols, rows) * k * S   # margin all round holds TOP / RIGHT / BOTTOM / LEFT
    ox, oy = (Wd - cols * t) / 2, (Hd - rows * t) / 2
    px = lambda x, y: (ox + x * t, oy + y * t)  # noqa: E731
    hard = Image.new("L", (Wd, Hd), 0)
    hd = ImageDraw.Draw(hard)
    for yy, row in enumerate(g):
        for xx, ch in enumerate(row):
            if ch == "#":
                hd.rectangle((ox + xx * t, oy + yy * t, ox + (xx + 1) * t, oy + (yy + 1) * t), fill=255)
    mask = hard.filter(ImageFilter.GaussianBlur(max(2, int(t * 0.38)))).point(lambda v: 255 if v >= 128 else 0)
    big = Image.new("RGBA", (Wd, Hd), (0, 0, 0, 0))
    dr = ImageDraw.Draw(big)
    u = k * S                                   # one design pixel
    if show_box:
        dr.rounded_rectangle((u, u, Wd - u, Hd - u), radius=10 * u, fill=(0, 0, 0, 36), outline=(255, 255, 255, 70),
                             width=max(1, int(u)))
    big.paste(Image.new("RGBA", (Wd, Hd), (0, 0, 0, 150)), (0, 0), mask)
    ma = np.asarray(mask).astype(np.int16)
    bend = (np.abs(np.asarray(hard).astype(np.int16) - ma) > 60).astype(np.uint8) * 255
    bend = np.asarray(Image.fromarray(bend).filter(ImageFilter.MaxFilter(int(4 * u) | 1))
                      .filter(ImageFilter.GaussianBlur(2 * u))) / 255.0
    thin = np.asarray(mask.filter(ImageFilter.MaxFilter(int(2.5 * u) | 1))).astype(np.int16) - ma
    thick = np.asarray(mask.filter(ImageFilter.MaxFilter(int(4.4 * u) | 1))).astype(np.int16) - ma
    edge = np.clip(np.maximum(thin, thick * np.clip(bend * 1.3, 0, 1)), 0, 255).astype(np.uint8)
    big.paste(Image.new("RGBA", (Wd, Hd), (255, 255, 255, 255)), (0, 0), Image.fromarray(edge))
    if d.get("walls"):                # indoor maps: the walls inside, soft lines like the outline
        wl = Image.new("L", (Wd, Hd), 0)
        wd = ImageDraw.Draw(wl)
        for line in d["walls"]:
            pts = [px(line[i], line[i + 1]) for i in range(0, len(line) - 1, 2)]
            if len(pts) >= 2:
                wd.line(pts, fill=255, width=max(1, int(2.0 * u)), joint="curve")
                for p_ in (pts[0], pts[-1]):
                    r_ = u * 1.0
                    wd.ellipse((p_[0] - r_, p_[1] - r_, p_[0] + r_, p_[1] + r_), fill=255)
        wl = Image.fromarray((np.asarray(wl).astype(np.uint16) * (np.asarray(mask.filter(ImageFilter.MaxFilter(3))) > 127) * 0.8)
                             .astype(np.uint8))
        big.paste(Image.new("RGBA", (Wd, Hd), (255, 255, 255, 255)), (0, 0), wl)
    if d.get("cells"):                # faint callout grid inside the map (one number per square)
        cw_, ch_ = d["cells"]
        gl = Image.new("L", (Wd, Hd), 0)
        gd = ImageDraw.Draw(gl)
        for x in cw_:
            gd.line([px(x, 0), px(x, rows)], fill=255, width=max(1, int(1.2 * u)))
        for y in ch_:
            gd.line([px(0, y), px(cols, y)], fill=255, width=max(1, int(1.2 * u)))
        clip = mask
        if d.get("band"):             # edge-map band: an inner border, and the grid only inside it
            clip = mask.filter(ImageFilter.MinFilter(int(2 * d["band"] * t) | 1))
            ring = np.asarray(clip.filter(ImageFilter.MaxFilter(int(1.6 * u) | 1))).astype(np.int16) - np.asarray(clip)
            big.paste(Image.new("RGBA", (Wd, Hd), (255, 255, 255, 255)), (0, 0),
                      Image.fromarray((np.clip(ring, 0, 255) * 0.38).astype(np.uint8)))
        gl = Image.fromarray((np.asarray(gl).astype(np.uint16) * (np.asarray(clip) > 127) * 0.2).astype(np.uint8))
        big.paste(Image.new("RGBA", (Wd, Hd), (255, 255, 255, 255)), (0, 0), gl)
    dr = ImageDraw.Draw(big)
    num_f = map_font(max(6, int(17 * u)))
    word_f = map_font(max(5, int(8.5 * u)))
    if show_buildings:              # Main, Shack and other landmarks: one soft square each, all the same size
        for kind, c0, r0, c1, r1 in d["buildings"]:
            x0, y0 = px(c0, r0)
            x1, y1 = px(c1, r1)
            dr.rounded_rectangle((x0, y0, x1, y1), radius=(x1 - x0) * 0.24, fill=MINI["box"], outline=MINI["box_line"],
                                 width=max(1, int(1.6 * u)))
            if kind == "M" and (x1 - x0) > 2.9 * t:     # a big Main box has room for the word
                kind = "MAIN"
            n = len(kind)
            size = 18 * u if n == 1 else 12 * u if n == 2 else 12 * u if kind == "MAIN" else (x1 - x0) * 0.84 / (0.62 * n)
            dr.text(((x0 + x1) / 2, (y0 + y1) / 2), kind, fill=MINI["text"], font=map_font(max(5, int(size))), anchor="mm")
    # TOP / RIGHT / BOTTOM / LEFT, each centred in the gap between the panel's edge and the map
    side_f = map_font(max(5, int(7.5 * u)))
    side_col = (255, 255, 255, 165)
    mk = np.asarray(mask) > 127
    col = np.nonzero(mk.any(axis=1))[0]        # the map's top-most / bottom-most line anywhere
    row = np.nonzero(mk.any(axis=0))[0]        # and its left-most / right-most line
    top_, bot_ = (col.min(), col.max()) if len(col) else (oy, Hd - oy)
    left_, right_ = (row.min(), row.max()) if len(row) else (ox, Wd - ox)
    if side_labels:
        dr.text((Wd / 2, (u + top_) / 2), "TOP", fill=side_col, font=side_f, anchor="mm")
        dr.text((Wd / 2, (Hd - u + bot_) / 2), "BOTTOM", fill=side_col, font=side_f, anchor="mm")
    for word, cx_, ang in (("LEFT", (u + left_) / 2, 90), ("RIGHT", (Wd - u + right_) / 2, -90)) if side_labels else ():
        tw = int(dr.textlength(word, font=side_f)) + 8
        th = int(side_f.size * 1.6)
        lab = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        ImageDraw.Draw(lab).text((tw / 2, th / 2), word, fill=side_col, font=side_f, anchor="mm")
        lab = lab.rotate(ang, expand=True, resample=Image.BICUBIC)
        big.alpha_composite(lab, (int(cx_ - lab.width / 2), int(Hd / 2 - lab.height / 2)))
    dr = ImageDraw.Draw(big)
    halo = dict(stroke_width=max(1, int(2.2 * u)), stroke_fill=(12, 12, 14, 255)) if d.get("walls") else {}
    room_f = map_font(max(5, int(6.5 * u)))
    for txt, x, y in d.get("rooms", []):     # room names on indoor maps, small and quiet
        dr.multiline_text(px(x, y), txt.replace(" ", "\n") if len(txt) > 9 else txt, fill=(255, 255, 255, 120),
                          font=room_f, anchor="mm", align="center", spacing=0)
    big_f = map_font(max(6, int(20 * u)))
    for txt, x, y in d.get("marks", []):     # big letters on indoor maps (M for the main hall)
        dr.text(px(x, y), txt, fill=MINI["text"], font=big_f, anchor="mm", **halo)
    door_f = map_font(max(5, int(6.2 * u)))
    for txt, x, y in d["words"]:
        if txt in ("S", "M") and not show_buildings:
            continue
        if d.get("walls") and " " in txt:      # indoor place names (MAIN DOOR): small, one word per line
            dr.multiline_text(px(x, y), txt.replace(" ", "\n"), fill=MINI["text"], font=door_f, anchor="mm",
                              align="center", spacing=0, **halo)
            continue
        f_ = door_f if d.get("walls") else word_f
        dr.text(px(x, y), txt, fill=MINI["text"], font=f_, anchor="mm", **halo)
    for txt, x, y in d["numbers"]:
        dr.text(px(x, y), txt, fill=MINI["text"], font=num_f, anchor="mm", **halo)
    return big.resize((int(width), int(width)), Image.LANCZOS)
