import sys, json, cv2, numpy as np
sys.path.insert(0, '/tmp')
from wallx import walls
from vec import vectorize, outline
CELL = 18          # px of the straightened blueprint per grid cell (half a map square)
def floor(img, x0, x1, y0=0, y1=None):
    w = walls(img)
    w[:, :x0] = 0; w[:, x1:] = 0
    if y1: w[y1:, :] = 0
    w[:y0, :] = 0
    wc = w.copy()
    ys_, xs_ = np.nonzero(w)
    if x0 > 0: wc[ys_.min():ys_.max(), x0:x0 + 6] = 255      # the cut side of a wing counts as a wall
    if x1 < w.shape[1]: wc[ys_.min():ys_.max(), x1 - 6:x1] = 255
    ins = outline(wc, close=45)
    # fill the halls that open to the outside: orthogonal hull (row spans AND column spans of the walls)
    cl = cv2.morphologyEx(wc, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)))
    hull = np.zeros_like(cl); rows = np.zeros_like(cl); cols = np.zeros_like(cl)
    for y in range(cl.shape[0]):
        xx = np.nonzero(cl[y])[0]
        if len(xx): rows[y, xx.min():xx.max() + 1] = 255
    from scipy.ndimage import maximum_filter1d, minimum_filter1d
    top = np.full(cl.shape[1], 10 ** 6); bot = np.full(cl.shape[1], -1)
    for x in range(cl.shape[1]):
        yy = np.nonzero(cl[:, x])[0]
        if len(yy): top[x], bot[x] = yy.min(), yy.max()
    has = bot >= 0
    bot2 = maximum_filter1d(np.where(has, bot, -1), 300)        # an entrance gap up to ~300 px is still the building
    top2 = minimum_filter1d(np.where(has, top, 10 ** 6), 300)
    xs_has = np.nonzero(has)[0]
    for x in range(xs_has.min(), xs_has.max() + 1):
        cols[top2[x]:bot2[x] + 1, x] = 255
    hull = cv2.bitwise_and(rows, cols)
    ins = cv2.bitwise_or(ins, hull)
    ys, xs = np.nonzero(ins)
    bx0, bx1, by0, by1 = xs.min(), xs.max(), ys.min(), ys.max()
    ins = ins[by0:by1 + 1, bx0:bx1 + 1]; w = w[by0:by1 + 1, bx0:bx1 + 1]
    # keep only walls inside (or on) the outline
    w = cv2.bitwise_and(w, cv2.dilate(ins, np.ones((9, 9), np.uint8)))
    H, W = ins.shape
    C, R = int(round(W / CELL)), int(round(H / CELL))
    small = cv2.resize(ins, (C, R), interpolation=cv2.INTER_AREA)
    grid = [''.join('#' if v > 110 else '.' for v in row) for row in small]
    sx, sy = C / W, R / H
    lines = []
    for pl in vectorize(w, eps=2.5, minlen=14):
        flat = []
        for x, y in pl:
            flat += [round(float(x) * sx, 2), round(float(y) * sy, 2)]
        lines.append(flat)
    return dict(grid=grid, walls=lines, px=(int(bx0), int(by0), float(sx), float(sy)))
if __name__ == '__main__':
    r1 = cv2.imread('/tmp/ind/rpd1_rect.png'); r2 = cv2.imread('/tmp/ind/rpd2_rect.png')
    out = {}
    # main hall: 1F x 520-760, 2F x 430-690 (straightened px)
    out['W1'] = floor(r1, 0, 765, 40)
    out['E1'] = floor(r1, 510, 2000, 40)
    out['W2'] = floor(r2, 0, 700, 30)
    out['E2'] = floor(r2, 420, 2000, 30)
    json.dump(out, open('/home/claude/hens/indoor/rpd.json', 'w'))
    for k, v in out.items(): print(k, len(v['grid'][0]), len(v['grid']), len(v['walls']))
