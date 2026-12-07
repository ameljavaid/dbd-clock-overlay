"""Indoor maps traced by hand from blueprints/top-down renders. Units: one grid cell each.
outline: list of ('+'|'-', x0, y0, x1, y1) rectangles added / cut in order. walls: list of polylines [x0,y0,x1,y1,...]."""
import math

def grid_from(C, R, outline):
    g = [[False] * C for _ in range(R)]
    for op, x0, y0, x1, y1 in outline:
        for r in range(R):
            for c in range(C):
                if x0 <= c + 0.5 <= x1 and y0 <= r + 0.5 <= y1:
                    g[r][c] = (op == '+')
    return [''.join('#' if v else '.' for v in row) for row in g]

def H(y, *xs):   # horizontal wall pieces at y: H(5, 0,3, 4,8) -> (0..3), (4..8)
    return [[xs[i], y, xs[i + 1], y] for i in range(0, len(xs), 2)]

def V(x, *ys):
    return [[x, ys[i], x, ys[i + 1]] for i in range(0, len(ys), 2)]

def rect(x0, y0, x1, y1):
    return [[x0, y0, x1, y0, x1, y1, x0, y1, x0, y0]]

MID1 = dict(C=30, R=30, outline=[('+', 0.3, 0.3, 29.7, 29.8), ('-', 23.6, 0, 30, 5.4), ('-', 0, 23.4, 6.6, 30)],
    walls=(H(5.4, 0.3, 2.0, 3.0, 6.0, 8.0, 13.3, 15.6, 20.4, 22.4, 23.6) + V(6.0, 0.3, 5.4) + V(15.7, 0.3, 5.4) + V(3.4, 1.2, 5.4) +
           H(8.5, 0.3, 6.0) + H(17.8, 0.3, 6.3) + V(6.3, 17.8, 22.6) + H(22.6, 4.2, 6.3) +
           V(8.8, 8.7, 13.8, 16.0, 22.6) + H(8.7, 12.7, 23.0) + V(23.0, 8.7, 14.4, 16.0, 22.6) + H(22.6, 8.8, 18.0, 20.0, 23.0) +
           V(25.6, 9.0, 13.6) + H(9.0, 25.6, 29.7) + H(13.6, 26.4, 29.7) + H(18.6, 25.7, 29.7) + V(25.7, 18.6, 24.6) +
           H(25.3, 9.0, 16.0, 18.5, 25.8) + V(6.8, 25.3, 29.8) + V(16.3, 26.0, 29.8) + V(25.8, 25.3, 29.8)),
    rooms=[('TEACHERS 1', 10.5, 2.8), ('TEACHERS 2', 19.8, 2.8), ('WC', 1.8, 2.8), ('RECEPTION', 3.2, 11.2), ('LOBBY', 3.2, 15.0),
           ('INFIRMARY', 3.2, 20.4), ('CLOCK TOWER', 12.5, 19.5), ('STORAGE', 27.7, 11.3), ('BASEMENT', 27.7, 7.3), ('HALL', 27.7, 21.6),
           ('CLASS 1', 11.5, 27.6), ('CLASS 2', 21.0, 27.6)])
MID2 = dict(C=30, R=30, outline=[('+', 0.5, 0.6, 29.5, 29.8), ('-', 24.6, 0, 30, 6.0), ('-', 0, 24.0, 6.4, 30), ('-', 8.0, 8.2, 22.4, 22.8)],
    walls=(V(5.5, 0.6, 5.7) + V(3.0, 3.0, 5.6) + H(5.7, 5.5, 9.0, 10.5, 14.5, 15.0, 18.5, 20.0, 24.4) + V(14.8, 0.6, 5.7) +
           H(7.9, 0.5, 4.5) + V(5.5, 7.9, 9.0, 10.5, 12.5) + H(12.5, 0.5, 5.5) +
           H(17.8, 0.5, 5.6) + V(5.6, 17.8, 21.8) + H(21.8, 0.5, 5.6) +
           H(8.7, 25.0, 29.5) + H(11.0, 25.0, 29.5) + V(25.0, 11.0, 18.4) + H(18.5, 25.5, 29.5) + V(25.5, 18.5, 21.0) + H(24.3, 25.5, 29.5) +
           H(25.2, 8.5, 13.6, 17.5, 22.0) + V(15.6, 25.5, 29.8) + V(25.5, 25.5, 29.8) + V(6.5, 25.3, 29.8)),
    rooms=[('CLASS 3', 10.3, 3.0), ('CLASS 4', 19.6, 3.0), ('WC', 2.2, 2.6), ('MUSIC', 3.0, 10.2), ('LOCKERS', 3.0, 19.8),
           ('LAB EQUIP', 27.3, 9.9), ('CHEMISTRY', 27.3, 14.6), ('LIB RESERVE', 27.5, 21.4), ('LIBRARY', 27.5, 27.2),
           ('CLASS 1', 11.0, 27.6), ('CLASS 2', 20.5, 27.6)])

