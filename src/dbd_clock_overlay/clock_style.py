"""Clock-callout map, drawn in Amel's style (v2).

Black map, soft white outline, big white numbers with a dark outline, boxes for Main / Shack / landmarks
(white frame, label inside) and TOP / RIGHT / BOTTOM / LEFT in the gaps round the map.

Positions are in grid squares of the Fandom outline (8 m each), so anything sized in squares keeps its
real size relative to the map: a Shack is the same building on every map, so on a big map it is drawn
smaller. Text gets only a slight size change with map size.

Rules applied to every map (see ``build``):
  * structures that exist on several maps (Shack, Two-Storey / House of Pain, Water Tower ...) always use the
    size in ``STRUCTURES``; Main keeps its own per-map size;
  * a number within ``NEAR_PX`` of a structure drops to the one standard small size (``SMALL``), and is
    nudged clear of the box if it still touches it;
  * TOP MID / BOT MID are only for long, vertical maps (rows >= 1.25 x columns); TOP MID sits halfway
    between Main and MID when Main is above it.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

_FONT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "fonts"
FONT_FILES = ("UniSans-HeavyCAPS.otf", "UniSansHeavyCAPS.otf", "Uni Sans Heavy.otf", "UniSans-Heavy.otf",
              "UniSansHeavy.otf", "Uni Sans Heavy Caps.otf", "Montserrat-ExtraBold.ttf")


@lru_cache(maxsize=128)
def font(size: int) -> ImageFont.FreeTypeFont:
    """Uni Sans Heavy Caps if it's bundled, otherwise the closest stand-in we ship."""
    for name in FONT_FILES:
        p = _FONT_DIR / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    import base64
    import io
    from .font_data import MONTSERRAT_EXTRABOLD
    return ImageFont.truetype(io.BytesIO(base64.b64decode(MONTSERRAT_EXTRABOLD)), size)


WHITE = (255, 255, 255, 255)
INK = (8, 8, 10, 255)

# structure label -> (long side, short side) in grid squares (8 m). Main is sized per map instead.
STRUCTURES = {
    "S": (1.5, 1.5),        # Killer Shack
    "2S/HOP": (2.6, 1.9),   # Two-Storey house / House of Pain (basement house) - they swap, so one box
    "2S": (2.6, 1.9),
    "HOP": (2.6, 1.9),
    "WT": (1.2, 1.2),       # Water Tower
    "CT/HV": (1.6, 1.6),    # Cow Tree / Harvester (Coldwind)
    "P": (1.8, 1.6),        # small building marked P on Hens' maps
    "FB": (2.4, 1.2),       # Fun Bus
    "B": (2.2, 1.2),        # Boat (swamp maps)
}
RENAME = {"H/FB": "2S/HOP", "C|H": "CT/HV"}
WORD_TO_BOX = {"WT", "CT/HV", "C|H"}          # words that are really structures
SMALL = 0.72                                    # the one standard reduced number size
NEAR_PX = 28                                    # at a 930 px panel


def text_scale(R: int, C: int) -> float:
    """Slight shrink on big maps, slight grow on small ones."""
    return max(0.62, min(1.12, (12.0 / max(R, C)) ** 0.3))


