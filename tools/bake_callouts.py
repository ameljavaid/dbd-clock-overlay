import math
"""Turns the traced callout positions into the final 'clock' layout for every map and bakes the
result (in tile units) into the app's callout_data.py, so the app itself only has to draw."""
import sys, json, math, pprint
sys.path.insert(0, '/home/claude/dbd-clock-overlay/src')
from dbd_clock_overlay import render as r
from PIL import Image, ImageDraw, ImageFilter
import numpy as np, cv2

LEVEL_ROWS = True     # numbers along one side of the map share one line
BOX = 300; PADDING = 10; PADX = 21; INSET = 32; NUM = 19; S = 4; SEP = 12
BSIZE = 36; BGAP = 9     # every building box is the same square; its gap to the border
MIDS = ('MID', 'TOP MID', 'BOT MID')
# where the general rule (furthest from everything in its third of the map) isn't what players call
MID_RULES = {
    'Family Residence': {'TOP MID': ('below', 'M'), 'MID': ('between', '9', '3')},
}


def _inside(g, x, y):
    r, c = int(math.floor(y)), int(math.floor(x))
    return 0 <= r < len(g) and 0 <= c < len(g[0]) and g[r][c] == '#'


def _run(g, x, y, dx, dy):
    """Distance from (x, y) to the map edge going straight in one direction."""
    d = 0.0
    while _inside(g, x + dx * (d + 0.05), y + dy * (d + 0.05)): d += 0.05
    return d


ROLE = {'11': 'u', '12': 'u', '1': 'u', '2': 'r', '3': 'r', '4': 'r', '5': 'd', '6': 'd', '7': 'd', '8': 'l', '9': 'l', '10': 'l'}


def _wall(g, k, x, y, near=1.55, neck=6):
    run = {'l': _run(g, x, y, -1, 0), 'r': _run(g, x, y, 1, 0), 'u': _run(g, x, y, 0, -1), 'd': _run(g, x, y, 0, 1)}
    span = {'l': run['l'] + run['r'], 'r': run['l'] + run['r'], 'u': run['u'] + run['d'], 'd': run['u'] + run['d']}
    walls = [w for w in run if run[w] < near and span[w] >= neck]
    return set(walls)


def push_all(g, nums, boxes, gap=1.45):
    """Move numbers further into the map when it has room, so they name an area, not the edge.
    Each number moves straight away from its own border (a corner number: the border its clock
    position belongs to). Numbers on the same border move together by the same amount, so rows and
    columns stay lined up; the amount shrinks if it would crowd another number or a box."""
    full = min(1.0, max(0.0, (min(len(g), len(g[0])) - 8) * 0.25))
    out = {k: tuple(v) for k, v in nums.items()}
    if not full: return out
    side = {k: _wall(g, k, *v) for k, v in nums.items()}
    step = {'l': (1, 0), 'r': (-1, 0), 'u': (0, 1), 'd': (0, -1)}

    def clash_box(x, y):
        return any(max(x0 - x, 0, x - x1) < 0.9 and max(y0 - y, 0, y - y1) < 0.75 for x0, y0, x1, y1 in boxes)

    def clash(k, x, y):
        if any(math.hypot((x - a) * 0.8, y - b) < gap for o, (a, b) in out.items() if o != k): return True
        return any(max(x0 - x, 0, x - x1) < 0.9 and max(y0 - y, 0, y - y1) < 0.75 for x0, y0, x1, y1 in boxes)
    mv = {k: [0.0, 0.0] for k in nums}
    for k in nums:
        for w in side[k]:
            dx, dy = step[w]; mv[k][0] += dx * full; mv[k][1] += dy * full
    for ax in (1, 0):                              # a whole row (or column) moves together, or not at all
        lines = {}
        for k in nums: lines.setdefault(round(nums[k][ax] * 4), []).append(k)
        for ks in lines.values():
            vals = [mv[k][ax] for k in ks if mv[k][ax]]
            m = max(set(vals), key=vals.count) if vals and len(vals) * 2 >= len(ks) else 0.0
            if any(clash_box(*(nums[k][0] + (m if ax == 0 else mv[k][0]), nums[k][1] + (m if ax == 1 else mv[k][1]))) for k in ks if m): m = 0.0
            for k in ks: mv[k][ax] = m
    for k in nums: out[k] = (nums[k][0] + mv[k][0], nums[k][1] + mv[k][1])
    for ax in (0, 1):                              # numbers evenly spaced on a line stay evenly spaced
        lines = {}
        for k in nums: lines.setdefault(round(out[k][ax] * 4), []).append(k)
        for ks in lines.values():
            if len(ks) < 3: continue
            ks.sort(key=lambda k: out[k][1 - ax]); o = [nums[k][1 - ax] for k in ks]
            gaps = [b - a for a, b in zip(o, o[1:])]
            if max(gaps) - min(gaps) > 0.4: continue
            a, b = out[ks[0]][1 - ax], out[ks[-1]][1 - ax]
            for i, k in enumerate(ks):
                p = list(out[k]); p[1 - ax] = a + (b - a) * i / (len(ks) - 1); out[k] = tuple(p)
    out = {k: (round(v[0], 3), round(v[1], 3)) for k, v in out.items()}
    return out


