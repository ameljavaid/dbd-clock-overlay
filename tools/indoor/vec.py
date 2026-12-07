"""Wall raster -> simplified polylines, and floor outline mask."""
import cv2, numpy as np
from skimage.morphology import skeletonize

N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def trace(skel):
    sk = skel.astype(bool)
    H, W = sk.shape
    ys, xs = np.nonzero(sk)
    pts = set(zip(ys.tolist(), xs.tolist()))
    deg = {p: sum((p[0] + a, p[1] + b) in pts for a, b in N8) for p in pts}
    nodes = {p for p, d in deg.items() if d != 2}
    seen = set()
    paths = []

    used = set()

    def walk(a, b):
        path = [a, b]
        seen_ = {a, b}
        prev, cur = a, b
        while cur not in nodes:
            nxt = [(cur[0] + i, cur[1] + j) for i, j in N8 if (cur[0] + i, cur[1] + j) in pts
                   and (cur[0] + i, cur[1] + j) not in seen_]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            path.append(cur); seen_.add(cur)
        used.update(seen_)
        return path
    for n in nodes:
        for i, j in N8:
            b = (n[0] + i, n[1] + j)
            if b in pts and (n, b) not in seen and not (b in used and b not in nodes):
                p = walk(n, b)
                seen.add((n, b)); seen.add((p[-1], p[-2]) if len(p) > 1 else (n, b))
                paths.append(p)
    # loops with no nodes
    left = pts - {q for p in paths for q in p}
    while left:
        s = left.pop()
        nb = [(s[0] + i, s[1] + j) for i, j in N8 if (s[0] + i, s[1] + j) in left]
        if nb:
            p = walk(s, nb[0]); paths.append(p); left -= set(p)
    return paths


def vectorize(wall, eps=2.0, minlen=8, snap_deg=7):
    sk = skeletonize(wall > 0)
    out = []
    for p in trace(sk):
        if len(p) < 2:
            continue
        c = np.array([[x, y] for y, x in p], np.float32).reshape(-1, 1, 2)
        a = cv2.approxPolyDP(c, eps, False).reshape(-1, 2).tolist()
        L = sum(np.hypot(a[i + 1][0] - a[i][0], a[i + 1][1] - a[i][1]) for i in range(len(a) - 1))
        if L < minlen:
            continue
        out.append(a)
    # snap near-horizontal / near-vertical runs to the axis
    t = np.tan(np.radians(snap_deg))
    for a in out:
        for i in range(len(a) - 1):
            (x0, y0), (x1, y1) = a[i], a[i + 1]
            if abs(y1 - y0) <= t * abs(x1 - x0):
                m = (y0 + y1) / 2; a[i][1] = m; a[i + 1][1] = m
            elif abs(x1 - x0) <= t * abs(y1 - y0):
                m = (x0 + x1) / 2; a[i][0] = m; a[i + 1][0] = m
    return out


def outline(wall, close=15):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close, close))
    w = cv2.morphologyEx(wall, cv2.MORPH_CLOSE, k)
    w = cv2.dilate(w, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
    H, W = w.shape
    ff = np.pad(w, 1).copy()
    mask = np.zeros((H + 4, W + 4), np.uint8)
    cv2.floodFill(ff, mask, (0, 0), 128)
    inside = (ff[1:-1, 1:-1] != 128).astype(np.uint8) * 255
    n, lab, st, _ = cv2.connectedComponentsWithStats(inside, 8)
    if n > 1:
        big = 1 + int(np.argmax(st[1:, 4]))
        inside = (lab == big).astype(np.uint8) * 255
    return inside
