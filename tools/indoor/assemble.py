"""Assemble indoor maps (walls traced from blueprints) into callout entries with floors."""
import json, sys
sys.path.insert(0, '/home/claude/hens')
from clock_v6 import sq

def nums_rect(C, R, inset=4.0, top=None, side=None, drop=()):
    x0, y0, x1, y1 = inset, inset, C - inset, R - inset
    top = top if top is not None else (x1 - x0) * 0.17
    side = side if side is not None else (y1 - y0) * 0.2
    n = sq(x0, y0, x1, y1, top=top, side=side)
    return [[k, round(x, 2), round(y, 2)] for k, (x, y) in n.items() if k not in drop]

def fl(d, label, rooms, numbers=None, words=(), drop=(), **kw):
    C, R = len(d['grid'][0]), len(d['grid'])
    return dict(label=label, grid=d['grid'], walls=d['walls'], rooms=[list(r) for r in rooms],
                numbers=numbers if numbers is not None else nums_rect(C, R, drop=drop, **kw),
                words=[list(w) for w in words], buildings=[], indoor=True)

def entry(name, slug, floors):
    f0 = floors[0]
    return dict(grid=f0['grid'], indoor=True, slug=slug, source='blueprint', numbers=f0['numbers'], words=f0['words'],
                buildings=[], walls=f0['walls'], rooms=f0['rooms'], floors=floors)

OUT = {}
rpd = json.load(open('/home/claude/hens/indoor/rpd.json'))
OUT['Raccoon City Police Station West Wing'] = entry('RPD West', 'rpd-west-wing', [
    fl(rpd['W1'], '1ST FLOOR', [('OPERATIONS', 9, 6.5), ('SAFE DEPOSIT', 14.5, 8), ('DARK ROOM', 19.5, 9), ('RECORDS', 8.5, 25),
                                ('WEST OFFICE', 19, 20), ('MAIN HALL', 33.5, 20)]),
    fl(rpd['W2'], '2ND FLOOR', [('S.T.A.R.S. OFFICE', 9, 13), ('LIBRARY', 16.5, 14), ('MAIN HALL', 28, 22)]),
])
OUT['Raccoon City Police Station East Wing'] = entry('RPD East', 'rpd-east-wing', [
    fl(rpd['E1'], '1ST FLOOR', [('MAIN HALL', 7.5, 19), ('OBSERVATION', 14.5, 8), ('PRESS ROOM', 21, 10), ('BREAK ROOM', 30, 11),
                                ('EAST OFFICE', 22.5, 21), ('STREET', 25, 30)]),
    fl(rpd['E2'], '2ND FLOOR', [('MAIN HALL', 7, 22), ('CHIEF\'S OFFICE', 16, 7.5), ('PRIVATE ROOM', 16, 14), ('ART ROOM', 25.5, 18),
                                ('ROOF', 33, 7.5)]),
])
import hand
def hb(spec): return hand.build(spec)
OUT['Midwich Elementary School'] = entry('Midwich', 'midwich-elementary-school', [
    fl(hb(hand.MID1), 'FLOOR 1', hand.MID1['rooms'], numbers=[['11', 10.52, 7.0], ['12', 15.9, 7.0], ['1', 21.28, 7.0], ['2', 24.3, 10.57], ['3', 24.3, 15.5], ['4', 24.3, 20.43], ['5', 21.28, 24.0], ['6', 15.9, 24.0], ['7', 10.52, 24.0], ['8', 7.5, 20.43], ['9', 7.5, 15.5], ['10', 7.5, 10.57]]),
    fl(hb(hand.MID2), 'FLOOR 2', hand.MID2['rooms'], numbers=[['11', 9.84, 7.0], ['12', 15.25, 7.0], ['1', 20.66, 7.0], ['2', 23.7, 10.57], ['3', 23.7, 15.5], ['4', 23.7, 20.43], ['5', 20.66, 24.0], ['6', 15.25, 24.0], ['7', 9.84, 24.0], ['8', 6.8, 20.43], ['9', 6.8, 15.5], ['10', 6.8, 10.57]]),
])
OUT['The Game'] = entry('The Game', 'the-game', [
    fl(hb(hand.GAME0), 'FLOOR 0 (UPPER)', hand.GAME0['rooms'], numbers=[['11', 4.0, 7.7], ['12', 13.5, 7.7], ['1', 23.0, 7.7], ['2', 23.0, 13.2], ['3', 23.0, 17.2], ['4', 23.0, 21.2], ['5', 23.0, 26.5], ['6', 13.5, 26.5], ['7', 4.0, 26.5], ['8', 4.0, 21.2], ['9', 4.0, 17.2], ['10', 4.0, 13.2]]),
    fl(hb(hand.GAME1), 'FLOOR -1 (LOWER)', hand.GAME1['rooms'], numbers=[['11', 4.0, 7.7], ['12', 13.5, 7.7], ['1', 23.0, 7.7], ['2', 23.0, 13.2], ['3', 23.0, 17.2], ['4', 23.0, 21.2], ['5', 23.0, 26.5], ['6', 13.5, 26.5], ['7', 4.0, 26.5], ['8', 4.0, 21.2], ['9', 4.0, 17.2], ['10', 4.0, 13.2]]),
])
OUT['The Underground Complex'] = entry('Hawkins', 'the-underground-complex', [
    fl(hb(hand.HAWK), 'LOWER LEVEL', hand.HAWK['rooms'], numbers=[
        ['12', 10.4, 4.2], ['1', 14.6, 8.0], ['2', 14.6, 12.0], ['3', 14.6, 16.0], ['4', 14.6, 20.0], ['5', 14.6, 25.0],
        ['6', 10.4, 27.6], ['7', 6.2, 25.0], ['8', 6.2, 20.0], ['9', 6.2, 16.0], ['10', 6.2, 12.0], ['11', 6.2, 8.0]]),
])
json.dump(OUT, open('/home/claude/hens/indoor/indoor_final.json', 'w'))
print(list(OUT))
