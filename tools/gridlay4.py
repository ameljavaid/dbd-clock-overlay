"""Grid callouts, test 5. Start from the hand layout (clock spacing, rows and columns already right), draw
the whole clock in towards the middle of the map (so numbers cover areas, not the edge), then snap each
number to the centre of its square on a fine ~8 m grid inside the edge band. A number that would land on
Main or Shack keeps its old spot."""
import math, sys
sys.path.insert(0, '/home/claude/dbd-clock-overlay/src'); sys.path.insert(0, '/home/claude/hens')
from dbd_clock_overlay import callout_data as cd
import importlib, hand_layouts
importlib.reload(hand_layouts)
BAND_K, CELL, PULL = 0.05, 0.9, 0.82

def _in(g, x, y):
    r, c = int(math.floor(y)), int(math.floor(x))
    return 0 <= r < len(g) and 0 <= c < len(g[0]) and g[r][c] == '#'

def layout(name, pull=PULL):
    d = dict(cd.MAPS[name]); g = d['grid']; R, C = len(g), len(g[0])
    band = BAND_K * math.sqrt(sum(row.count('#') for row in g))
    nx = round((C - 2 * band) / CELL); ny = round((R - 2 * band) / CELL)
    xs = [band + (C - 2 * band) * i / nx for i in range(nx + 1)]
    ys = [band + (R - 2 * band) * j / ny for j in range(ny + 1)]
    snap = lambda v, a: min(((a[i] + a[i + 1]) / 2 for i in range(len(a) - 1)), key=lambda q: abs(q - v))
    hl = hand_layouts.HAND[name]['numbers']
    cx = (min(v[0] for v in hl.values()) + max(v[0] for v in hl.values())) / 2
    cy = (min(v[1] for v in hl.values()) + max(v[1] for v in hl.values())) / 2
    boxes = d['buildings']
    hit = lambda x, y: any(b[1] - 0.5 <= x <= b[3] + 0.5 and b[2] - 0.45 <= y <= b[4] + 0.45 for b in boxes)
    nums, used = [], set()
    for k, (x, y) in hl.items():
        p = (snap(cx + (x - cx) * pull, xs), snap(cy + (y - cy) * pull, ys))
        if hit(*p) or not _in(g, *p) or p in used:
            p = (snap(x, xs), snap(y, ys))
            if hit(*p) or p in used:
                continue
        used.add(p); nums.append([k, round(float(p[0]), 3), round(float(p[1]), 3)])
    # each number sits one square in from the last square on its wall(s), in line with its neighbours
    cx_c = [(xs[i] + xs[i + 1]) / 2 for i in range(len(xs) - 1)]
    cy_c = [(ys[i] + ys[i + 1]) / 2 for i in range(len(ys) - 1)]
    ok = lambda x, y: _in(g, x, y) and all(_in(g, x + band * math.cos(a), y + band * math.sin(a))
                                           for a in [i * math.pi / 4 for i in range(8)]) and \
        all(_in(g, x + 0.45 * CELL * sx, y + 0.45 * CELL * sy) for sx in (-1, 1) for sy in (-1, 1))
    def run(x, y, dx, dy):
        k_ = 0.0
        while _in(g, x + dx * (k_ + .05), y + dy * (k_ + .05)): k_ += .05
        return k_
    near = 3.6
    for n in nums:
        x, y = n[1], n[2]
        l, r_, u_, d_ = run(x, y, -1, 0), run(x, y, 1, 0), run(x, y, 0, -1), run(x, y, 0, 1)
        row = [c for c in cx_c if ok(c, y)]
        col = [c for c in cy_c if ok(x, c)]
        nx_, ny_ = x, y
        if min(l, r_) <= min(u_, d_):          # its own wall is a side wall: set the column
            if len(row) >= 4 and min(l, r_) < near:
                nx_ = row[1] if l < r_ else row[-2]
        elif len(col) >= 4 and min(u_, d_) < near:   # top or bottom wall: set the row
            ny_ = col[1] if u_ < d_ else col[-2]
        crowd = any(m is not n and math.hypot(m[1] - nx_, m[2] - ny_) < 1.5 * CELL for m in nums)
        if not hit(nx_, ny_) and not crowd:
            n[1], n[2] = round(float(nx_), 3), round(float(ny_), 3)
    for k, (x, y) in hand_layouts.HAND[name].get('grid', {}).items():   # hand fixes, snapped to the grid
        nums = [n for n in nums if n[0] != k] + [[k, round(float(snap(x, xs)), 3), round(float(snap(y, ys)), 3)]]
    # sit each number where four squares meet: half a square from its square's centre, towards the middle
    mx_, my_ = C / 2, R / 2
    hx, hy = (C - 2 * band) / nx / 2, (R - 2 * band) / ny / 2
    for n in nums:
        fx, fy = abs(n[1] - mx_) / C, abs(n[2] - my_) / R
        side, topb = fx > fy * 0.8, fy > fx * 0.8           # corners count as both
        nx_ = n[1] + ((hx if n[1] < mx_ else -hx) if side else hx)   # in from a side wall; else all the same way
        ny_ = n[2] + ((hy if n[2] < my_ else -hy) if topb else hy)
        if not hit(nx_, ny_):
            n[1], n[2] = round(float(nx_), 3), round(float(ny_), 3)
    for k, (x, y) in hand_layouts.HAND[name].get('final', {}).items():   # last hand touches, on grid corners
        nums = [n for n in nums if n[0] != k] + [[k, x, y]]
    nums = [n for n in nums if n[0] not in hand_layouts.HAND[name].get('drop', [])]
    # every number the same distance from the border, and never in the edge band: each moves to the
    # nearby grid corner whose distance to the border is closest to the target
    def edge_dist(x, y):      # straight-line distance to the nearest wall, left / right / up / down
        def rn(dx, dy):
            k = 0.0
            while _in(g, x + dx * (k + .05), y + dy * (k + .05)): k += .05
            return k
        return min(rn(-1, 0), rn(1, 0), rn(0, -1), rn(0, 1))
    step_x, step_y = (C - 2 * band) / nx, (R - 2 * band) / ny
    target = band + 2 * min(step_x, step_y)            # two squares in from the edge band
    gx, gy = xs[1:-1], ys[1:-1]
    pins = set(hand_layouts.HAND[name].get('pin', []))
    placed = [(n[1], n[2]) for n in nums if n[0] in pins]
    for n in nums:
        if n[0] in pins: continue
        i0 = min(range(len(gx)), key=lambda i: abs(gx[i] - n[1])); j0 = min(range(len(gy)), key=lambda j: abs(gy[j] - n[2]))
        best = None
        for i in range(max(0, i0 - 2), min(len(gx), i0 + 3)):
            for j in range(max(0, j0 - 2), min(len(gy), j0 + 3)):
                x, y = gx[i], gy[j]
                if not _in(g, x, y) or hit(x, y): continue
                e = edge_dist(x, y)
                if e < band + 0.6: continue
                if any(math.hypot(x - a, y - b) < 1.6 for a, b in placed): continue
                score = abs(e - target) * 4 + math.hypot(x - n[1], y - n[2])
                if best is None or score < best[0]: best = (score, x, y)
        if best:
            n[1], n[2] = round(float(best[1]), 3), round(float(best[2]), 3)
        placed.append((n[1], n[2]))
    words = []
    for w in d['words']:
        words.append([w[0], round(float(snap(w[1], xs)), 3), round(float(snap(w[2], ys)), 3)] if 'MID' in w[0] else w)
    d.update(numbers=nums, words=words, cells=(xs, ys), band=band)
    return d
