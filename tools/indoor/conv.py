import numpy as np, cv2, sys, json
from scipy.ndimage import binary_fill_holes, zoom
sys.path.insert(0, '/home/claude/hens/indoor')
from vec import vectorize

def finish(floor, walls, nums, words=(), target=32, up=2, rooms=()):
    """floor/walls: bool arrays in source cells. Upsample for smooth vectorising, crop, scale to ~target grid."""
    ys, xs = np.nonzero(floor)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    floor = floor[y0:y1, x0:x1]; walls = walls[y0:y1, x0:x1]
    H, W = floor.shape
    k = target / max(H, W)                      # grid cells per source cell
    C, R = int(round(W * k)), int(round(H * k))
    fsm = cv2.resize(floor.astype(np.uint8) * 255, (C, R), interpolation=cv2.INTER_AREA)
    grid = [''.join('#' if v > 110 else '.' for v in row) for row in fsm]
    wu = cv2.resize(walls.astype(np.uint8) * 255, (W * up, H * up), interpolation=cv2.INTER_NEAREST)
    lines = []
    for pl in vectorize(wu, eps=1.5 * up, minlen=3 * up):
        f = []
        for x, y in pl: f += [round((x / up) * k, 2), round((y / up) * k, 2)]
        lines.append(f)
    tr = lambda x, y: (round((x - x0) * k, 2), round((y - y0) * k, 2))
    return dict(grid=grid, walls=lines, numbers=[[n, *tr(x, y)] for n, x, y in nums],
                words=[[w, *tr(x, y)] for w, x, y in words], rooms=[[w, *tr(x, y)] for w, x, y in rooms])

def text_mask(shape, pts, rx=7, ry=5):
    m = np.zeros(shape, bool)
    for _, x, y in pts:
        m[max(0, int(y - ry)):int(y + ry + 1), max(0, int(x - rx)):int(x + rx + 1)] = True
    return m

def no_frame(a):
    """Drop any picture frame / title: non-background bits connected to the image border, or thin and far out."""
    nz = (a == 3).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(nz, 8)
    H, W = a.shape
    keep = np.zeros_like(nz, bool)
    big = 1 + np.argmax(st[1:, 4])
    for i in range(1, n):
        x, y, w, h, ar = st[i]
        touches = x <= 2 or y <= 2 or x + w >= W - 2 or y + h >= H - 2
        frame_like = touches and ar < 0.25 * w * h
        if not frame_like and ar > 30:
            keep |= lab == i
    return keep

def hens_schematic(a, nums, words=(), target=32):
    """Hens floor-plan style: navy background (0), outline + room walls white (3), floor dark (2), grey blocks (1)."""
    wo = (a == 3)
    wo = cv2.morphologyEx(wo.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0   # close door gaps in the outline
    inside = binary_fill_holes(wo)
    inside = cv2.morphologyEx(inside.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(inside.astype(np.uint8)); inside = lab == (1 + np.argmax(st[1:, 4]))
    white = (a == 3) & ~text_mask(a.shape, list(nums) + list(words), 7, 5)
    edge = inside & ~cv2.erode(inside.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    walls = white & ~edge
    grey = ((a == 1) | (a == 0)) & inside
    grey = cv2.morphologyEx(grey.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    gedge = grey & ~cv2.erode(grey.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    walls = walls | gedge
    return finish(inside, walls, nums, words, target)

def light_floor(a, nums, words=(), target=32):
    """Midwich-top style (from the 3-class pass): floor light (1), walls/blocks dark (2), background (0)."""
    inside = binary_fill_holes(a != 0)
    n, lab, st, _ = cv2.connectedComponentsWithStats(inside.astype(np.uint8)); inside = lab == (1 + np.argmax(st[1:, 4]))
    dark = (a == 2) & inside
    thick = cv2.morphologyEx(dark.astype(np.uint8), cv2.MORPH_OPEN, np.ones((7, 7), np.uint8)) > 0
    thick = cv2.dilate(thick.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    floor = inside & ~thick
    floor = cv2.morphologyEx(floor.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(floor.astype(np.uint8)); floor = lab == (1 + np.argmax(st[1:, 4]))
    walls = dark & ~thick & ~text_mask(a.shape, nums, 8, 6)
    edge = floor & ~cv2.erode(floor.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    return finish(floor, walls & ~edge & floor | (walls & cv2.dilate(floor.astype(np.uint8), np.ones((3,3),np.uint8)).astype(bool) & ~edge & ~(~floor)), nums, words, target)


def slate_style(a, nums, words=(), boxes=(), target=32):
    """Hens 'bottom' style: slate floor (1), white outline (3), black walls (2), navy background (0)."""
    white = (a == 3)
    n, lab, st, _ = cv2.connectedComponentsWithStats(white.astype(np.uint8), 8)
    big = 1 + np.argmax(st[1:, 2] * st[1:, 3])        # the outline: the white part with the biggest bounding box
    outline = lab == big
    inside = binary_fill_holes(cv2.morphologyEx(outline.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0)
    dark = (a == 2) & inside
    thick = cv2.morphologyEx(dark.astype(np.uint8), cv2.MORPH_OPEN, np.ones((6, 6), np.uint8)) > 0
    walls = dark & ~cv2.dilate(thick.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    walls &= ~text_mask(a.shape, list(nums) + [(w, x, y) for w, x, y in words], 9, 7)
    edge = inside & ~cv2.erode(inside.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    r = finish(inside, walls & ~edge, nums, words, target)
    return r


def grey_style(a, nums, words=(), rooms=(), marks=(), target=32):
    """Hens grey style (Hartshorne): grey floor (1), black walls and solid blocks (2), labels white (3)."""
    body = (a == 1) | (a == 2) | (a == 3)
    body = cv2.morphologyEx(body.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(body, 8)
    inside = binary_fill_holes(lab == (1 + np.argmax(st[1:, 4])))
    dark = (a == 2) & inside
    thick = cv2.morphologyEx(dark.astype(np.uint8), cv2.MORPH_OPEN, np.ones((7, 7), np.uint8)) > 0
    walls = dark & ~cv2.dilate(thick.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    walls &= ~text_mask(a.shape, list(nums) + list(marks) + list(rooms), 8, 5)
    edge = inside & ~cv2.erode(inside.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    r = finish(inside, walls & ~edge, nums, words, target, rooms=rooms)
    C, R = len(r['grid'][0]), len(r['grid'])
    for n_ in r['numbers']:
        n_[1] = min(max(n_[1], 1.4), C - 1.4); n_[2] = min(max(n_[2], 1.2), R - 1.2)
    ys, xs = np.nonzero(inside); x0, y0 = xs.min(), ys.min(); k = target / max(np.ptp(xs) + 1, np.ptp(ys) + 1)
    r['marks'] = [[m, round((x - x0) * k, 2), round((y - y0) * k, 2)] for m, x, y in marks]
    return r
