"""Sample actual R2 reject decisions without consulting either motion arm."""
import json
import sys
from pathlib import Path
import cv2
import numpy as np

root=Path(sys.argv[1])
frames=root/'frames'
samples=json.loads((root/'samples.json').read_text())
by_stamp={s['stamp']:s for s in samples}
cache={}
for t,s in by_stamp.items():
    if 'depth_stamp' not in s:continue
    mask=cv2.imread(str(root/'masks'/f'{t}.png'),0)
    depth=cv2.imread(str(frames/f'{t}.png'),-1)
    assert depth.dtype==np.uint16 and depth.shape==(480,640)
    cache[t]=(mask,depth)
pool=[]
matches={t:0 for t in by_stamp}
projected={t:0 for t in by_stamp}
projection=Path(sys.argv[3]) if len(sys.argv)>3 else root/'ws/src/fast_livo/Log/projected.txt'
for line in projection.open():
    t,x,y,z,old=line.split()
    t=int(t)
    if t not in by_stamp:continue
    projected[t]+=1
    matches[t]+=int(old)
    if t not in cache:continue
    mask,depth=cache[t]
    x,y,z=map(float,(x,y,z))
    if not mask[int(y),int(x)]:continue
    u,v=int(2*x),int(2*y)
    patch=depth[max(0,v-2):v+3,max(0,u-2):u+3]
    valid=patch[patch>0]
    if not valid.size:continue
    d=float(np.median(valid))*.001
    if abs(z-d)<=.30:pool.append(dict(stamp=t,x=x,y=y,z=z,depth=d))
sequence=sys.argv[2] if len(sys.argv)>2 else 'Dynamic03'
trace=next(root.glob(f'{sequence}.*/Dboth/state.txt'))
counts={int(r[13]):int(r[10]) for line in trace.open() if (r:=line.split())[8]=='L'}
census_path=root/'ws/src/fast_livo/Log/census.txt'
if census_path.exists():
    census={int(t):(int(n),int(removed)) for t,_,n,removed in
            (line.split() for line in census_path.read_text().splitlines())}
    assert set(census)==set(matches)
    assert all((projected[t],matches[t])==census[t] for t in matches)
else:
    assert all(projected[t]>0 for t in matches)
assert all(matches[t]==counts[t] for t in matches)
assert all(p['stamp']<=q['stamp'] for p,q in zip(pool,pool[1:]))
n=min(len(pool),48)
chosen=[pool[(2*i+1)*len(pool)//(2*n)] for i in range(n)]
for i,p in enumerate(chosen):
    t=p['stamp']; p['id']=f'P{i+1:02}'
    context=by_stamp[t]['context']
    tiles=[cv2.resize(cv2.imread(str(frames/f'{stamp}.jpg')),(320,240)) for stamp in context]
    rgb=cv2.imread(str(frames/f'{t}.jpg'))
    x,y=int(2*p['x']),int(2*p['y'])
    padded=cv2.copyMakeBorder(rgb,48,48,48,48,cv2.BORDER_REPLICATE)
    zoom=cv2.resize(padded[y:y+96,x:x+96],(240,240))
    cv2.circle(zoom,(120,120),7,(0,255,255),1)
    cv2.circle(tiles[1],(int(p['x']),int(p['y'])),6,(0,255,255),1)
    cv2.putText(tiles[0],p['id'],(5,21),0,.7,(0,255,255),2)
    cv2.putText(zoom,f"{p['z']:.2f} / {p['depth']:.2f}",(5,232),0,.6,(0,255,255),1)
    if i%4==0:rows=[]
    rows.append(np.hstack([*tiles,zoom]))
    if i%4==3 or i==n-1:cv2.imwrite(str(root/f'points{i//4}.jpg'),np.vstack(rows))
(root/'points.json').write_text(json.dumps(dict(pool=len(pool),projected=sum(projected.values()),chosen=chosen),indent=2))
