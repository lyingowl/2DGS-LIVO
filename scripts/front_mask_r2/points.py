"""Compare gates on actual projected points and emit balanced blinded point sheets."""
import json
import sys
from pathlib import Path
import cv2
import numpy as np

root=Path(sys.argv[1])
samples=json.loads((root/'samples.json').read_text())
by_stamp={s['stamp']:s for s in samples}
groups={t:[] for t in by_stamp}
for line in (root/'ws/src/fast_livo/Log/projected.txt').open():
    t,x,y,z,old=line.split()
    if int(t) in groups:groups[int(t)].append((float(x),float(y),float(z),int(old)))
states=next(root.glob('Dynamic01.*/Dboth/state.txt'))
expected={int(r[13]):int(r[10]) for line in states.open() if (r:=line.split())[8]=='L'}
pools=[[],[]]
for t,group in groups.items():
    assert group and sum(p[3] for p in group)==expected[t]
    mask=cv2.imread(str(root/'masks'/f'{t}.png'),0)
    depth=cv2.imread(str(root/'frames'/f'{t}.png'),-1) if 'depth_stamp' in by_stamp[t] else None
    if depth is not None:assert depth.shape==(480,640) and depth.dtype==np.uint16
    for x,y,z,old in group:
        contour=bool(mask[int(y),int(x)])
        if not (old or contour):continue
        u,v=int(2*x),int(2*y)
        d=None
        if depth is not None:
            patch=depth[max(0,v-2):v+3,max(0,u-2):u+3]
            valid=patch[patch>0]
            if valid.size:d=float(np.median(valid))/1000
        new=contour and d is not None and abs(d-z)<=.30
        if old or new:
            pools[0 if old else 1].append(dict(stamp=t,x=x,y=y,z=z,d=d,old=bool(old),new=new,mask=contour))
chosen=[]
for pool in pools:
    n=min(24,len(pool))
    chosen.extend(pool[(2*i+1)*len(pool)//(2*n)] for i in range(n))
np.random.default_rng(37).shuffle(chosen)
for i,p in enumerate(chosen):
    p['id']=f'P{i+1:02}'
    s=by_stamp[p['stamp']]
    tiles=[cv2.resize(cv2.imread(str(root/'frames'/f'{t}.jpg')),(320,240)) for t in s['context']]
    rgb=cv2.imread(str(root/'frames'/f"{p['stamp']}.jpg"))
    x,y=int(p['x']*2),int(p['y']*2)
    padded=cv2.copyMakeBorder(rgb,48,48,48,48,cv2.BORDER_REPLICATE)
    zoom=cv2.resize(padded[y:y+96,x:x+96],(240,240))
    cv2.circle(zoom,(120,120),7,(0,255,255),1)
    cv2.circle(tiles[1],(int(p['x']),int(p['y'])),6,(0,255,255),1)
    cv2.putText(tiles[0],p['id'],(5,22),0,.7,(0,255,255),2)
    cv2.putText(zoom,f"{p['z']:.2f} / {p['d'] or 0:.2f}",(5,232),0,.6,(0,255,255),1)
    if i%4==0:rows=[]
    rows.append(np.hstack([*tiles,zoom]))
    if i%4==3 or i==len(chosen)-1:cv2.imwrite(str(root/f'points{i//4}.jpg'),np.vstack(rows))
(root/'points.json').write_text(json.dumps(dict(sizes=list(map(len,pools)),chosen=chosen),indent=2))