def build(spec):
    return dict(grid=grid_from(spec['C'], spec['R'], spec['outline']), walls=spec['walls'], rooms=spec.get('rooms', []))


def chamf(x0, y0, x1, y1, c=0.6):
    return [[x0 + c, y0, x1 - c, y0, x1, y0 + c, x1, y1 - c, x1 - c, y1, x0 + c, y1, x0, y1 - c, x0, y0 + c, x0 + c, y0]]


def rot(spec, fn):
    """Rotate/transform every coordinate with fn(x, y) -> (x, y)."""
    out = dict(spec)
    out['outline'] = []
    for op, x0, y0, x1, y1 in spec['outline']:
        a, b = fn(x0, y0), fn(x1, y1)
        out['outline'].append((op, min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
    out['walls'] = []
    for w in spec['walls']:
        nw = []
        for i in range(0, len(w), 2):
            nw += list(fn(w[i], w[i + 1]))
        out['walls'].append([round(v, 2) for v in nw])
    out['rooms'] = [(t, *[round(v, 2) for v in fn(x, y)]) for t, x, y in spec.get('rooms', [])]
    return out


# Hawkins (wiki top-down), drawn with the annex on the right, then turned so the annex is at the top
_HAWK = dict(outline=[('+', 1.3, 1.3, 24.0, 18.7), ('+', 24.0, 6.7, 26.0, 12.0), ('+', 26.0, 7.3, 31.0, 14.0),
                      ('+', 0.7, 11.3, 1.3, 13.3), ('-', 0.0, 7.6, 6.8, 11.4)],
             walls=(chamf(2.7, 2.7, 6.7, 6.7) + chamf(8.0, 2.7, 17.3, 6.7) + chamf(18.7, 2.7, 22.7, 6.7) +
                    chamf(8.0, 8.0, 12.0, 12.0) + chamf(13.3, 8.0, 22.7, 12.0) + H(8.7, 22.7, 26.0) + H(12.0, 22.7, 26.0) +
                    chamf(2.7, 13.3, 6.7, 17.3) + chamf(8.0, 13.3, 17.3, 17.3) + chamf(18.7, 13.3, 22.7, 17.3)),
             rooms=[('GLASS', 30.0, 10.6)])
HAWK = rot(_HAWK, lambda x, y: (y, 31.6 - x))
HAWK.update(C=20, R=31)

# The Game (SamoelColt floor renders), turned so his 12 is at the top
_GAME_WALLS = V(11.4, 5.0, 30.0) + V(24.0, 5.0, 30.0) + H(11.1, 5.0, 30.0) + H(23.9, 5.0, 30.0)
_GAME0 = dict(outline=[('+', 5.0, 5.0, 30.0, 30.0), ('+', 2.0, 1.0, 10.5, 11.0), ('-', 12.0, 29.2, 17.8, 30.0)],
              walls=_GAME_WALLS + [[2.0, 11.0, 5.0, 11.0]],
              rooms=[('CORN', 6.2, 6.0)])
_GAME1 = dict(outline=[('+', 5.0, 5.0, 30.0, 30.0), ('+', 12.0, 1.5, 18.0, 5.0), ('-', 12.0, 29.2, 17.8, 30.0)],
              walls=_GAME_WALLS + chamf(13.2, 13.2, 17.6, 17.6, 0.3),
              rooms=[('BASEMENT', 15.0, 3.2)])
ROT_GAME = lambda x, y: (31.0 - y, x - 0.5)
GAME0 = rot(_GAME0, ROT_GAME); GAME0.update(C=30, R=30)
GAME1 = rot(_GAME1, ROT_GAME); GAME1.update(C=30, R=30)
