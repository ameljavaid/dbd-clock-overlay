"""Indoor floors from clean top-down callout images (light floor, dark walls): floor outline, walls as
polylines, and the community numbers read from the image."""
import sys, json, cv2, numpy as np
from scipy.ndimage import binary_fill_holes
sys.path.insert(0, '/home/claude/hens/indoor')
from vec import vectorize

def build(path, cell=30, crop=None):
    im = cv2.imread(path)
    if crop: x0, y0, x1, y1 = crop; im = im[y0:y1, x0:x1]
    b, g, r = [im[..., i].astype(int) for i in range(3)]
    purple = ((b > 200) & (r > 110) & (r < 175) & (g > 120) & (g < 185)).astype(np.uint8) * 255
    pc = cv2.morphologyEx(purple, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(pc); big = 1 + np.argmax(st[1:, 4])
    floor = binary_fill_holes(lab == big).astype(np.uint8) * 255
    floor = cv2.morphologyEx(floor, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    dark = ((b < 70) & (g < 70) & (r < 70)).astype(np.uint8) * 255
    # solid dark blocks (inaccessible areas) are cut out of the floor; thin dark lines stay as walls
    thick = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((25, 25), np.uint8))
    thick = cv2.dilate(thick, np.ones((5, 5), np.uint8))
    floor = cv2.bitwise_and(floor, cv2.bitwise_not(thick))
    floor = cv2.morphologyEx(floor, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    walls = cv2.bitwise_and(dark, cv2.erode(floor, np.ones((5, 5), np.uint8)))
    walls = cv2.morphologyEx(walls, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    ys, xs = np.nonzero(floor)
    X0, Y0 = xs.min(), ys.min()
    floor = floor[Y0:ys.max() + 1, X0:xs.max() + 1]; walls = walls[Y0:ys.max() + 1, X0:xs.max() + 1]
    H, W = floor.shape
    C, R = int(np.ceil(W / cell)), int(np.ceil(H / cell))
    fp = np.zeros((R * cell, C * cell), np.uint8); fp[:H, :W] = floor
    small = fp.reshape(R, cell, C, cell).mean(axis=(1, 3))
    grid = [''.join('#' if v > 115 else '.' for v in row) for row in small]
    lines = []
    for pl in vectorize(walls, eps=2.0, minlen=10):
        f = []
        for x, y in pl: f += [round(float(x) / cell, 2), round(float(y) / cell, 2)]
        lines.append(f)
    return dict(grid=grid, walls=lines, origin=(int(X0) + (crop[0] if crop else 0), int(Y0) + (crop[1] if crop else 0)), cell=cell)

def to_grid(d, pts):
    ox, oy = d['origin']; c = d['cell']
    return [[k, round((x - ox) / c, 2), round((y - oy) / c, 2)] for k, x, y in pts]