def _std_box(label, cx, cy, grid, orient=None):
    lng, sht = STRUCTURES[label]
    if orient is None:          # long side runs along the nearest edge of the map
        R, C = len(grid), len(grid[0])
        orient = "v" if min(cx, C - cx) < min(cy, R - cy) else "h"
    w, h = (sht, lng) if orient == "v" else (lng, sht)
    box = [label, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    if orient == "v" and lng != sht and len(label) > 2:
        box.append("v")
    return box


def build(d: dict, over: dict | None = None) -> dict:
    """Map data (callout_data entry or one floor of it) + hand overrides -> layout for ``render``."""
    over = over or {}
    g = over.get("grid", d["grid"])
    R, C = len(g), len(g[0])
    lay = {"grid": g, "walls": d.get("walls", []), "rooms": d.get("rooms", []), "marks": d.get("marks", []),
           "label": over.get("label", d.get("label", ""))}
    lay["numbers"] = [list(n) for n in over.get("numbers", d.get("numbers", []))]

    if "boxes" in over:
        raw = [list(b) for b in over["boxes"]]
    else:
        raw = []
        for b in d.get("buildings", []):
            lab = RENAME.get(b[0], b[0])
            if lab not in STRUCTURES:
                raw.append([lab, *b[1:5]])
            else:
                raw.append([lab, (b[1] + b[3]) / 2, (b[2] + b[4]) / 2])
    words = [list(w) for w in over.get("words", d.get("words", [])) if w[0] not in WORD_TO_BOX]
    if "boxes" not in over:
        for w in d.get("words", []):
            if w[0] in WORD_TO_BOX:
                raw.append([RENAME.get(w[0], w[0]), w[1], w[2]])
    if "boxes" not in over:
        from .clock_layouts import EXTRA_BOXES
        raw += [list(b) for b in EXTRA_BOXES.get(over.get("_key", d.get("label_key", "")), [])]
    boxes = []
    for b in raw:
        if b[0] in STRUCTURES and len(b) <= 4:
            boxes.append(_std_box(b[0], b[1], b[2], g, b[3] if len(b) > 3 else None))
        else:
            boxes.append(b)
    lay["boxes"] = boxes

    vertical = R >= 1.25 * C
    if not vertical and "words" not in over:
        words = [w for w in words if w[0] not in ("TOP MID", "BOT MID")]
    mid = next((w for w in words if w[0] == "MID"), None)
    main = next((b for b in boxes if b[0] == "M"), None)
    for w in words:
        if (w[0] == "TOP MID" and not over.get("_words_fixed") and mid and main and mid[2] - main[4] >= 3
                and main[1] - 0.5 < mid[1] < main[3] + 0.5):
            w[1], w[2] = mid[1], (main[4] + mid[2]) / 2
    lay["words"] = words
    return lay


def render(lay: dict, width: int = 300, panel: bool = True, side_labels: bool = True, map_alpha: int = 215,
           height: int | None = None) -> Image.Image:
    S = 3
    W = int(width) * S
    H = int(height or width) * S
    k = W / 930.0
    g = lay["grid"]
    R, C = len(g), len(g[0])
    margin = (120 if side_labels else 24) * k
    t = min((W - 2 * margin) / C, (H - 2 * margin) / R)
    ox, oy = (W - C * t) / 2, (H - R * t) / 2
    px = lambda x, y: (ox + x * t, oy + y * t)
    ts = text_scale(R, C)

    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(out)
    if panel:
        dr.rectangle((0, 0, W - 1, H - 1), fill=(0, 0, 0, 120))

    hard = Image.new("L", (W, H), 0)
    hd = ImageDraw.Draw(hard)
    for r, row in enumerate(g):
        for c, ch in enumerate(row):
            if ch == "#":
                hd.rectangle((ox + c * t, oy + r * t, ox + (c + 1) * t, oy + (r + 1) * t), fill=255)
    indoor = bool(lay.get("walls"))
    rad = max(2.0, min(48 * k, (0.25 if indoor else 0.85) * t))
    mask = hard.filter(ImageFilter.GaussianBlur(rad * 0.55)).point(lambda v: 255 if v > 127 else 0)
    mask = mask.filter(ImageFilter.GaussianBlur(1.2 * S))
    fill = Image.new("RGBA", (W, H), (0, 0, 0, map_alpha))
    out.alpha_composite(Image.composite(fill, Image.new("RGBA", (W, H), (0, 0, 0, 0)), mask))

    m = np.asarray(mask).astype(np.int16)
    line_w = max(1, int(5 * k))
    edge = Image.fromarray(np.clip(np.asarray(mask.filter(ImageFilter.MaxFilter(2 * line_w + 1))).astype(np.int16) - m,
                                   0, 255).astype(np.uint8))
    glow = edge.filter(ImageFilter.GaussianBlur(7 * k)).point(lambda v: int(v * 0.55))
    white = Image.new("RGBA", (W, H), WHITE)
    out.paste(white, (0, 0), glow)
    out.paste(white, (0, 0), edge.filter(ImageFilter.GaussianBlur(0.8 * S)))

    # indoor walls
    if lay.get("walls"):
        wl = Image.new("L", (W, H), 0)
        wd = ImageDraw.Draw(wl)
        ww = max(2, int(4.2 * k))
        for pl in lay["walls"]:
            pts = [px(pl[i], pl[i + 1]) for i in range(0, len(pl) - 1, 2)]
            if len(pts) > 1:
                wd.line(pts, fill=255, width=ww, joint="curve")
                for p in (pts[0], pts[-1]):
                    wd.ellipse((p[0] - ww / 2, p[1] - ww / 2, p[0] + ww / 2, p[1] + ww / 2), fill=255)
        wl = Image.fromarray(np.minimum(np.asarray(wl), np.asarray(mask)))
        out.paste(Image.new("RGBA", (W, H), (235, 235, 235, 255)), (0, 0), wl.filter(ImageFilter.GaussianBlur(0.6 * S)))

    stroke = max(1, int(round(3.8 * k)))

    def text(xy, s, size, vertical=False, fill=WHITE, spacing=0):
        f = font(max(6, int(size)))
        if vertical:
            tw = int(dr.textlength(s, font=f)) + 4 * stroke
            th = int(f.size * 1.35) + 4 * stroke
            lab = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            ImageDraw.Draw(lab).text((tw / 2, th / 2), s, font=f, fill=fill, anchor="mm", stroke_width=stroke,
                                     stroke_fill=INK)
            lab = lab.rotate(-90, expand=True, resample=Image.BICUBIC)
            out.alpha_composite(lab, (int(xy[0] - lab.width / 2), int(xy[1] - lab.height / 2)))
            return
        dr.multiline_text(xy, s, font=f, fill=fill, anchor="mm", align="center", spacing=spacing,
                          stroke_width=stroke, stroke_fill=INK)

    for rm in lay.get("rooms", []):
        s = rm[0].replace(" ", "\n") if len(rm[0]) > 9 else rm[0]
        text(px(rm[1], rm[2]), s, 24 * k * ts, fill=(255, 255, 255, 150))

    # structures
    box_w = max(1, int(5.5 * k))
    rects = []
    for b in lay.get("boxes", []):
        lab, x0, y0, x1, y1 = b[:5]
        a, c = px(x0, y0), px(x1, y1)
        rects.append((a[0], a[1], c[0], c[1]))
        ind = lay.get("shack_indent") if lab == "S" else None
        if ind:
            x0_, y0_, x1_, y1_ = a[0], a[1], c[0], c[1]
            q = (x1_ - x0_) * 0.3
            if ind == "left":
                poly = [(x0_, y0_), (x1_, y0_), (x1_, y1_), (x0_, y1_), (x0_, y0_ + (y1_ - y0_) * 0.62), (x0_ + q, y0_ + (y1_ - y0_) * 0.62), (x0_ + q, y0_ + (y1_ - y0_) * 0.38), (x0_, y0_ + (y1_ - y0_) * 0.38)]
            elif ind == "right":
                poly = [(x0_, y0_), (x1_, y0_), (x1_, y0_ + (y1_ - y0_) * 0.38), (x1_ - q, y0_ + (y1_ - y0_) * 0.38), (x1_ - q, y0_ + (y1_ - y0_) * 0.62), (x1_, y0_ + (y1_ - y0_) * 0.62), (x1_, y1_), (x0_, y1_)]
            elif ind == "top":
                poly = [(x0_, y0_), (x0_ + (x1_ - x0_) * 0.38, y0_), (x0_ + (x1_ - x0_) * 0.38, y0_ + q), (x0_ + (x1_ - x0_) * 0.62, y0_ + q), (x0_ + (x1_ - x0_) * 0.62, y0_), (x1_, y0_), (x1_, y1_), (x0_, y1_)]
            else:
                poly = [(x0_, y0_), (x1_, y0_), (x1_, y1_), (x0_ + (x1_ - x0_) * 0.62, y1_), (x0_ + (x1_ - x0_) * 0.62, y1_ - q), (x0_ + (x1_ - x0_) * 0.38, y1_ - q), (x0_ + (x1_ - x0_) * 0.38, y1_), (x0_, y1_)]
            dr.polygon(poly, fill=(0, 0, 0, 255), outline=WHITE, width=box_w)
        else:
            dr.rectangle((a[0], a[1], c[0], c[1]), fill=(0, 0, 0, 255), outline=WHITE, width=box_w)
        bw, bh = c[0] - a[0], c[1] - a[1]
        vert = len(b) > 5 and b[5] == "v"
        lng, sht = (bh, bw) if vert else (bw, bh)
        cap = (78 if lab in ("M", "S") else 50) * k * ts
        def fit(s_, along, across, lines=1):
            z = min(cap, across * 0.62 / lines)
            while z > 6 and max(dr.textlength(q, font=font(int(z))) for q in s_.split("\n")) + 2 * stroke > along - 3 * box_w:
                z *= 0.94
            return z
        size = fit(lab, lng, sht)
        mid_ = ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
        if "/" in lab:                        # 2S/HOP: two short lines read better than one long one
            two = lab.replace("/", "\n")
            z2 = fit(two, bw, bh, 2)
            if z2 > size:
                text(mid_, two, z2, spacing=int(-2 * k))
                continue
        text(mid_, lab, size, vertical=vert)

    for w in lay.get("words", []):
        s = w[0].replace(" ", "\n")
        text(px(w[1], w[2]), s, (26 if indoor else 34) * k * ts, spacing=int(-4 * k))

    for mk_ in lay.get("marks", []):
        text(px(mk_[1], mk_[2]), mk_[0], 84 * k * ts)

    # numbers: one standard size, one standard small size near structures
    big = 76 * k * ts
    near = NEAR_PX * k
    mk = np.asarray(mask) > 127

    def bbox(cx, cy, s, size):
        f = font(max(6, int(size)))
        l, tp, r, bt = f.getbbox(s, anchor="mm", stroke_width=stroke)
        return cx + l, cy + tp, cx + r, cy + bt

    def hits(bb, pad):
        return [rc for rc in rects if bb[0] < rc[2] + pad and bb[2] > rc[0] - pad and bb[1] < rc[3] + pad and bb[3] > rc[1] - pad]

    for n in lay.get("numbers", []):
        s = str(n[0])
        cx, cy = px(n[1], n[2])
        size = big * (n[3] if len(n) > 3 else 1.0)
        if hits(bbox(cx, cy, s, size), near):
            size = min(size, big * SMALL)
        for _ in range(40):                      # still touching a box? slide away from it
            hh = hits(bbox(cx, cy, s, size), 3 * k)
            if not hh:
                break
            rc = hh[0]
            bb = bbox(cx, cy, s, size)
            moves = [(rc[2] + 3 * k - bb[0], 0), (rc[0] - 3 * k - bb[2], 0), (0, rc[3] + 3 * k - bb[1]), (0, rc[1] - 3 * k - bb[3])]
            def ok(mv):
                x, y = int(cx + mv[0]), int(cy + mv[1])
                return 0 <= y < H and 0 <= x < W and mk[y, x]
            moves.sort(key=lambda mv: (not ok(mv), abs(mv[0]) + abs(mv[1])))
            cx, cy = cx + moves[0][0], cy + moves[0][1]
        text((cx, cy), s, size)

    if side_labels:
        rows = np.nonzero(mk.any(axis=1))[0]
        cols = np.nonzero(mk.any(axis=0))[0]
        top_, bot_, left_, right_ = rows.min(), rows.max(), cols.min(), cols.max()
        side = 30 * k
        text((W / 2, top_ / 2), "TOP", side)
        text((W / 2, (H + bot_) / 2), "BOTTOM", side)
        f = font(int(side))
        yy = int(H / 2)
        row = np.nonzero(mk[yy])[0]
        for word, x_out, inner in (("LEFT", left_ / 2, row.min() if len(row) else left_),
                                   ("RIGHT", (W + right_) / 2, row.max() if len(row) else right_)):
            tw = dr.textlength(word, font=f) + 4 * stroke
            gap = inner - left_ if word == "LEFT" else right_ - inner
            if gap > tw + 30 * k and not indoor:
                x = (left_ + inner) / 2 if word == "LEFT" else (inner + right_) / 2
                text((x, yy), word, side)
            else:
                th = int(f.size * 1.4) + 4 * stroke
                lab = Image.new("RGBA", (int(tw) + 8, th), (0, 0, 0, 0))
                ImageDraw.Draw(lab).text(((tw + 8) / 2, th / 2), word, font=f, fill=WHITE, anchor="mm",
                                         stroke_width=stroke, stroke_fill=INK)
                lab = lab.rotate(90 if word == "LEFT" else -90, expand=True, resample=Image.BICUBIC)
                out.alpha_composite(lab, (int(x_out - lab.width / 2), int(yy - lab.height / 2)))
    return out.resize((int(width), int(height or width)), Image.LANCZOS)


def render_floors(lays: list, width: int = 300, panel: bool = True, layout: str = "stack") -> Image.Image:
    """Two (or more) floors in the same square box as a one-floor map, each labelled.
    layout "stack": one above the other. "diagonal": first floor top-left, second bottom-right, labels in
    the empty corners - suits diamond-shaped maps (The Game)."""
    W = int(width)
    if layout == "diagonal" and len(lays) == 2:
        return _floors_diagonal(lays, W, panel)
    k = W / 300.0
    pad, lab_h, gap = 8 * k, 16 * k, 6 * k
    subs = []
    for lay in lays:
        R, C = len(lay["grid"]), len(lay["grid"][0])
        im = render(lay, W, panel=False, side_labels=False, height=max(1, int(W * R / C)))
        bb = im.getbbox() or (0, 0, im.width, im.height)
        subs.append((lay.get("label", ""), im.crop(bb)))
    sc = min(1.0, (W - 2 * pad) / max(s.width for _, s in subs))
    # keep the whole stack in the same square box as a one-floor map, so it doesn't cover the screen
    room = W - 2 * pad - lab_h * len(subs) - gap * (len(subs) - 1)
    sc = min(sc, room / max(1, sum(s.height for _, s in subs)))
    subs = [(l, s.resize((max(1, int(s.width * sc)), max(1, int(s.height * sc))), Image.LANCZOS)) for l, s in subs]
    H = int(pad * 2 + sum(lab_h + s.height for _, s in subs) + gap * (len(subs) - 1))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 120 if panel else 0))
    dr = ImageDraw.Draw(out)
    f = font(max(6, int(11 * k)))
    y = pad
    for label, s_ in subs:
        dr.text((W / 2, y + lab_h / 2), label, font=f, fill=WHITE, anchor="mm", stroke_width=max(1, int(k)), stroke_fill=INK)
        y += lab_h
        out.alpha_composite(s_, (int((W - s_.width) / 2), int(y)))
        y += s_.height + gap
    return out


