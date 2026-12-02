"""Evaluate frozen eye labels against as-run HOG rectangles and keep each denominator."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

root = Path(sys.argv[1])
labels = Path(__file__).resolve().parent
samples = json.loads((root/'samples.json').read_text())
regions = [r.split() for r in (root/'regions.txt').read_text().splitlines()]
frames = []
for s, row in zip(samples[:16], csv.DictReader((labels/'frame_labels.csv').open())):
    assert s['id'] == row['id']
    r = regions[s['index']]
    assert int(r[0]) == s['stamp']
    boxes = []
    for j in range(int(r[2])):
        x,y,w,h = map(int,r[3+5*j:7+5*j])
        boxes.append((x,y,x+w,y+h))
    ious = []
    if row['moving_xyxy_320']:
        a,b,c,d = map(int,row['moving_xyxy_320'].split())
        for x,y,xx,yy in boxes:
            overlap=max(0,min(c,xx)-max(a,x))*max(0,min(d,yy)-max(b,y))
            ious.append(overlap/((c-a)*(d-b)+(xx-x)*(yy-y)-overlap))
    frames.append(dict(**row, stamp=s['stamp'], boxes=boxes, ious=ious, hit=max(ious,default=0)>=.5))
assert len(frames)==16
point_labels=list(csv.DictReader((labels/'point_labels.csv').open()))
points=json.loads((root/'point_samples.json').read_text())
assert len(points)==len(point_labels)==32 and all(p['id']==l['id'] for p,l in zip(points,point_labels))
res=dict(frames=frames, moving_instances=sum(bool(r['moving_xyxy_320']) for r in frames),
         hits=sum(r['hit'] for r in frames), box_count=sum(len(r['boxes']) for r in frames),
         points=[dict(**p, label=l['label'],reason=l['reason']) for p,l in zip(points,point_labels)],
         point_counts=Counter(l['label'] for l in point_labels))
(root/'results.json').write_text(json.dumps(res,indent=2))
print(res['moving_instances'],res['hits'],res['box_count'],res['point_counts'])
print([(r['id'],r['ious']) for r in frames if r['ious']])
