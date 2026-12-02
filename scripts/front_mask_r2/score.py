"""Score paired detections and point decisions with explicit unknown denominators."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import cv2

def iou(a,b):
    area=lambda v:(v[2]-v[0])*(v[3]-v[1])
    overlap=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    return overlap/(area(a)+area(b)-overlap)

def detections(frames,pred):
    out=[]
    for f in frames:
        gt=f['moving']; matched=set()
        boxes=pred(f)
        for v,i,j in sorted(((iou(a,b),i,j) for i,a in enumerate(gt) for j,b in enumerate(boxes)),reverse=True):
            if v>=.5 and not any(k==i or l==j for k,l in matched):matched.add((i,j))
        near=[i for i,(x,y,xx,yy) in enumerate(gt) if yy-y>=120 and min(x,y,320-xx,240-yy)<=3]
        out.append(dict(id=f['id'], gt=len(gt), hits=len(matched), near=len(near),
                        near_hits=sum(i in near for i,_ in matched), unmatched=len(boxes)-len(matched)))
    return {k:sum(v[k] for v in out) for k in ('gt','hits','near','near_hits','unmatched')},out

root,dev=map(Path,sys.argv[1:])
old=json.loads((dev/'results.json').read_text())
def framescores(frames,maskdir):
    pred=json.loads((maskdir/'pred.json').read_text())
    return {k:detections(frames,fn) for k,fn in [('old',lambda f:f['boxes']),
                ('new',lambda f:pred[str(f['stamp'])]['boxes'])]}
for f in old['frames']:
    f['moving']=[list(map(int,f['moving_xyxy_320'].split()))] if f['moving_xyxy_320'] else []
points=Counter()
for p in old['points']:
    mask=cv2.imread(str(root/'devmasks'/f"{p['stamp']}.png"),0)
    inside=bool(mask[int(p['y']),int(p['x'])])
    cut=inside and p['depth_m'] is not None and abs(p['depth_m']-p['lidar_z'])<=.30
    points[(p['label'],'reject' if cut else 'keep')]+=1
result=dict(dev_frames=framescores(old['frames'],root/'devmasks'),dev_points={','.join(k):v for k,v in points.items()})
if (root/'points.json').exists():
    script=Path(__file__).resolve().parent
    frames=json.loads((root/'samples.json').read_text())
    labs=list(csv.DictReader((script/'frames.csv').open()))
    assert len(frames)==len(labs)==32
    for f,l in zip(frames,labs):
        assert f['id']==l['id']
        f.update(boxes=f['old_boxes'],moving=[list(map(int,b.split())) for b in l['boxes'].split('|') if b])
    result['test_frames']=framescores(frames,root/'masks')
    pts=json.loads((root/'points.json').read_text())
    labels=list(csv.DictReader((script/'points.csv').open()))
    assert len(labels)==len(pts['chosen'])
    counter=Counter()
    for p,l in zip(pts['chosen'],labels):
        assert p['id']==l['id'] and l['label'] in ('static','moving','unknown')
        counter[('old' if p['old'] else 'new_only',l['label'],'reject' if p['new'] else 'keep')]+=1
    result.update(test_points={','.join(k):v for k,v in counter.items()},pool_sizes=pts['sizes'])
(root/'scores.json').write_text(json.dumps(result,indent=2))
for k,v in result.items():
    print(k, {a:z[0] for a,z in v.items()} if k.endswith('frames') else v)
