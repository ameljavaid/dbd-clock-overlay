"""Generate clock-number positions for maps without a hand layout -> src/dbd_clock_overlay/clock_auto.py

The 12 numbers go round a line set in from the map's edge (past the edge-map band), equally spaced by
distance along that line, 12 at the top centre, clockwise. A number that lands on a structure slides along
the line to the nearest clear spot. MID goes in the most open spot near the middle; TOP MID / BOT MID
(long vertical maps only) in the most open spots of the top and bottom halves.
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage
from skimage import measure

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from dbd_clock_overlay.callout_data import MAPS          # noqa: E402
from dbd_clock_overlay.clock_style import build           # noqa: E402

RES = 10


def auto(lay, inset_k=1.0):
    g = lay["grid"]
    R, C = len(g), len(g[0])
    m = np.kron(np.array([[ch == "#" for ch in row] for row in g], dtype=float), np.ones((RES, RES)))
    m = np.pad(m, RES)
    m = (ndimage.gaussian_filter(m, RES * 0.5) > 0.5)[RES:-RES, RES:-RES]   # rounded corners like the drawing
    dist = ndimage.distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1] / RES
    inset = 1.05 * (max(R, C) / 12) ** 0.7 * inset_k
    cs = measure.find_contours(dist, inset)
    if not cs:
        return None
    ct = (max(cs, key=len)[:, ::-1] + 0.5) / RES                                  # (x, y) grid units
    if np.allclose(ct[0], ct[-1]):
        ct = ct[:-1]
    # clockwise on screen (y down) == positive shoelace
    a = np.sum(ct[:, 0] * np.roll(ct[:, 1], -1) - np.roll(ct[:, 0], -1) * ct[:, 1])
    if a < 0:
        ct = ct[::-1]
    ys, xs = np.nonzero(m)
    cx, cy = xs.mean() / RES, ys.mean() / RES
    ang = np.arctan2(ct[:, 1] - cy, ct[:, 0] - cx)
    start = int(np.argmin(np.abs(np.angle(np.exp(1j * (ang + np.pi / 2))))))
    ct = np.roll(ct, -start, axis=0)
    seg = np.r_[0, np.cumsum(np.hypot(*np.diff(np.vstack([ct, ct[:1]]), axis=0).T))]
    L = seg[-1]
    boxes = [b[1:5] for b in lay["boxes"]]
    hr = 0.55 * (max(R, C) / 12) ** 0.7                                   # glyph half-size in squares

    def blocked(p):
        return any(b[0] - hr * 1.5 < p[0] < b[2] + hr * 1.5 and b[1] - hr * 1.2 < p[1] < b[3] + hr * 1.2 for b in boxes)

    def at(s):
        s %= L
        i = np.searchsorted(seg, s, side="right") - 1
        i = min(i, len(ct) - 1)
        f = (s - seg[i]) / max(1e-9, seg[i + 1] - seg[i])
        return ct[i] + f * (ct[(i + 1) % len(ct)] - ct[i])

    nums, svals = [], []
    step = L / 12
    gap = 2.3 * hr
    for k in range(12):
        s0 = k * step
        cand = sorted(np.linspace(s0 - step * 0.45, s0 + step * 0.45, 61), key=lambda v: abs(v - s0))
        def good(v, need_gap=True):
            p = at(v)
            if blocked(p):
                return False
            if need_gap and nums:
                q = np.array(nums[-1][1:3])
                if np.hypot(*(p - q)) < gap:
                    return False
            if need_gap and k == 11:
                q = np.array(nums[0][1:3])
                if np.hypot(*(p - q)) < gap:
                    return False
            return True
        v = next((v for v in cand if good(v)), None)
        if v is None:                       # nothing meets the spacing: take the clear spot furthest from its neighbours
            def room(v):
                p = at(v)
                qs = [np.array(nums[-1][1:3])] if nums else []
                if k == 11:
                    qs.append(np.array(nums[0][1:3]))
                return min([np.hypot(*(p - q)) for q in qs] or [9])
            clear = [v for v in cand if good(v, False)]
            v = max(clear, key=room) if clear else s0
        p = at(v)
        svals.append(v)
        nums.append([str(12 if k == 0 else k), round(float(p[0]), 2), round(float(p[1]), 2)])

    # open-space words
    free = m.copy()
    for b in boxes:
        free[int(b[1] * RES):int(np.ceil(b[3] * RES)), int(b[0] * RES):int(np.ceil(b[2] * RES))] = False
    for n in nums:
        x, y = n[1] * RES, n[2] * RES
        r = int(hr * RES * 1.3)
        free[max(0, int(y - r)):int(y + r), max(0, int(x - r)):int(x + r)] = False
    fd = ndimage.distance_transform_edt(free) / RES

    def spot(y0, y1):
        sub = fd.copy()
        yy, xx = np.mgrid[0:sub.shape[0], 0:sub.shape[1]] / RES
        sub[(yy < y0) | (yy > y1)] = 0
        score = sub - 0.12 * np.hypot(xx - cx, (yy - (y0 + y1) / 2))
        j = np.unravel_index(np.argmax(score), score.shape)
        r = int(1.4 * RES * (max(R, C) / 12) ** 0.7)
        fd[max(0, j[0] - r):j[0] + r, max(0, j[1] - 2 * r):j[1] + 2 * r] = 0      # keep the next word clear of it
        return round(j[1] / RES, 2), round(j[0] / RES, 2)

    words = []
    have = {w[0] for w in lay["words"]}
    vertical = R >= 1.25 * C
    for w in lay["words"]:
        if w[0] not in ("MID", "TOP MID", "BOT MID"):
            words.append(w)
    if "MID" in have or not have:
        words.append(["MID", *spot(cy - R * 0.18, cy + R * 0.18)])
    if vertical and ("TOP MID" in have or "BOT MID" in have):
        words.append(["TOP MID", *spot(R * 0.18, cy - R * 0.12)])
        words.append(["BOT MID", *spot(cy + R * 0.12, R * 0.82)])
    return nums, words


if __name__ == "__main__":
    from dbd_clock_overlay.clock_layouts import OVERRIDES, EXTRA_BOXES
    out = {}
    for key, d in MAPS.items():
        if key in OVERRIDES or d.get("indoor"):
            continue
        lay = build(d, {"boxes": EXTRA_BOXES[key] + [b for b in build(d)["boxes"]]} if key in EXTRA_BOXES else None)
        r = auto(lay)
        if r:
            out[key] = {"numbers": r[0], "words": r[1]}
    p = ROOT / "src" / "dbd_clock_overlay" / "clock_auto.py"
    p.write_text('"""Generated by tools/autoclock.py - clock numbers for maps without a hand layout."""\n\nAUTO = '
                 + json.dumps(out, indent=1) + "\n")
    print(len(out), "maps")
