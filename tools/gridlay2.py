"""Grid callouts, test 2. A 1-square band round the inside of the border is edge-map; inside it the map is
split into squares of one fixed real size (so bigger maps get more squares). Each clock number from the
hand layout moves to the centre of the square it falls in. Main / Shack boxes replace numbers they cover."""
import math, sys
sys.path.insert(0, '/home/claude/dbd-clock-overlay/src'); sys.path.insert(0, '/home/claude/hens')
from dbd_clock_overlay import callout_data as cd
import importlib, hand_layouts
importlib.reload(hand_layouts)
BAND_K = 0.05   # edge-map band = 5% of the map's size (square root of its area), in metres via 8 m squares
CELL = 1.6      # target size of one callout square, in grid squares (~13 m)
BAND = 0.7

def _in(g, x, y):
    r, c = int(math.floor(y)), int(math.floor(x))
    return 0 <= r < len(g) and 0 <= c < len(g[0]) and g[r][c] == '#'

def inner(g, x, y):
    return all(_in(g, x + BAND * math.cos(a) * 0.999, y + BAND * math.sin(a) * 0.999) for a in [i * math.pi / 8 for i in range(16)]) and _in(g, x, y)

def layout(name, cell=CELL):
    global BAND
    d = dict(cd.MAPS[name]); g = d['grid']; R, C = len(g), len(g[0])
    BAND = BAND_K * math.sqrt(sum(row.count('#') for row in g))     # ~0.6-0.7 squares (5 m) on these maps
    pts = [((i + .5) / 4, (j + .5) / 4) for i in range(C * 4) for j in range(R * 4)]
    ins = [p for p in pts if inner(g, *p)]
    x0, x1 = min(p[0] for p in ins) - .125, max(p[0] for p in ins) + .125
    y0, y1 = min(p[1] for p in ins) - .125, max(p[1] for p in ins) + .125
    nx, ny = max(2, round((x1 - x0) / cell)), max(2, round((y1 - y0) / cell))
    xs = [x0 + (x1 - x0) * i / nx for i in range(nx + 1)]; ys = [y0 + (y1 - y0) * j / ny for j in range(ny + 1)]
    cells = {}
    for i in range(nx):
        for j in range(ny):
            sm = [(xs[i] + (xs[i+1]-xs[i]) * (a+.5)/8, ys[j] + (ys[j+1]-ys[j]) * (b+.5)/8) for a in range(8) for b in range(8)]
            cells[i, j] = sum(inner(g, *p) for p in sm) / 64 >= 0.5
    cen = lambda c: ((xs[c[0]] + xs[c[0]+1]) / 2, (ys[c[1]] + ys[c[1]+1]) / 2)
    boxes = d['buildings']
    blocked = {c for c in cells if any(min(b[3], xs[c[0]+1]) - max(b[1], xs[c[0]]) > 0.35 * (xs[1]-xs[0]) and
                                       min(b[4], ys[c[1]+1]) - max(b[2], ys[c[1]]) > 0.35 * (ys[1]-ys[0]) for b in boxes)}
    free = [c for c in cells if cells[c]]
    hl = hand_layouts.HAND[name]['numbers']
    # numbers claim their square in order of how cleanly they sit in it; a box in the square wins
    order = sorted(hl.items(), key=lambda kv: min((cen(c)[0]-kv[1][0])**2 + (cen(c)[1]-kv[1][1])**2 for c in free))
    taken, nums = set(), []
    for k, (x, y) in order:
        c = min(free, key=lambda c: (cen(c)[0]-x)**2 + (cen(c)[1]-y)**2)
        if c in blocked: continue
        if c in taken:   # square already used: the nearest free square close by, else drop the number
            vert = min(x - x0, x1 - x) < min(y - y0, y1 - y)     # on a side wall: may only slide up/down, else left/right
            alt = [q for q in free if q not in taken and q not in blocked and
                   ((q[0] == c[0] and abs(q[1]-c[1]) == 1) if vert else (q[1] == c[1] and abs(q[0]-c[0]) == 1))]
            if not alt: continue
            c = min(alt, key=lambda q: (cen(q)[0]-x)**2 + (cen(q)[1]-y)**2)
        taken.add(c); nums.append([k, *map(lambda v: round(v, 3), cen(c))])
    words = []
    for w in d['words']:
        c = min(free, key=lambda c: (cen(c)[0]-w[1])**2 + (cen(c)[1]-w[2])**2)
        if w[0] in ('MID', 'TOP MID', 'BOT MID'):
            if c in taken or c in blocked:
                continue
            taken.add(c); words.append([w[0], *map(lambda v: round(v, 3), cen(c))])
        else:
            words.append(w)
    d.update(numbers=nums, words=words, cells=(xs, ys), band=BAND)
    return d
