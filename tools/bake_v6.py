"""Bake v6 callouts into src/dbd_clock_overlay/callout_data.py.

Stage 1 (clock_v6.N): numbers placed by hand, snapped to grid corners clear of the edge band.
Stage 2 (boxes_v6.B): Main / Shack / landmarks at real size; a number the box covers or crowds is dropped
(the box stands in for it). Area words (MID, TOP MID, ...) keep their community spot, nudged onto the
nearest free grid corner.
"""
import importlib, json, math, pprint, sys
sys.path.insert(0, '/home/claude/hens'); sys.path.insert(0, '/home/claude/dbd-clock-overlay/src')
import clockgen, clock_v6, boxes_v6
importlib.reload(clock_v6); importlib.reload(boxes_v6)

OUT = '/home/claude/dbd-clock-overlay/src/dbd_clock_overlay/callout_data.py'
WORDS = ('MID', 'TOP MID', 'BOT MID', 'C|H', 'TCB', 'WT', 'GARDEN', 'UFO', 'TV')


def snap(geo, x, y, need=1.95):
    xs = sorted(geo.xs[1:-1], key=lambda q: abs(q - x))[:2]
    ys = sorted(geo.ys[1:-1], key=lambda q: abs(q - y))[:2]
    c = [(a, b) for a in xs for b in ys]
    ok = [p for p in c if geo.d(*p) >= need]
    p = min(ok, key=lambda p: math.dist(p, (x, y))) if ok else max(c, key=lambda p: geo.d(*p))
    return round(float(p[0]), 3), round(float(p[1]), 3)


def covers(b, x, y, mx=0.65, my=0.55):
    _, x0, y0, x1, y1 = b
    return x0 - mx <= x <= x1 + mx and y0 - my <= y <= y1 + my


def layout(name, old):
    g = clockgen.FINAL[name]['grid']
    geo = clockgen.Geo(g)
    R, C = geo.R, geo.C
    boxes = []
    for kind, cx, cy, w, h in boxes_v6.B.get(name, []):
        m = geo.band + 0.25            # keep boxes inside the edge band's inner line
        cx = min(max(cx, w / 2 + m), C - w / 2 - m); cy = min(max(cy, h / 2 + m), R - h / 2 - m)
        boxes.append([kind, round(cx - w / 2, 3), round(cy - h / 2, 3), round(cx + w / 2, 3), round(cy + h / 2, 3)])
    pts = {k: snap(geo, x, y, min(1.95, geo.d(x, y) - 0.05)) for k, (x, y) in clock_v6.N[name].items()}
    if name == 'Treatment Theatre':   # narrow corridors: keep the hand spots (already on grid corners or between)
        pts = {k: (x, y) for k, (x, y) in clock_v6.N[name].items()}
    nums = []
    free = lambda k, x, y: (not any(covers(b, x, y) for b in boxes) and geo.d(x, y) >= 1.9 and
                            all(math.dist((x, y), q) >= 1.75 for kk, q in pts.items() if kk != k))
    for k in list(pts):
        x, y = pts[k]
        if any(covers(b, x, y) for b in boxes):
            # a box is in the way: slide along the wall (one or two grid squares) if that clears it,
            # otherwise the box stands in for this number
            best = None
            for xi in geo.xs[1:-1]:
                for yi in geo.ys[1:-1]:
                    dd = math.dist((xi, yi), (x, y))
                    same_line = abs(xi - x) < 0.05 or abs(yi - y) < 0.05
                    if dd <= 1.0 and same_line and abs(geo.d(xi, yi) - geo.d(x, y)) < 0.5 and free(k, xi, yi):
                        if best is None or dd < best[0]:
                            best = (dd, xi, yi)
            if not best:
                del pts[k]
                continue
            pts[k] = (round(float(best[1]), 3), round(float(best[2]), 3))
    nums = [[k, x, y] for k, (x, y) in pts.items()]
    words = []
    taken = [(x, y) for _, x, y in nums]
    for w in sorted(old.get('words', []), key=lambda w: w[0] == 'MID'):
        if w[0] not in WORDS or w[0] in boxes_v6.DROPW.get(name, []):
            continue
        best = None
        for xi in geo.xs[1:-1]:
            for yi in geo.ys[1:-1]:
                if geo.d(xi, yi) < geo.band + 0.9 or any(covers(b, xi, yi, 1.1, 0.6) for b in boxes):
                    continue
                if any(abs(xi - a) < 1.7 and abs(yi - b_) < 1.1 for a, b_ in taken):
                    continue
                if w[0] == 'MID':     # MID: the middle of the open space - as far as it can be from everything
                    gap = min([geo.d(xi, yi)] + [math.dist((xi, yi), q) for q in taken] +
                              [math.hypot(max(b[1] - xi, 0, xi - b[3]), max(b[2] - yi, 0, yi - b[4])) for b in boxes])
                    dd = -gap + 0.15 * math.dist((xi, yi), (C / 2, R / 2))
                else:
                    dd = math.dist((xi, yi), (w[1], w[2]))
                    if dd >= 2.4:
                        continue
                if best is None or dd < best[0]:
                    best = (dd, xi, yi)
        if best:
            words.append([w[0], round(float(best[1]), 3), round(float(best[2]), 3)])
            taken.append((best[1], best[2]))
    f = clockgen.FINAL[name]
    return dict(grid=g, indoor=False, slug=f['slug'], source=f['source'], numbers=nums, words=words, buildings=boxes,
                cells=[[round(float(v), 3) for v in geo.xs], [round(float(v), 3) for v in geo.ys]], band=round(geo.band, 3))


def main():
    from dbd_clock_overlay import callout_data as cd
    importlib.reload(cd)
    out = {}
    for name, old in cd.MAPS.items():
        if name in clock_v6.N and name not in ('Treatment Theatre', 'Hartshorne Mall'):
            out[name] = layout(name, old)
        else:
            out[name] = old            # indoor maps: rebuilt separately
    import os
    ind = '/home/claude/hens/indoor/indoor_final.json'
    if os.path.exists(ind):
        for name, d in json.load(open(ind)).items():
            out[name] = d                # indoor maps traced from blueprints, with floors
    head = ('"""Callout layouts, baked. Border and size: Dead by Daylight wiki map outlines (8 m per grid square).\n'
            'Numbers: placed by hand round each map like a clock, in the community callout areas (hens333.com/callouts),\n'
            'the same distance in from the border, on a fine grid inside an edge-map band. Main / Shack at real size\n'
            '(SamoelColt top-down renders as reference). Generated by tools/bake_callouts.py - edit the inputs."""\n\n'
            'SHOW_BUILDINGS = True\n\nMAPS = ')
    open(OUT, 'w').write(head + pprint.pformat(out, width=150, compact=True) + '\n')
    return out


if __name__ == '__main__':
    o = main()
    print(len(o))
