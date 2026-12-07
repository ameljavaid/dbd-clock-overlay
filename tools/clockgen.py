"""Clock callouts on the grid / edge-map system.

For each map:
  * edge band   - 5% of the map's size (square root of its area) round the inside of the border: edge-map,
                  no numbers in it.
  * grid        - squares of ~7 m (0.9 of a wiki 8 m square) inside the band; numbers sit on grid corners
                  (where four squares meet).
  * ring        - a line running round the map at one distance from the border (two squares in from the
                  band, less on small or narrow maps). The 12 numbers go round this ring evenly spaced, in
                  the order and rotation of the community (Hens) callout map, each nudged a little towards
                  where Hens puts it, then snapped to the nearest grid corner at that same distance.
Main / Shack / landmarks are added afterwards (stage 2).
"""
import json, math
import numpy as np, cv2

FINAL = json.load(open('/home/claude/hens/final.json'))
BAND_K, CELL, PX = 0.05, 0.9, 20


def _in(g, x, y):
    r, c = int(math.floor(y)), int(math.floor(x))
    return 0 <= r < len(g) and 0 <= c < len(g[0]) and g[r][c] == '#'


class Geo:
    def __init__(self, g):
        self.g = g; self.R, self.C = len(g), len(g[0])
        self.area = sum(row.count('#') for row in g)
        self.band = BAND_K * math.sqrt(self.area)
        R, C = self.R, self.C
        m = np.zeros((R * PX + 2 * PX, C * PX + 2 * PX), np.uint8)
        for r, row in enumerate(g):
            for c, ch in enumerate(row):
                if ch == '#':
                    m[PX + r * PX:PX + (r + 1) * PX, PX + c * PX:PX + (c + 1) * PX] = 255
        self.m = m
        self.dist = cv2.distanceTransform(m, cv2.DIST_C, 3) / PX       # square (Chebyshev) distance to the border
        nx = round((C - 2 * self.band) / CELL); ny = round((R - 2 * self.band) / CELL)
        self.xs = [self.band + (C - 2 * self.band) * i / nx for i in range(nx + 1)]
        self.ys = [self.band + (R - 2 * self.band) * j / ny for j in range(ny + 1)]
        self.step = min((C - 2 * self.band) / nx, (R - 2 * self.band) / ny)

    def d(self, x, y):
        i, j = int(round(PX + y * PX)), int(round(PX + x * PX))
        if not (0 <= i < self.dist.shape[0] and 0 <= j < self.dist.shape[1]):
            return 0.0
        return float(self.dist[i, j])

    def ring(self, T):
        mask = (self.dist >= T).astype(np.uint8)
        cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cs = [c for c in cs if cv2.contourArea(c) > (PX * 0.5) ** 2]
        return cs

    def corners(self):
        return [(x, y) for x in self.xs[1:-1] for y in self.ys[1:-1]]


def ring_points(geo, T):
    cs = geo.ring(T)
    to = lambda p: ((p[0] - PX) / PX, (p[1] - PX) / PX)
    if not cs:
        return None, 0
    if len(cs) == 1:
        pts = [to(p) for p in cs[0][:, 0, :]]
    else:                       # ring split by a neck: walk the pieces in order round the map's centre
        pts = []
        cx, cy = geo.C / 2, geo.R / 2
        pieces = sorted(cs, key=lambda c: -math.atan2(-(c[:, 0, 1].mean() / PX - 1 - cy), c[:, 0, 0].mean() / PX - 1 - cx))
        for c in pieces:
            pts += [to(p) for p in c[:, 0, :]]
    return pts, len(cs)


def hens_numbers(name):
    f = FINAL[name]; g = f['grid']; R, C = len(g), len(g[0])
    return {int(t): (x * C, y * R) for t, x, y in f['labels'] if t.isdigit()}


