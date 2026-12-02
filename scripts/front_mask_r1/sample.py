"""Extract frozen samples and temporally adjacent RGB/depth from the D02 bag."""
import sys
import json
from collections import deque
from pathlib import Path

import cv2
import numpy as np
import rosbag

old, dest, bag = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
rgb = '/camera/color/image_raw/compressed'
depth = '/camera/aligned_depth_to_color/image_raw/compressedDepth'
rows = [line.split() for line in (old/'regions.txt').open()]
stamps = [int(r[0]) for r in rows]
indices = {t:i for i,t in enumerate(stamps)}
states = [r for line in (old/'Dynamic02.Fx9MCW/Dboth/state.txt').open()
          if (r:=line.split())[8]=='L']
counts = np.cumsum([int(r[10]) for r in states])
samples = []
for i in range(16):
    samples.append(dict(id=f'F{i+1:02}', index=int((i+.5)*len(rows)/16)))
for i in range(32):
    ordinal = int((i+.5)*counts[-1]/32)
    j = int(np.searchsorted(counts, ordinal, side='right'))
    samples.append(dict(id=f'P{i+1:02}', index=indices[int(states[j][13])],
                        offset=int(ordinal-(counts[j-1] if j else 0)), ordinal=ordinal))
wanted = set()
for s in samples:
    i=s['index']
    s.update(stamp=stamps[i], context=[stamps[max(0,i-15)],stamps[i],stamps[min(len(stamps)-1,i+15)]])
    wanted.update(s['context'])
cache = deque(maxlen=4)
out=dest/'frames'
out.mkdir(exist_ok=True)
with rosbag.Bag(bag) as stream:
    for topic,msg,_ in stream.read_messages(topics=[depth,rgb]):
        t=msg.header.stamp.to_nsec()
        if topic==depth:
            cache.append((t,msg.data))
        elif t in wanted:
            (out/f'{t}.jpg').write_bytes(msg.data)
            recent=[(dt,b) for dt,b in cache if 0<=t-dt<=40000000]
            if recent:
                dt,b=max(recent,key=lambda v:v[0])
                start=b.find(b'\x89PNG')
                if start>=0:
                    (out/f'{t}.png').write_bytes(b[start:])
                    for s in samples:
                        if s['stamp']==t:s['depth_stamp']=dt
(dest/'samples.json').write_text(json.dumps(samples,indent=2))
for batch in range(4):
    montage=[]
    for s in samples[4*batch:4*batch+4]:
        tiles=[cv2.resize(cv2.imread(str(out/f'{t}.jpg')), (320,240)) for t in s['context']]
        cv2.putText(tiles[0],s['id'],(4,20),0,.65,(0,255,255),2)
        montage.append(np.hstack(tiles))
    cv2.imwrite(str(dest/f'blind{batch}.jpg'),np.vstack(montage))
