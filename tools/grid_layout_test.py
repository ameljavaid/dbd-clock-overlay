"""Experiment: split each map into a coarse grid (about 3 squares per cell) and put each clock number in the
centre of a cell on the map's outer ring. The numbering keeps each map's usual rotation (from the hand layout)."""
import math, sys
sys.path.insert(0, '/home/claude/dbd-clock-overlay/src'); sys.path.insert(0, '/home/claude/hens')
from dbd_clock_overlay import callout_data as cd
from hand_layouts import HAND

def cells_for(g, target=2.0):
    R, C = len(g), len(g[0])
    nx, ny = max(3, round(C / target)), max(3, round(R / target))
    xs = [C * i / nx for i in range(nx + 1)]; ys = [R * j / ny for j in range(ny + 1)]
    inside = {}
    for i in range(nx):
        for j in range(ny):
            tot = hit = 0
            for a in range(10):
                for b in range(10):
                    x = xs[i] + (xs[i+1]-xs[i]) * (a+.5)/10; y = ys[j] + (ys[j+1]-ys[j]) * (b+.5)/10
                    tot += 1; hit += g[int(y)][int(x)] == '#'
            inside[i, j] = hit / tot >= 0.55
    return xs, ys, inside

def layout(name):
    d = dict(cd.MAPS[name]); g = d['grid']
    xs, ys, inside = cells_for(g)
    nx, ny = len(xs)-1, len(ys)-1
    ring = [c for c in inside if inside[c] and any(not inside.get((c[0]+a, c[1]+b), False) for a, b in ((1,0),(-1,0),(0,1),(0,-1)))]
    cen = lambda c: ((xs[c[0]]+xs[c[0]+1])/2, (ys[c[1]]+ys[c[1]+1])/2)
    inner = [c for c in inside if inside[c]]
    mx = sum(cen(c)[0] for c in inner)/len(inner); my = sum(cen(c)[1] for c in inner)/len(inner)
    ang = lambda x, y: math.degrees(math.atan2(-(y-my), x-mx))
    # rotation the community uses on this map (Wretched Shop is turned): mean offset of the hand layout
    off = 0.0
    hl = HAND.get(name, {}).get('numbers', {})
    if hl:
        diffs = [((ang(*v) - (90 - 30*int(k))) + 180) % 360 - 180 for k, v in hl.items()]
        sx = sum(math.cos(math.radians(a)) for a in diffs); sy = sum(math.sin(math.radians(a)) for a in diffs)
        off = math.degrees(math.atan2(sy, sx))
        if abs(off) < 20: off = 0.0
    free = {c: ang(*cen(c)) for c in ring}
    nums = []
    pick = {}
    for h in range(1, 13):
        want = 90 - 30*h + off
        best = min(free, key=lambda c: abs((free[c]-want+180) % 360 - 180), default=None)
        if best is None: continue
        if abs((free[best]-want+180) % 360 - 180) > 22: continue
        pick[h] = best; del free[best]
    boxes = d['buildings']
    for h, c in sorted(pick.items()):
        x, y = cen(c)
        if any(min(b[3], xs[c[0]+1]) - max(b[1], xs[c[0]]) > 0.5 and min(b[4], ys[c[1]+1]) - max(b[2], ys[c[1]]) > 0.5 for b in boxes):
            continue      # Main / Shack sits in this square: the box stands in for the number
        nums.append([str(h), round(x, 3), round(y, 3)])
    # MID: the inner cell nearest the centre that isn't on the ring and has no box
    taken = set(pick.values())
    mids = [c for c in inner if c not in taken and c not in ring] or [c for c in inner if c not in taken]
    words = [w for w in d['words'] if w[0] not in ('MID', 'TOP MID', 'BOT MID')]
    if mids:
        c = min(mids, key=lambda c: (cen(c)[0]-mx)**2 + (cen(c)[1]-my)**2)
        if not any(xs[c[0]] <= (b[1]+b[3])/2 <= xs[c[0]+1] and ys[c[1]] <= (b[2]+b[4])/2 <= ys[c[1]+1] for b in boxes):
            words.append(['MID', *map(lambda v: round(v, 3), cen(c))])
    d.update(numbers=nums, words=words, cells=(xs[1:-1], ys[1:-1]))
    return d
