import cv2, numpy as np, sys
def walls(img, thr=165, k=3, minlen=34, minarea=150, invert=False):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if invert:
        _, t = cv2.threshold(g, thr, 255, cv2.THRESH_BINARY_INV)
    else:
        _, t = cv2.threshold(g, thr, 255, cv2.THRESH_BINARY)
    t = cv2.morphologyEx(t, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(t, 8)
    out = np.zeros_like(t)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if max(w, h) >= minlen and a >= minarea:
            out[lab == i] = 255
    return out
if __name__ == '__main__':
    im = cv2.imread(sys.argv[1]); o = walls(im)
    cv2.imwrite(sys.argv[2], o)