def _floors_diagonal(lays: list, W: int, panel: bool) -> Image.Image:
    k = W / 300.0
    d = int(W * 0.62)
    m = int(W * 0.02)
    out = Image.new("RGBA", (W, W), (0, 0, 0, 120 if panel else 0))
    dr = ImageDraw.Draw(out)
    f = font(max(6, int(11 * k)))
    spots = [((m, m), (W * 0.80, W * 0.10)), ((W - m - d, W - m - d), (W * 0.20, W * 0.90))]
    for lay, (xy, lab_xy) in zip(lays, spots):
        R, C = len(lay["grid"]), len(lay["grid"][0])
        im = render(lay, W, panel=False, side_labels=False, height=max(1, int(W * R / C)))
        im = im.crop(im.getbbox() or (0, 0, im.width, im.height))
        sc = min(d / im.width, d / im.height)
        im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.LANCZOS)
        out.alpha_composite(im, (int(xy[0] + (d - im.width) / 2), int(xy[1] + (d - im.height) / 2)))
        dr.multiline_text(lab_xy, lay.get("label", "").replace(" ", "\n"), font=f, fill=WHITE, anchor="mm",
                          align="center", stroke_width=max(1, int(k)), stroke_fill=INK)
    return out


def render_map(key: str, width: int = 300, panel: bool = True) -> Image.Image:
    from .callout_data import MAPS
    from .clock_layouts import OVERRIDES
    try:
        from .clock_auto import AUTO
    except ImportError:
        AUTO = {}
    from .clock_layouts import SHACK_INDENT
    d = MAPS[key]
    from .clock_layouts import NUDGE
    over = dict(OVERRIDES.get(key) or AUTO.get(key, {}), _key=key)
    if key in NUDGE:
        mv = NUDGE[key]
        over["_words_fixed"] = any(not k_.isdigit() for k_ in mv)
        for f in ("numbers", "words"):
            if f in over:
                over[f] = [[e[0], *mv[e[0]], *e[3:]] if e[0] in mv else e for e in over[f]]
    if d.get("floors"):
        fo = over.get("floors", [{}] * len(d["floors"]))
        from .clock_layouts import FLOOR_LAYOUT
        return render_floors([build(f, o) for f, o in zip(d["floors"], fo)], width, panel,
                             FLOOR_LAYOUT.get(key, "stack"))
    lay = build(d, over)
    lay["shack_indent"] = SHACK_INDENT.get(key)
    return render(lay, width, panel)