def auto_mid(g, pts, boxes):
    """Centre of the biggest open space inside the map: as far as possible from every number, box and edge."""
    best, bp = -1, None
    R, C = len(g), len(g[0])
    for yi in range(int(R * 10)):
        for xi in range(int(C * 10)):
            x, y = (xi + 0.5) / 10, (yi + 0.5) / 10
            if not _inside(g, x, y): continue
            dm = min(_run(g, x, y, a, b) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))) * 1.4
            for px, py in pts: dm = min(dm, math.hypot((x - px) * 0.8, y - py))
            for x0, y0, x1, y1 in boxes: dm = min(dm, math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) + 0.5)
            if dm > best: best, bp = dm, (x, y)
    return bp


def layout(name, d, log):
    g = d['grid']; R, C = len(g), len(g[0])
    tile = (BOX - 2 * PADX) / max(C, R); t = tile * S     # margin on all four sides for TOP / RIGHT / BOTTOM / LEFT; t = tile * S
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

    while I > 16 * S:                      # narrow necks: come in less on that map so both sides stay usable
        if cv2.connectedComponents((dist >= I + 9 * S).astype(np.uint8))[0] - 1 == 1: break
        I -= S
    nums = []; words = []; orig = []
    for txt, u, v in d['labels']:
        x, y = px(u * C, v * R)
        if txt.isdigit():
            if not inside(x, y):
                II = np.indices(m.shape); yy, xx = np.unravel_index(np.argmin(np.where(m > 0, (II[0] - y) ** 2 + (II[1] - x) ** 2, 1e12)), m.shape); x, y = float(xx), float(yy)
            X, Y = solve(x, y); nums.append([txt, X, Y]); orig.append((x, y))
        elif not any(b[0] == txt and b[1] <= u <= b[3] and b[2] <= v <= b[4] for b in d['buildings']):
            words.append([txt, x, y])

    # ---- buildings: one fixed-size square each, centred on the building, kept off the border ----
    def rclear(x0, y0, x1, y1):
        best = 1e9
        for q in range(7):
            for a_, b_ in ((x0 + (x1 - x0) * q / 6, y0), (x0 + (x1 - x0) * q / 6, y1), (x0, y0 + (y1 - y0) * q / 6), (x1, y0 + (y1 - y0) * q / 6)):
                if not inside(a_, b_): return -1
                best = min(best, dist[int(b_), int(a_)])
        return best
    bx = []
    for kind, u0, v0, u1, v1 in d['buildings']:
        cx, cy = px((u0 + u1) / 2 * C, (v0 + v1) / 2 * R); h = BSIZE * S / 2
        x0, y0, x1, y1 = cx - h, cy - h, cx + h, cy + h
        for _ in range(int(4 * t)):
            c = rclear(x0, y0, x1, y1)
            if c >= BGAP * S: break
            if c < 0:
                cyx = np.argwhere(m).mean(0); dx = S * np.sign(cyx[1] - (x0 + x1) / 2); dy = S * np.sign(cyx[0] - (y0 + y1) / 2)
            else:
                _, dx, dy = max((rclear(x0 + ddx, y0 + ddy, x1 + ddx, y1 + ddy), ddx, ddy) for ddx, ddy in ((S, 0), (-S, 0), (0, S), (0, -S)))
            x0 += dx; x1 += dx; y0 += dy; y1 += dy
        bx.append((kind, x0, y0, x1, y1))
    for i_ in range(len(bx)):
        for j_ in range(i_):
            a_, b_ = bx[i_], bx[j_]
            if a_[3] > b_[1] and a_[1] < b_[3] and a_[4] > b_[2] and a_[2] < b_[4]: log.append(f'{name}: boxes {a_[0]} and {b_[0]} overlap')
    for _ in range(2):                                   # boxes nearly level / in line: make them exactly so
        for i_ in range(len(bx)):
            for j_ in range(i_):
                a_, b_ = list(bx[i_]), list(bx[j_])
                for lo, hi in ((2, 4), (1, 3)):
                    ca, cb = (a_[lo] + a_[hi]) / 2, (b_[lo] + b_[hi]) / 2
                    if 0 < abs(ca - cb) < 0.35 * t:
                        mid_ = (ca + cb) / 2
                        for q in (a_, b_):
                            dlt = mid_ - (q[lo] + q[hi]) / 2; q[lo] += dlt; q[hi] += dlt
                bx[i_], bx[j_] = tuple(a_), tuple(b_)
    dead = set()
    def bclash(i, padv=3 * S):
        l, tp, rr, bt = box(f, nums[i][0], nums[i][1], nums[i][2])
        return any(rr > x0 - padv and l < x1 + padv and bt > y0 - padv and tp < y1 + padv for _, x0, y0, x1, y1 in bx)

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

    # ---- clock face: the numbers sit on one line that follows the border, the same distance apart all the way round ----
    clock_ok = False
    cs_, _h = cv2.findContours((dist >= I).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if cs_ and len(nums) >= 6:
        cc = max(cs_, key=cv2.contourArea)[:, 0, :].astype(float)
        xs_, ys_ = cc[:, 0], cc[:, 1]
        if np.sum(xs_ * np.roll(ys_, -1) - np.roll(xs_, -1) * ys_) < 0: cc = cc[::-1]      # clockwise on screen
        seg = np.hypot(*(np.roll(cc, -1, 0) - cc).T); cum = np.r_[0, np.cumsum(seg)]; P = cum[-1]
        def at(sv):
            sv = sv % P; k_ = min(len(cc) - 1, int(np.searchsorted(cum, sv, side='right') - 1))
            fr = (sv - cum[k_]) / max(1e-9, seg[k_]); nxt = cc[(k_ + 1) % len(cc)]
            return cc[k_][0] + (nxt[0] - cc[k_][0]) * fr, cc[k_][1] + (nxt[1] - cc[k_][1]) * fr
        sv_ = [cum[int(np.argmin((cc[:, 0] - n_[1]) ** 2 + (cc[:, 1] - n_[2]) ** 2))] for n_ in nums]
        slot = [int(n_[0]) % 12 for n_ in nums]
        ang = [2 * math.pi * (a_ / P - b_ / 12) for a_, b_ in zip(sv_, slot)]
        s0 = P * math.atan2(sum(map(math.sin, ang)), sum(map(math.cos, ang))) / (2 * math.pi)
        res = [((a_ - (s0 + b_ * P / 12)) + P / 2) % P - P / 2 for a_, b_ in zip(sv_, slot)]
        if max(abs(r_) for r_ in res) <= 1.3 * P / 12:
            clock_ok = True
            for i, b_ in enumerate(slot):          # every number sits exactly on its clock slot - no sliding
                nums[i][1], nums[i][2] = at(s0 + b_ * P / 12)
                if bclash(i, 6 * S): dead.add(i)      # a building too close takes the number's place
            for i in sorted(dead):             # squeezed out: back in the gap between the two boxes beside where it was traced
                px_, py_ = nums[i][1], nums[i][2]; tx_, ty_ = orig[i]
                near2 = sorted(bx, key=lambda b_: ((b_[1] + b_[3]) / 2 - tx_) ** 2 + ((b_[2] + b_[4]) / 2 - ty_) ** 2)[:2]
                if len(near2) < 2: continue
                (_, a0, a1, a2, a3), (_, b0, b1, b2, b3) = near2
                mx_, my_ = ((a0 + a2) / 2 + (b0 + b2) / 2) / 2, ((a1 + a3) / 2 + (b1 + b3) / 2) / 2
                if math.hypot(mx_ - tx_, my_ - ty_) > 1.8 * t: continue          # the gap must be where the number belongs
                nums[i][1], nums[i][2] = mx_, my_
                ok = inside(mx_, my_) and dist[int(my_), int(mx_)] > 0.6 * I and not bclash(i, 6 * S)
                if ok:
                    l_, t_, r_, b_ = box(f, nums[i][0], mx_, my_)
                    for j, n_ in enumerate(nums):
                        if j == i or j in dead: continue
                        l2, t2, r2, b2 = box(f, n_[0], n_[1], n_[2])
                        if r_ > l2 - SEP * S and l_ < r2 + SEP * S and b_ > t2 - SEP * S and t_ < b2 + SEP * S: ok = False
                if ok: dead.discard(i); log.append(f'{name}: {nums[i][0]} placed between {near2[0][0]} and {near2[1][0]}')
                else: nums[i][1], nums[i][2] = px_, py_
            # rows: numbers along the same side of the map share one line (the innermost one, so all stay inside)
            if LEVEL_ROWS:
                sides = {}
                for i in range(len(nums)):
                    if i in dead: continue
                    xi_, yi_ = int(nums[i][1]), int(nums[i][2])
                    qx, qy = near[lab[yi_, xi_]]; vx, vy = nums[i][1] - qx, nums[i][2] - qy; L = math.hypot(vx, vy) or 1
                    vx, vy = vx / L, vy / L
                    sd = 't' if vy > 0.8 else 'b' if vy < -0.8 else 'l' if vx > 0.8 else 'r' if vx < -0.8 else None
                    if sd: sides.setdefault(sd, []).append(i)
                for sd, idx in sides.items():
                    if len(idx) < 2: continue
                    ax = 2 if sd in 'tb' else 1
                    vals = [nums[i][ax] for i in idx]
                    line = max(vals) if sd in 'tl' else min(vals)
                    for i in idx:
                        old = nums[i][ax]; nums[i][ax] = line
                        if not inside(nums[i][1], nums[i][2]) or bclash(i, 6 * S): nums[i][ax] = old
                # mirror pairs across the map share a height, like a clock face: 11/1, 10/2, 9/3, 8/4, 7/5
                idx_of = {nums[i][0]: i for i in range(len(nums)) if i not in dead}
                for a_n, b_n in (('11', '1'), ('10', '2'), ('9', '3'), ('8', '4'), ('7', '5')):
                    if a_n not in idx_of or b_n not in idx_of: continue
                    ia, ib = idx_of[a_n], idx_of[b_n]; ya, yb = nums[ia][2], nums[ib][2]
                    for yv in sorted({(ya + yb) / 2, ya, yb}, key=lambda v: abs(v - (ya + yb) / 2)):
                        nums[ia][2] = nums[ib][2] = yv
                        if all(inside(nums[q][1], nums[q][2]) and dist[int(nums[q][2]), int(nums[q][1])] >= 0.7 * I and not bclash(q, 6 * S) for q in (ia, ib)):
                            break
                    else:
                        nums[ia][2], nums[ib][2] = ya, yb
            segs = {}
        else:
            log.append(f'{name}: numbers do not run clockwise round the border; kept per-straight spacing')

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
        lane = 14 * S; padb = 15 * S; blocked = []
        for _, x0, y0, x1, y1 in bx:
            p0, p1 = (x0, x1) if side in 'lr' else (y0, y1)
            q0, q1 = (y0, y1) if side in 'lr' else (x0, x1)
            if p1 > perp - lane and p0 < perp + lane: blocked.append((q0 - padb, q1 + padb))
        free = [(a, b)]
        for q0, q1 in sorted(blocked):
            nf = []
            for f0, f1 in free:
                if q1 <= f0 or q0 >= f1: nf.append((f0, f1))
                else:
                    if q0 >= f0: nf.append((f0, q0))
                    if q1 <= f1: nf.append((q1, f1))
            free = nf
        buckets = {fr: [] for fr in free}
        for i in idx:
            o = orig[i][1] if side in 'lr' else orig[i][0]
            if not free: dead.add(i); continue          # no room between the building and the border: the building is the callout
            fr = min(free, key=lambda fr: 0 if fr[0] <= o <= fr[1] else min(abs(o - fr[0]), abs(o - fr[1])))
            buckets[fr].append(i)
        for (fa, fb), mem in buckets.items():
            n2 = len(mem)
            e0 = e[0] if fa == a else 0.0; e1 = e[1] if fb == b else 0.0
            for j, i in enumerate(mem):
                if n2 == 1 and not (e0 or e1): v = (fa + fb) / 2
                else: v = fa + (fb - fa) * (j + e0) / max(1e-6, (n2 - 1 + e0 + e1))
                nums[i][ax] = v; nums[i][3 - ax] = perp
    grouped = set(range(len(nums))) if clock_ok else {i for idx in segs.values() for i in idx}

    # ---- numbers on corners / steps keep their inset spot, sliding only to keep their distance from the others ----
    def bb(i): return box(f, nums[i][0], nums[i][1], nums[i][2])
    def close(i, j, sp):
        if i in dead or j in dead: return False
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
                if inside(X, Y) and not bclash(i) and not any(close(i, j, sp) for j in range(len(nums)) if j != i and (j in grouped or j < i)):
                    done = True; break
            if done: break
        if not done:
            nums[i][1], nums[i][2] = solve(x, y)
            if bclash(i): dead.add(i)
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
        if i not in dead and bclash(i, 0): dead.add(i)
        if i not in dead and not inside(nums[i][1], nums[i][2]): log.append(f'{name}: {nums[i][0]} outside')

    # ---- MID labels: in the map's real top-middle / middle / bottom-middle, as far as possible from everything ----
    def wbox(w): return box(fw, w[0], w[1], w[2])
    if not any(w[0] in MIDS for w in words):            # every map gets a MID unless a box already sits in the middle
        cyx = np.argwhere(m).mean(0)
        if not any(x0 - 4 * S <= cyx[1] <= x1 + 4 * S and y0 - 4 * S <= cyx[0] <= y1 + 4 * S for _, x0, y0, x1, y1 in bx):
            words.append(['MID', float(cyx[1]), float(cyx[0])])
    mids = [w for w in words if w[0] in MIDS]; placed_mids = []
    if mids:
        ys_m, xs_m = np.nonzero(m)
        top, bot = ys_m.min(), ys_m.max(); Hm = bot - top
        bands = {'TOP MID': (top, top + Hm / 3), 'MID': (top + Hm / 3, top + 2 * Hm / 3), 'BOT MID': (top + 2 * Hm / 3, bot)}
        if not any(w[0] == 'MID' for w in mids):           # only top and bottom: split the map in half
            bands = {'TOP MID': (top, top + Hm / 2), 'BOT MID': (top + Hm / 2, bot), 'MID': (top + Hm / 4, top + 3 * Hm / 4)}
        order = sorted(mids, key=lambda w: ('MID', 'TOP MID', 'BOT MID').index(w[0]))
        rule = MID_RULES.get(name, {})
        numxy = {n_[0]: (n_[1], n_[2]) for i, n_ in enumerate(nums) if i not in dead}
        for w in order:
            how = rule.get(w[0])
            if how and how[0] == 'between' and how[1] in numxy and how[2] in numxy:
                (ax_, ay_), (bx_, by_) = numxy[how[1]], numxy[how[2]]
                w[1], w[2] = (ax_ + bx_) / 2, (ay_ + by_) / 2; placed_mids.append(w); continue
            if how and how[0] == 'below':
                bb_ = [b_ for b_ in bx if b_[0] == how[1]]
                if bb_:
                    _, x0_, y0_, x1_, y1_ = bb_[0]; lt, tp_, rt, bt_ = wbox(w)
                    w[1], w[2] = (x0_ + x1_) / 2, y1_ + 7 * S + (bt_ - tp_) / 2; placed_mids.append(w); continue
            obst = np.where(m > 0, 255, 0).astype(np.uint8)            # outside the map is an obstacle
            for a_ in [bb(i) for i in range(len(nums)) if i not in dead] + [b_[1:] for b_ in bx] + \
                      [wbox(o) for o in words if o is not w and (o[0] not in MIDS or o in placed_mids)]:
                cv2.rectangle(obst, (int(a_[0]), int(a_[1])), (int(a_[2]), int(a_[3])), 0, -1)
            l_, t_, r_, b_ = wbox(w); hw_ = int((r_ - l_) / 2); hh_ = int((b_ - t_) / 2)
            obst = 255 - cv2.dilate(255 - obst, np.ones((2 * hh_ + 1, 2 * hw_ + 1), np.uint8))   # room for the whole label
            free = cv2.distanceTransform(obst, cv2.DIST_L2, 5)
            y0b, y1b = bands[w[0]]
            band = np.zeros_like(m, bool); band[int(y0b):int(y1b) + 1] = True
            band &= dist >= I + 12 * S                                    # inside the ring of numbers
            if not band.any(): band[int(y0b):int(y1b) + 1] = True; band &= dist >= I
            if not band.any(): continue
            bys, bxs = np.nonzero(band)
            yc = (y0b + y1b) / 2
            xc = xs_m[(ys_m >= y0b) & (ys_m <= y1b)].mean()
            score = free[bys, bxs] - 0.1 * np.abs(bxs - xc) - 0.1 * np.abs(bys - yc)
            k_ = int(np.argmax(score))
            w[1], w[2] = float(bxs[k_]), float(bys[k_])
            placed_mids.append(w)
    from hand_layouts import HAND
    if name in HAND:                                   # hand-placed: use it as is
        hl = HAND[name]
        fixed = set(hl.get('fixed', []))
        for kind, spec in hl.get('boxes', {}).items():   # real footprint (grid squares), from top-down references
            w, h = spec[:2]
            for i_, b_ in enumerate(bx):
                if b_[0] != kind: continue
                cx_, cy_ = (spec[2], spec[3]) if len(spec) > 2 else ((b_[1] + b_[3]) / 2 / t - ox / t, (b_[2] + b_[4]) / 2 / t - oy / t)
                cx_ = min(max(cx_, w / 2 + 0.3), C - w / 2 - 0.3); cy_ = min(max(cy_, h / 2 + 0.3), R - h / 2 - 0.3)
                bx[i_] = (kind, ox + (cx_ - w / 2) * t, oy + (cy_ - h / 2) * t, ox + (cx_ + w / 2) * t, oy + (cy_ + h / 2) * t)
        bgrid = [[(b[1] - ox) / t, (b[2] - oy) / t, (b[3] - ox) / t, (b[4] - oy) / t] for b in bx]
        hp = {k: tuple(v) for k, v in hl['numbers'].items() if k not in fixed}   # placed by hand (push_all kept for reference)
        hp.update({k: v for k, v in hl['numbers'].items() if k in fixed})
        nums = [[k, ox + x * t, oy + y * t] for k, (x, y) in hp.items()]; dead = set()
        hw = {k: (auto_mid(g, list(hp.values()), bgrid) if v == 'auto' else v) for k, v in hl['words'].items()}
        words = [w for w in words if w[0] not in hl['words'] and w[0] not in MIDS] + [[k, ox + v[0] * t, oy + v[1] * t] for k, v in hw.items() if v]
    tt = lambda x, y: (round(float((x - ox) / t), 3), round(float((y - oy) / t), 3))
    return dict(grid=g, indoor=d.get('indoor', False), slug=d['slug'], source=d['source'],
                numbers=[[n[0], *tt(n[1], n[2])] for i, n in enumerate(nums) if i not in dead],
                words=[[w[0], *tt(w[1], w[2])] for w in words],
                buildings=[[b[0], *tt(b[1], b[2]), *tt(b[3], b[4])] for b in bx])


if __name__ == '__main__':
    src = json.load(open('tools/final.json')); out = {}; log = []
    for name, d in src.items():
        try: out[name] = layout(name, d, log)
        except Exception as ex: log.append(f'{name}: FAILED {ex!r}')
    print('\n'.join(log)); print(len(out))
    head = '"""Callout layouts, baked. Border and size: Dead by Daylight wiki map outlines (8 m per grid square).\nCallout positions: traced from the community clock-callout maps (hens333.com/callouts), then spaced\nevenly along each straight like a clock face. All coordinates are in grid squares.\nGenerated by tools/bake_callouts.py - edit the inputs, not this file."""\n\nSHOW_BUILDINGS = True\n\nMAPS = '
    open('/home/claude/dbd-clock-overlay/src/dbd_clock_overlay/callout_data.py', 'w').write(head + pprint.pformat(out, width=150, compact=True) + '\n')
