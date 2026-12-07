import json
p='/home/claude/hens/indoor/indoor_final.json'; d=json.load(open(p))
for f in d['The Game']['floors']: f['words']=[['MID',13.5,17.2]]
d['Midwich Elementary School']['floors'][0]['words']=[['MID',16.0,15.5]]
for n,v in d.items(): v['words']=v['floors'][0]['words']; v['numbers']=v['floors'][0]['numbers']
json.dump(d,open(p,'w'))