def generate(name, overrides=None):
    f = FINAL[name]; g = f['grid']
    geo = Geo(g)
    ov = overrides or {}
    T0 = ov.get('T', geo.band + 2 * geo.step)
    # largest ring distance that still gives one ring long enough for 12 numbers ~2 squares apart
    T = T0
    while T > geo.band + 0.6:
        pts, n = ring_points(geo, T)
        if pts and n == 1 and len(pts) / PX > 12 * 1.9:
            break
        T -= 0.15
    pts, n = ring_points(geo, T)
    seg = [math.dist(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    cum = np.concatenate([[0], np.cumsum(seg)]); L = cum[-1]
    at = lambda s: pts[int(np.searchsorted(cum, s % L, side='right') - 1) % len(pts)]
    hens = hens_numbers(name)
    proj = {}
    for h, (x, y) in hens.items():
        i = min(range(len(pts)), key=lambda i: (pts[i][0] - x) ** 2 + (pts[i][1] - y) ** 2)
        proj[h] = cum[i]
    circ = lambda a, b: (a - b + L / 2) % L - L / 2
    best = None
    for sign in (1, -1):
        for s0 in np.linspace(0, L, 360, endpoint=False):
            err = sum(circ(s0 + sign * (h % 12) * L / 12, s) ** 2 for h, s in proj.items())
            if best is None or err < best[0]:
                best = (err, sign, s0)
    _, sign, s0 = best
    nudge = ov.get('nudge', 0.1)
    want = {}
    for h in range(1, 13):
        s = s0 + sign * (h % 12) * L / 12
        if h in proj:
            s += max(-nudge * L / 12, min(nudge * L / 12, circ(proj[h], s)))
        want[h] = at(s)
    # snap to grid corners: same distance from the border (T), outside the band, clear of each other
    cand = [(x, y, geo.d(x, y)) for x, y in geo.corners()]
    cand = [c for c in cand if c[2] >= geo.band + 0.55]
    placed = {}
    order = sorted(range(1, 13), key=lambda h: 0 if h in (12, 3, 6, 9) else 1)
    for h in order:
        wx, wy = ov.get('at', {}).get(str(h), want[h])
        best = None
        for x, y, dd in cand:
            mv = math.hypot(x - wx, y - wy)
            if mv > 2.2:
                continue
            if any(math.hypot(x - a, y - b) < 1.75 for a, b in placed.values()):
                continue
            sc = abs(dd - T) * 2.2 + mv
            if best is None or sc < best[0]:
                best = (sc, x, y)
        if best:
            placed[h] = (best[1], best[2])
    nums = [[str(h), round(float(placed[h][0]), 3), round(float(placed[h][1]), 3)] for h in sorted(placed)]
    return dict(grid=g, numbers=nums, T=T, band=geo.band, cells=(geo.xs, geo.ys), rings=n, geo=geo)


# ---------------------------------------------------------------- side-based layout (the one we use)
SIDES = ('u', 'r', 'd', 'l')


def side_segments(geo, T):
    """The inset line T in from the border, split into straight runs, each tagged with the wall it faces."""
    mask = (geo.dist >= T).astype(np.uint8)
    cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    segs = {s: [] for s in SIDES}
    for c in cs:
        if cv2.contourArea(c) < (PX * 0.5) ** 2:
            continue
        p = [((q[0] - PX) / PX, (q[1] - PX) / PX) for q in c[:, 0, :]]
        for i in range(len(p)):
            a, b = p[i], p[(i + 1) % len(p)]
            if math.dist(a, b) < 0.3:
                continue
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            if abs(a[1] - b[1]) < 0.08:           # horizontal run: faces up or down
                side = 'u' if geo.d(mx, my - 0.3) < geo.d(mx, my + 0.3) else 'd'
                segs[side].append((min(a[0], b[0]), max(a[0], b[0]), a[1]))
            elif abs(a[0] - b[0]) < 0.08:         # vertical run
                side = 'l' if geo.d(mx - 0.3, my) < geo.d(mx + 0.3, my) else 'r'
                segs[side].append((min(a[1], b[1]), max(a[1], b[1]), a[0]))
    return segs


def side_points(segs, side, n, trim, reach=None, trims=(0, 0)):
    """n points for one wall: spread evenly across the wall's full width (or height), each set on the
    inset line of whichever part of that wall is outermost there - so on stepped maps the numbers step
    with the outline, and a wall's numbers are evenly spaced across it."""
    runs = [r for r in segs[side] if r[1] - r[0] > 0.2]
    if not runs or n == 0:
        return []
    lo = min(r[0] for r in runs) + trim + trims[0]; hi = max(r[1] for r in runs) - trim - trims[1]
    outer = min if side in ('u', 'l') else max
    rev = side in ('d', 'l')
    out = []
    for i in range(n):
        f = (i + 0.5) / n
        v = hi - (hi - lo) * f if rev else lo + (hi - lo) * f
        cov = [r for r in runs if r[0] - 0.05 <= v <= r[1] + 0.05]
        if cov:
            k = outer(r[2] for r in cov)
        else:
            near = min(runs, key=lambda r: max(r[0] - v, 0, v - r[1]))
            v = min(max(v, near[0]), near[1]); k = near[2]
        out.append((v, k) if side in ('u', 'd') else (k, v))
    return out


def layout_sides(name, ov=None):
    ov = ov or {}
    f = FINAL[name]; g = f['grid']; geo = Geo(g)
    T = ov.get('T', geo.band + 2 * geo.step)
    segs = side_segments(geo, T)
    counts = ov.get('counts', {'u': 3, 'r': 3, 'd': 3, 'l': 3})
    trim = ov.get('trim', 0.4)
    tr = {s: [0.0, 0.0] for s in SIDES}
    gap = ov.get('gap', 2.0)
    for _ in range(40):
        per = {s: side_points(segs, s, counts[s], trim, None, tuple(tr[s])) for s in SIDES}
        clash = False
        order = [(s, i) for s in SIDES for i in range(len(per[s]))]
        for a in range(len(order)):
            for b in range(a + 1, len(order)):
                (sa, ia), (sb, ib) = order[a], order[b]
                if sa == sb:
                    continue
                if math.dist(per[sa][ia], per[sb][ib]) < gap:
                    clash = True
                    # shrink the clashing end of the longer wall (the end nearest the shared corner)
                    span = lambda s_: (max(r[1] for r in segs[s_]) - min(r[0] for r in segs[s_])) - sum(tr[s_])
                    pick = [(sa, ia)] if span(sa) >= span(sb) else [(sb, ib)]
                    for s_, i_ in pick:
                        n_ = len(per[s_])
                        end = 1 if i_ >= n_ / 2 else 0
                        if s_ in ('d', 'l'):
                            end = 1 - end
                        tr[s_][end] += 0.15
        if not clash:
            break
    slots = [p for s in SIDES for p in per[s]]
    # 12 slots clockwise from the top-left; which number takes slot 0 (11 normally) from the Hens map
    hens = hens_numbers(name)
    best = None
    for shift in range(-3, 4):
        lab = [str((10 + i + shift) % 12 + 1) for i in range(len(slots))]
        err = sum(math.dist(slots[i], hens[int(lab[i])]) ** 2 for i in range(len(slots)) if int(lab[i]) in hens)
        if best is None or err < best[0]:
            best = (err, shift)
    shift = ov.get('shift', best[1])
    labels = [str((10 + i + shift) % 12 + 1) for i in range(len(slots))]
    # snap to grid corners: one value per straight run so a wall's numbers stay in line
    snapx = lambda v: min(geo.xs[1:-1], key=lambda q: abs(q - v))
    snapy = lambda v: min(geo.ys[1:-1], key=lambda q: abs(q - v))
    nums = []
    for lab, (x, y) in zip(labels, slots):
        if lab in ov.get('drop', []):
            continue
        x, y = ov.get('at', {}).get(lab, (x, y))
        nums.append([lab, round(float(snapx(x)), 3), round(float(snapy(y)), 3)])
    return dict(grid=g, numbers=nums, T=T, band=geo.band, cells=(geo.xs, geo.ys), geo=geo, segs=segs)


# ---------------------------------------------------------------- v3: rectangle frame + steps
def frame_layout(name, ov=None):
    """Fit a clock 'frame' to the map: each wall's line sits T in from its outermost long stretch of wall.
    3 numbers per wall, spread evenly between the two neighbouring walls' lines (ends a sixth of the span in).
    Where a number lands in a notch, it slides straight inward until it is T clear of the border again.
    Rotation (which number is at the top-left) defaults to the normal clock; maps the community numbers
    differently get 'shift'. Every number snaps to a grid corner."""
    ov = ov or {}
    f = FINAL[name]; g = f['grid']; geo = Geo(g)
    T = ov.get('T', geo.band + 2 * geo.step)
    segs = side_segments(geo, T)
    line = {}
    for s in SIDES:
        runs = [r for r in segs[s] if r[1] - r[0] >= ov.get('minrun', 2.5)] or segs[s]
        line[s] = (min if s in ('u', 'l') else max)(r[2] for r in runs)
    line.update(ov.get('line', {}))
    counts = ov.get('counts', {'u': 3, 'r': 3, 'd': 3, 'l': 3})
    end = ov.get('end', 1 / 6)
    pts = []
    for s in SIDES:
        a, b = (line['l'], line['r']) if s in ('u', 'd') else (line['u'], line['d'])
        n = counts[s]
        e = ov.get('ends', {}).get(s, end)
        for i in range(n):
            f_ = e + (1 - 2 * e) * (i / (n - 1) if n > 1 else 0.5)
            if s in ('d', 'l'):
                f_ = 1 - f_
            v = a + (b - a) * f_
            x, y = (v, line[s]) if s in ('u', 'd') else (line[s], v)
            # slide inward until clear of the border by T
            dx, dy = {'u': (0, 1), 'd': (0, -1), 'l': (1, 0), 'r': (-1, 0)}[s]
            k = 0
            while geo.d(x, y) < T - 0.05 and k < 80:
                x += dx * 0.1; y += dy * 0.1; k += 1
            pts.append((s, x, y))
    shift = ov.get('shift', 0)
    snapx = lambda v: min(geo.xs[1:-1], key=lambda q: abs(q - v))
    snapy = lambda v: min(geo.ys[1:-1], key=lambda q: abs(q - v))
    nums = []
    for i, (s, x, y) in enumerate(pts):
        lab = str((10 + i + shift) % 12 + 1)
        if lab in ov.get('drop', []):
            continue
        if lab in ov.get('at', {}):
            x, y = ov['at'][lab]
        nums.append([lab, round(float(snapx(x)), 3), round(float(snapy(y)), 3)])
    return dict(grid=g, numbers=nums, T=T, band=geo.band, cells=(geo.xs, geo.ys), geo=geo, line=line)


def box_layout(name, ov=None):
    """Clock frame from the map's bounding box: walls D in from each side (D grows with map size), 3 numbers
    per wall spread evenly between the neighbouring walls (ends a sixth in). A number that lands in a notch
    slides straight inward until it is D clear of the border. Then snap to grid corners."""
    ov = ov or {}
    f = FINAL[name]; g = f['grid']; geo = Geo(g); R, C = geo.R, geo.C
    D = ov.get('D', 0.17 * math.sqrt(geo.area))
    line = {'u': D, 'd': R - D, 'l': D, 'r': C - D}
    line.update(ov.get('line', {}))
    counts = ov.get('counts', {'u': 3, 'r': 3, 'd': 3, 'l': 3})
    pts = []
    for s in SIDES:
        a, b = (line['l'], line['r']) if s in ('u', 'd') else (line['u'], line['d'])
        a, b = ov.get('span', {}).get(s, (a, b))
        n = counts[s]; e = ov.get('ends', {}).get(s, 1 / 6)
        for i in range(n):
            f_ = e + (1 - 2 * e) * (i / (n - 1) if n > 1 else 0.5)
            if s in ('d', 'l'):
                f_ = 1 - f_
            v = a + (b - a) * f_
            x, y = (v, line[s]) if s in ('u', 'd') else (line[s], v)
            dx, dy = {'u': (0, 1), 'd': (0, -1), 'l': (1, 0), 'r': (-1, 0)}[s]
            k = 0
            while geo.d(x, y) < D - 0.05 and k < 120:
                x += dx * 0.1; y += dy * 0.1; k += 1
            pts.append((x, y))
    shift = ov.get('shift', 0)
    snapx = lambda v: min(geo.xs[1:-1], key=lambda q: abs(q - v))
    snapy = lambda v: min(geo.ys[1:-1], key=lambda q: abs(q - v))
    nums = []
    for i, (x, y) in enumerate(pts):
        lab = str((10 + i + shift) % 12 + 1)
        if lab in ov.get('drop', []):
            continue
        x, y = ov.get('at', {}).get(lab, (x, y))
        nums.append([lab, round(float(snapx(x)), 3), round(float(snapy(y)), 3)])
    return dict(grid=g, numbers=nums, T=D, band=geo.band, cells=(geo.xs, geo.ys), geo=geo)
