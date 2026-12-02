"""Pair each frozen point index to the replicated decision and render inspection sheets."""
from pathlib import Path
import json
import sys
import cv2
import numpy as np

root, old = map(Path, sys.argv[1:3])
samples=json.loads((root/'samples.json').read_text())
raw=(root/'ws/src/fast_livo/Log/rejected.txt').read_text().splitlines()
points={}
for line in raw:
    t,x,y,z=line.split()
    points.setdefault(int(t),[]).append(tuple(map(float,(x,y,z))))
def counts(path):
    return {int(r[13]):int(r[10]) for line in path.open() if (r:=line.split())[8]=='L'}
old_counts=counts(old/'Dynamic02.Fx9MCW/Dboth/state.txt')
new_counts=counts(next(root.glob('Dynamic02.*/Dboth/state.txt')))
if new_counts!=old_counts or any(len(points.get(t,[]))!=v for t,v in old_counts.items()):
    raise ValueError('reject counts or timestamps differ; do not assign old ordinals silently')
print('LIO frames',len(old_counts),'rejected',len(raw))
records=[]
for s in samples[16:]:
    x,y,z=points[s['stamp']][s['offset']]
    rgb=[cv2.resize(cv2.imread(str(root/'frames'/f'{t}.jpg')), (320,240)) for t in s['context']]
    depth=cv2.imread(str(root/'frames'/f"{s['stamp']}.png"),cv2.IMREAD_UNCHANGED)
    u,v=int(2*x),int(2*y)
    patch=depth[max(0,v-2):v+3,max(0,u-2):u+3]
    valid=patch[patch>0]
    dd=float(np.median(valid)/1000) if len(valid) else None
    records.append(dict(id=s['id'],stamp=s['stamp'],offset=s['offset'],x=x,y=y,lidar_z=z,depth_m=dd))
    target=rgb[1].copy()
    c=(int(x),int(y))
    cv2.circle(target,c,7,(0,255,255),1)
    cv2.drawMarker(target,c,(0,255,255),cv2.MARKER_CROSS,3,1)
    cv2.putText(rgb[0],s['id'],(8,21),0,.7,(0,255,255),2)
    tiles=[rgb[0],target,rgb[2]]
    cv2.putText(target,f'{z:.2f} / {dd if dd else 0:.2f} m',(6,233),0,.53,(0,255,255),1)
    if (len(records)-1)%4==0: rows=[]
    rows.append(np.hstack(tiles))
    if len(records)%4==0:cv2.imwrite(str(root/f'point{len(records)//4}.jpg'),np.vstack(rows))
(root/'point_samples.json').write_text(json.dumps(records,indent=2))
