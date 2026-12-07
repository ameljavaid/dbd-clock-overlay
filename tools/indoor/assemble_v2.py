"""Indoor maps v2: traced from the community callout maps (Hens), walls in the RPD line style, Hens numbering."""
import json
H = json.load(open('/tmp/hz/hens_floors.json'))
R = json.load(open('/home/claude/hens/indoor/rpd_hens.json'))

def fl(d, label='', marks=(), boxes=(), words=None, nums=None, setw=None):
    """nums: {number: (x, y)} hand placement in grid squares (centred in its room); setw: {word: (x, y)}."""
    words = [w for w in (words if words is not None else d.get('words', [])) if w[0] not in ('M', 'CT')]
    numbers = [list(n) for n in d['numbers']]
    for n in numbers:
        if nums and n[0] in nums: n[1], n[2] = nums[n[0]]
    if setw:
        words = [w for w in words if w[0] not in setw] + [[k, *v] for k, v in setw.items()]
    import math
    def wlen(w): return sum(math.dist(w[i:i + 2], w[i + 2:i + 4]) for i in range(0, len(w) - 2, 2))
    walls = [w for w in d['walls'] if wlen(w) >= 1.2]          # drop specks left over from traced text
    return dict(label=label, grid=d['grid'], walls=walls, numbers=numbers, words=words,
                rooms=d.get('rooms', []), marks=[list(m) for m in marks], buildings=[list(b) for b in boxes], indoor=True)

def entry(slug, floors):
    f0 = floors[0]
    e = dict(f0); e.update(slug=slug, source='hens333.com/callouts (traced)')
    if len(floors) > 1:
        e['floors'] = floors
    return e

def mark_of(d, t):
    return [[t, x, y] for w, x, y in d.get('words', []) if w == t]

OUT = {}
RPD_NUMS = {
    'W': {'3': (26.6, 16.6), '8': (11.6, 20.2), '9': (4.7, 21.2), '11': (4.5, 10.5), '7': (14.3, 23.8), '4': (36.4, 21.8),
          '5': (30.0, 22.3)},
    'E': {'12': (20.5, 7.0), '1': (27.5, 9.0), '2': (34.3, 6.3), '3': (38.5, 10.3), '4': (34.8, 17.6), '5': (27.0, 18.2),
          '6': (21.0, 20.8), '7': (14.0, 23.6), '8': (6.8, 20.3), '9': (4.0, 15.2), '10': (4.6, 6.6), '11': (13.8, 6.3)},
}
RPD_WORDS = {
    'W': {'MAIN DOOR': (22.0, 31.2), 'GARDEN': (37.6, 31.8), 'BACK DOOR': (12.8, 2.4)},
    'E': {'MAIN DOOR': (14.5, 28.6), 'GARDEN': (35.6, 29.6), 'BACK DOOR': (36.6, 1.6)},
}
for side, key in (('E', 'Raccoon City Police Station East Wing'), ('W', 'Raccoon City Police Station West Wing')):
    d = R[side]
    words = [w for w in d['words'] if w[0] not in ('M',)]
    OUT[key] = entry('rpd-' + ('east' if side == 'E' else 'west') + '-wing',
                     [fl(d, marks=mark_of(d, 'M'), words=words, nums=RPD_NUMS[side], setw=RPD_WORDS[side])])
mb = H['MID_BOT']
ct = [w for w in mb['words'] if w[0] == 'CT'][0]
OUT['Midwich Elementary School'] = entry('midwich-elementary-school', [
    fl(H['MID_TOP'], 'TOP FLOOR', nums={'11': (6.5, 2.8), '12': (15.7, 2.4), '1': (21.3, 2.7), '10': (2.5, 9.8), '9': (2.5, 17.5),
       '8': (2.5, 22.0), '2': (28.5, 9.8), '3': (28.5, 17.5), '4': (28.5, 22.0), '7': (6.5, 27.3), '6': (15.6, 27.0), '5': (24.5, 27.3)}),
    fl(mb, 'BOTTOM FLOOR', nums={'11': (10.5, 2.7), '12': (15.6, 2.7), '1': (21.5, 2.7), '2': (27.8, 2.7), '10': (2.7, 10.2),
       '9': (2.7, 20.1), '8': (2.7, 27.5), '3': (28.5, 10.3), '4': (28.5, 20.2), '7': (10.7, 27.5), '6': (15.7, 27.5), '5': (20.8, 27.5)}, boxes=[['CT', ct[1] - 1.4, ct[2] - 1.1, ct[1] + 1.4, ct[2] + 1.1]]),
])
GAME_N = {'12': (24.5, 7.0), '3': (42.8, 24.6), '6': (24.8, 46.5), '9': (6.2, 24.5), '1': (30.6, 12.9), '2': (36.7, 18.7), '4': (36.8, 31.9), '5': (30.8, 39.2), '7': (18.6, 39.2), '8': (12.4, 31.8), '10': (12.3, 18.4), '11': (18.4, 12.7)}
OUT['The Game'] = entry('the-game', [fl(H['GAME_A'], 'UPPER FLOOR', nums=GAME_N), fl(H['GAME_B'], 'LOWER FLOOR', nums=GAME_N)])
OUT['The Underground Complex'] = entry('the-underground-complex', [fl(H['HAWK'], nums={
    '12': (9.5, 2.8), '1': (15.6, 10.2), '11': (4.0, 10.2), '10': (4.0, 16.3), '9': (4.0, 19.5), '8': (4.0, 22.7),
    '2': (15.6, 16.3), '3': (15.6, 19.5), '4': (15.6, 22.7), '6': (9.7, 26.6), '7': (4.0, 27.2), '5': (15.6, 27.2)})])
OUT['Treatment Theatre'] = entry('treatment-theatre', [fl(H['TT'], setw={'TV': (8.6, 8.0), 'LIBRARY': (10.7, 20.8)})])
HART = dict(H['HART']); HART['rooms'] = [r if r[0] != 'FOOD COURT' else ['FOOD COURT', 6.9, 14.6] for r in HART['rooms']]
OUT['Hartshorne Mall'] = entry('hartshorne-mall', [fl(HART, marks=H['HART'].get('marks', []), nums={
    '8': (6.5, 21.2), '7': (8.8, 24.2), '9': (3.4, 14.0), '10': (3.4, 9.9), '11': (5.9, 6.8), '1': (22.2, 6.8), '12': (12.8, 4.0),
    '2': (26.0, 13.0), '3': (26.0, 18.5), '4': (26.2, 22.9), '5': (17.2, 26.6)})])
json.dump(OUT, open('/home/claude/hens/indoor/indoor_final.json', 'w'))
print(list(OUT))
