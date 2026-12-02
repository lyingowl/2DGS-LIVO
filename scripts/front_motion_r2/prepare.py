"""Freeze new D02 audit epochs, or reuse the D03 diagnostic epochs."""
import json
import sys
from collections import deque
from pathlib import Path

import numpy as np
import rosbag

root, prior, bag = map(Path, sys.argv[1:4])
rgb = '/camera/color/image_raw/compressed'
depth = '/camera/aligned_depth_to_color/image_raw/compressedDepth'
if bag.stem == 'Dynamic02':
    excluded = np.array([s['stamp'] for s in json.loads((prior/'samples.json').read_text())])
    stamps = np.array([int(r.split()[0]) for r in (prior/'regions.txt').open()])
    trace = next(prior.glob('Dynamic02.*/Dboth/state.txt'))
    lio = {int(r[13]) for line in trace.open() if (r:=line.split())[8]=='L'}
    chosen = []
    for i, group in enumerate(np.array_split(stamps, 48)):
        valid = [int(t) for t in group if t in lio and np.min(abs(excluded-t))>1_100_000_000]
        if valid:
            t=min(valid,key=lambda t:abs(t-int(group[len(group)//2])))
            j=int(np.searchsorted(stamps,t))
            chosen.append(dict(id=f'F{i+1:02}',stamp=t,
                               context=list(map(int,stamps[[max(0,j-15),j,min(len(stamps)-1,j+15)]]))))
else:
    chosen=json.loads((prior/'samples.json').read_text())
frames=root/'frames'
history=root/'history'
for path in (frames,history):path.mkdir(parents=True,exist_ok=True)
centers={s['stamp']:s for s in chosen}
wanted={t for s in chosen for t in s['context']}
last_rgb=deque(maxlen=3)
last_depth=deque(maxlen=4)
with rosbag.Bag(str(bag)) as stream:
    for topic,msg,_ in stream.read_messages(topics=[rgb,depth]):
        t=msg.header.stamp.to_nsec()
        if topic==depth:
            last_depth.append((t,msg.data))
            continue
        if t in wanted:(frames/f'{t}.jpg').write_bytes(msg.data)
        valid=[pair for pair in last_depth if 0<=t-pair[0]<=40_000_000]
        source=max(valid,key=lambda v:v[0]) if valid else None
        if t in centers:
            s=centers[t]
            past,img,pdepth=last_rgb[0]
            assert len(last_rgb)==3 and past<t
            s['past']=past
            (history/f'{t}.jpg').write_bytes(img)
            for directory,pair,key,epoch in [(frames,source,'depth_stamp',t),(history,pdepth,'past_depth_stamp',past)]:
                s.pop(key,None)
                if pair is None:continue
                stamp,data=pair
                start=data.find(b'\x89PNG')
                if start<0:continue
                assert 0<=epoch-stamp<=40_000_000
                (directory/f'{t}.png').write_bytes(data[start:])
                s[key]=stamp
        last_rgb.append((t,msg.data,source))
assert all('past' in s for s in chosen)
(root/'samples.json').write_text(json.dumps(chosen,indent=2))
(root/'targets.txt').write_text(''.join(f"{s['stamp']}\n" for s in chosen))
