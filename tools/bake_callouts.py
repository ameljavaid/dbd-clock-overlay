"""Turns the traced callout positions into the final 'clock' layout for every map and bakes the
result (in tile units) into the app's callout_data.py, so the app itself only has to draw."""
import sys, json, math, pprint
sys.path.insert(0, 'src')
from dbd_clock_overlay import render as r
from PIL import Image, ImageDraw, ImageFilter
import numpy as np, cv2

BOX = 300; PADDING = 10; INSET = 26; NUM = 19; S = 4; SEP = 12
MIDS = ('MID', 'TOP MID', 'BOT MID')


def layout(name, d, log):
    g = d['grid']; R, C = len(g), len(g[0])
    tile = (BOX - 2 * PADDING) / max(C, R); t = tile * S
    Wd = Hd = BOX * S
    ox = (Wd - C * t) / 2; oy = (Hd - R * t) / 2
    px = lambda x, y: (ox + x * t, oy + y * t)
    hard = Image.new('L', (Wd, Hd), 0); hd = ImageDraw.Draw(hard)
    for yy, row in enumerate(g):
        for xx, ch in enumerate(row):
            if ch == '#': hd.rectangle((ox + xx * t, oy + yy * t, ox + (xx + 1) * t, oy + (yy + 1) * t), fill=255)
    mask = hard.filter(ImageFilter.GaussianBlur(max(2, int(t * 0.38)))).point(lambda v: 255 if v >= 128 else 0)
    m = (np.asarray(mask) > 127).astype(np.uint8)
    dist, lab = cv2.distanceTransformWithLabels(m, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    zy, zx = np.nonzero(m == 0); near = np.zeros((lab.max() + 1, 2)); near[lab[m == 0]] = np.stack([zx, zy], 1)
    soft = cv2.GaussianBlur(m.astype(np.float32), (0, 0), t * 0.6); gy, gx = np.gradient(soft)
    dr = ImageDraw.Draw(Image.new('L', (8, 8)))
    f = r.font(NUM * S, True); fw = r.font(int(NUM * 0.5) * S, True)
    box = lambda font, txt, x, y: dr.textbbox((x, y), txt, font=font, anchor='mm')
    I = INSET * S

    def inside(x, y):
        xi, yi = int(x), int(y)
        return 0 <= xi < Wd and 0 <= yi < Hd and m[yi, xi]

    def solve(x, y):                       # move along the border normal until the centre is INSET from the border
        xi, yi = int(min(Wd - 1, max(0, x))), int(min(Hd - 1, max(0, y)))
        nx, ny = gx[yi, xi], gy[yi, xi]; L = math.hypot(nx, ny); reach = 2.5 * t
        if L < 1e-6:
            qx, qy = near[lab[yi, xi]]; nx, ny = x - qx, y - qy; L = math.hypot(nx, ny) or 1; reach = max(reach, dist[yi, xi] + t)
        nx, ny = nx / L, ny / L; best = None
        for k in range(-int(reach), int(reach)):
            X, Y = x + nx * k, y + ny * k
            if not inside(X, Y): continue
            sc = abs(dist[int(Y), int(X)] - I) + abs(k) * 0.002
            if best is None or sc < best[0]: best = (sc, X, Y)
        return (best[1], best[2]) if best else (x, y)

    def ray(x, y, dx, dy):
        k = 0
        while True:
            xx, yy = int(x + dx * k), int(y + dy * k)
            if not (0 <= xx < Wd and 0 <= yy < Hd) or not m[yy, xx]: return k
            k += 1

    nums = []; words = []; orig = []
    for txt, u, v in d['labels']:
        x, y = px(u * C, v * R)
        if txt.isdigit():
            if not inside(x, y):
                II = np.indices(m.shape); yy, xx = np.unravel_index(np.argmin(np.where(m > 0, (II[0] - y) ** 2 + (II[1] - x) ** 2, 1e12)), m.shape); x, y = float(xx), float(yy)
            X, Y = solve(x, y); nums.append([txt, X, Y]); orig.append((x, y))
        elif not any(b[0] == txt and b[1] <= u <= b[3] and b[2] <= v <= b[4] for b in d['buildings']):
            words.append([txt, x, y])

    # ---- which straight border does each number follow? ----
    cands = []
    for (txt, X, Y), (x0, y0) in zip(nums, orig):
        c = []
        for side, dx, dy in (('l', -1, 0), ('r', 1, 0), ('u', 0, -1), ('d', 0, 1)):
            k = ray(x0, y0, dx, dy)
            coord = (x0 + dx * k - ox) / t if dx else (y0 + dy * k - oy) / t
            if abs(coord - round(coord)) < 0.3: c.append(((side, round(coord)), k))
        if c:
            kmin = min(k for _, k in c)
            c = [kc for kc in c if kc[1] <= kmin + 8 * S and kc[1] <= 3.2 * t]
        cands.append(c)
    from collections import Counter
    cnt = Counter(key for c in cands for key, _ in c)

    def runs(side, line):
        idx = []
        n = R if side in 'lr' else C
        for i in range(n):
            if side == 'l': ok = line < C and g[i][line] == '#' and (line == 0 or g[i][line - 1] != '#')
            elif side == 'r': ok = line > 0 and g[i][line - 1] == '#' and (line == C or g[i][line] != '#')
            elif side == 'u': ok = line < R and g[line][i] == '#' and (line == 0 or g[line - 1][i] != '#')
            else: ok = line > 0 and g[line - 1][i] == '#' and (line == R or g[line][i] != '#')
            if ok: idx.append(i)
        out = []
        for i in idx:
            if out and out[-1][1] == i - 1: out[-1][1] = i
            else: out.append([i, i])
        return out

    segs = {}                                   # (side, line, run start) -> list of number indices
    for i, c in enumerate(cands):
        if not c: continue
        for (side, line), _ in sorted(c, key=lambda kc: (-cnt[kc[0]], kc[1])):
            rr = runs(side, line)
            if not rr: continue
            along = ((orig[i][1] - oy) if side in 'lr' else (orig[i][0] - ox)) / t
            run = min(rr, key=lambda ab: 0 if ab[0] <= along <= ab[1] + 1 else min(abs(along - ab[0]), abs(along - ab[1] - 1)))
            if not (run[0] - 0.6 <= along <= run[1] + 1.6): continue
            segs.setdefault((side, line, run[0], run[1]), []).append(i); break

    # ---- every straight: its numbers evenly spread, end ones the same distance from their corners ----
    info = {}
    for (side, line, a0, a1), idx in segs.items():
        o = oy if side in 'lr' else ox
        a, b = o + a0 * t + I, o + (a1 + 1) * t - I
        if b < a: a = b = (a + b) / 2
        perp = (ox if side in 'lr' else oy) + line * t + (I if side in 'lu' else -I)
        info[(side, line, a0, a1)] = (a, b, perp)
    def endpt(key, which):
        a, b, perp = info[key]; v = a if which == 0 else b
        return (perp, v) if key[0] in 'lr' else (v, perp)
    for key, idx in segs.items():
        side = key[0]; a, b, perp = info[key]
        ax = 2 if side in 'lr' else 1
        n = len(idx)
        vals = sorted(int(nums[i][0]) % 12 for i in idx)          # clockwise order, wherever the run of numbers wraps past 12
        gaps = [((vals[(q + 1) % n] - vals[q]) % 12 or 12, q) for q in range(n)]
        start = vals[(max(gaps)[1] + 1) % n] if n > 1 else vals[0]
        idx.sort(key=lambda i: (int(nums[i][0]) % 12 - start) % 12)
        if side in 'dl': idx.reverse()
        e = [0.0, 0.0]
        for w in (0, 1):
            p = endpt(key, w)
            for k2 in segs:
                if k2 == key or (k2[0] in 'lr') == (side in 'lr'): continue
                if any(math.hypot(p[0] - q[0], p[1] - q[1]) < 8 * S for q in (endpt(k2, 0), endpt(k2, 1))): e[w] = 0.7071
        for j, i in enumerate(idx):
            if n == 1 and not (e[0] or e[1]): v = (a + b) / 2
            else: v = a + (b - a) * (j + e[0]) / max(1e-6, (n - 1 + e[0] + e[1]))
            nums[i][ax] = v; nums[i][3 - ax] = perp
    grouped = {i for idx in segs.values() for i in idx}

    # ---- numbers on corners / steps keep their inset spot, sliding only to keep their distance from the others ----
    def bb(i): return box(f, nums[i][0], nums[i][1], nums[i][2])
    def close(i, j, sp):
        a = bb(i); b = bb(j)
        return a[2] > b[0] - sp and a[0] < b[2] + sp and a[3] > b[1] - sp and a[1] < b[3] + sp
    for i in range(len(nums)):
        if i in grouped: continue
        x, y = nums[i][1], nums[i][2]
        xi, yi = int(x), int(y); nx, ny = gx[yi, xi], gy[yi, xi]; L = math.hypot(nx, ny)
        if L < 1e-6:
            qx, qy = near[lab[yi, xi]]; nx, ny = x - qx, y - qy; L = math.hypot(nx, ny) or 1
        tx, ty = -ny / L, nx / L; done = False
        for sp in (SEP * S, SEP * S * 0.5, 0):
            for k in [0] + [s_ * j for j in range(1, 24) for s_ in (1, -1)]:
                X, Y = solve(x + tx * k * 3 * S, y + ty * k * 3 * S)
                nums[i][1], nums[i][2] = X, Y
                if inside(X, Y) and not any(close(i, j, sp) for j in range(len(nums)) if j != i and (j in grouped or j < i)):
                    done = True; break
            if done: break
        if not done: nums[i][1], nums[i][2] = solve(x, y)
    for _ in range(40):          # anything still touching is eased apart, each back toward where it was traced
        moved = False
        for i in range(len(nums)):
            for j in range(i):
                if close(i, j, 4 * S):
                    vx, vy = orig[i][0] - orig[j][0], orig[i][1] - orig[j][1]; L = math.hypot(vx, vy) or 1
                    for q, sg in ((i, 1), (j, -1)):
                        X, Y = nums[q][1] + sg * vx / L * S, nums[q][2] + sg * vy / L * S
                        if inside(X, Y) and dist[int(Y), int(X)] > 10 * S: nums[q][1], nums[q][2] = X, Y; moved = True
        if not moved: break
    for i in range(len(nums)):
        for j in range(i):
            if close(i, j, 2 * S): log.append(f'{name}: {nums[i][0]} and {nums[j][0]} touch')
        if not inside(nums[i][1], nums[i][2]): log.append(f'{name}: {nums[i][0]} outside')

    # ---- MID labels: centred in the space they are in ----
    def wbox(w): return box(fw, w[0], w[1], w[2])
    for w in words:
        if w[0] not in MIDS or not inside(w[1], w[2]): continue
        for _ in range(3):
            assets = [bb(i) for i in range(len(nums))] + [wbox(o) for o in words if o is not w] + [(*px(b[1] * C, b[2] * R), *px(b[3] * C, b[4] * R)) for b in d['buildings']]
            l, tp, rr, bt = wbox(w); x, y = w[1], w[2]
            Lb, Rb = x - ray(x, y, -1, 0), x + ray(x, y, 1, 0)
            Ub, Db = y - ray(x, y, 0, -1), y + ray(x, y, 0, 1)
            for a in assets:
                if a[3] > tp - 4 * S and a[1] < bt + 4 * S:
                    if a[2] <= x: Lb = max(Lb, a[2])
                    if a[0] >= x: Rb = min(Rb, a[0])
                if a[2] > l - 4 * S and a[0] < rr + 4 * S:
                    if a[3] <= y: Ub = max(Ub, a[3])
                    if a[1] >= y: Db = min(Db, a[1])
            nx_, ny_ = (Lb + Rb) / 2, (Ub + Db) / 2
            if inside(nx_, ny_): w[1], w[2] = nx_, ny_
    tt = lambda x, y: (round(float((x - ox) / t), 3), round(float((y - oy) / t), 3))
    return dict(grid=g, indoor=d.get('indoor', False), slug=d['slug'], source=d['source'],
                numbers=[[n[0], *tt(n[1], n[2])] for n in nums],
                words=[[w[0], *tt(w[1], w[2])] for w in words],
                buildings=[[b[0], round(b[1] * C, 3), round(b[2] * R, 3), round(b[3] * C, 3), round(b[4] * R, 3)] for b in d['buildings']])


if __name__ == '__main__':
    src = json.load(open('tools/callout_trace.json')); out = {}; log = []
    for name, d in src.items():
        try: out[name] = layout(name, d, log)
        except Exception as ex: log.append(f'{name}: FAILED {ex!r}')
    print('\n'.join(log)); print(len(out))
    head = '"""Callout layouts, baked. Border and size: Dead by Daylight wiki map outlines (8 m per grid square).\nCallout positions: traced from the community clock-callout maps (hens333.com/callouts), then spaced\nevenly along each straight like a clock face. All coordinates are in grid squares.\nGenerated by tools/bake_callouts.py - edit the inputs, not this file."""\n\nSHOW_BUILDINGS = False\n\nMAPS = '
    open('src/dbd_clock_overlay/callout_data.py', 'w').write(head + pprint.pformat(out, width=150, compact=True) + '\n')
