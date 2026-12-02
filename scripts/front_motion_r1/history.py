"""Save the third preceding RGB as received, and its header, for each audit frame."""
import json
import sys
from collections import deque
from pathlib import Path
import rosbag

samples,bag,dest=map(Path,sys.argv[1:])
targets={s['stamp'] for s in json.loads(samples.read_text())}
dest.mkdir(exist_ok=True)
last=deque(maxlen=3)
pairs={}
with rosbag.Bag(str(bag)) as stream:
    for _,msg,_ in stream.read_messages(topics=['/camera/color/image_raw/compressed']):
        t=msg.header.stamp.to_nsec()
        if t in targets:
            prev,data=last[0]
            assert len(last)==3 and prev<t
            (dest/f'{t}.jpg').write_bytes(data)
            pairs[t]=prev
        last.append((t,msg.data))
assert len(pairs)==len(targets)
(dest/'pairs.json').write_text(json.dumps(pairs))
