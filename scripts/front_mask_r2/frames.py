"""Freeze paired LIO/RGB samples and extract causal depth plus blinded motion context."""
import json
import sys
from collections import deque
from pathlib import Path
import cv2
import numpy as np
import rosbag

root, bag = map(Path,sys.argv[1:])
rgb='/camera/color/image_raw/compressed'
depth='/camera/aligned_depth_to_color/image_raw/compressedDepth'
regions=[line.split() for line in (root/'regions.txt').open()]
stamps=[int(r[0]) for r in regions]
assert stamps==sorted(set(stamps))
index={t:i for i,t in enumerate(stamps)}
states=next(root.glob(f'{bag.stem}.*/Dboth/state.txt'))
lio=np.array([int(r[13]) for line in states.open() if (r:=line.split())[8]=='L'],dtype=np.int64)
samples=[]
for i in range(32):
    target=stamps[(2*i+1)*len(stamps)//64]
    stamp=int(lio[np.argmin(abs(lio-target))])
    assert abs(target-stamp)<=150000000
    j=index[stamp]
    r=regions[j]
    boxes=[]
    for k in range(int(r[2])):
        x,y,w,h=map(int,r[3+k*5:7+k*5]);boxes.append([x,y,x+w,y+h])
    samples.append(dict(id=f'F{i+1:02}',stamp=stamp,target=target,old_boxes=boxes,
                        context=[stamps[max(j-15,0)],stamp,stamps[min(j+15,len(stamps)-1)]]))
wanted={t for s in samples for t in s['context']}
cache=deque(maxlen=4)
out=root/'frames'
out.mkdir(exist_ok=True)
with rosbag.Bag(str(bag)) as stream:
    for topic,msg,_ in stream.read_messages(topics=[rgb,depth]):
        t=msg.header.stamp.to_nsec()
        if topic==depth:
            cache.append((t,msg.data))
        elif t in wanted:
            (out/f'{t}.jpg').write_bytes(msg.data)
            for s in samples:
                if s['stamp']!=t:continue
                recent=[(dt,b) for dt,b in cache if 0<=t-dt<=40000000]
                if recent:
                    dt,b=max(recent,key=lambda a:a[0]);j=b.find(b'\x89PNG')
                    if j>=0:
                        (out/f'{t}.png').write_bytes(b[j:])
                        s['depth_stamp']=dt
(root/'samples.json').write_text(json.dumps(samples,indent=2))
for batch in range(8):
    tiles=[]
    for s in samples[4*batch:4*batch+4]:
        pictures=[cv2.resize(cv2.imread(str(out/f'{t}.jpg')),(320,240)) for t in s['context']]
        cv2.putText(pictures[0],s['id'],(4,20),0,.65,(0,255,255),2)
        tiles.append(np.hstack(pictures))
    cv2.imwrite(str(root/f'blind{batch}.jpg'),np.vstack(tiles))
