"""Extract causal RGB pedestrian boxes and aligned foreground depth for D arms."""
import sys
import time
import cv2
import numpy as np
import rosbag

rgb = '/camera/color/image_raw/compressed'
depth = '/camera/aligned_depth_to_color/image_raw/compressedDepth'
cv2.setNumThreads(1)
hog = cv2.HOGDescriptor()
hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
depth_frames = []
with rosbag.Bag(sys.argv[1]) as bag, open(sys.argv[2], 'x') as out:
    for topic, msg, _ in bag.read_messages(topics=[rgb, depth]):
        stamp = msg.header.stamp.to_nsec()
        if topic == depth:
            depth_frames = (depth_frames + [(stamp, msg.data)])[-4:]
            continue
        begin = time.perf_counter()
        img = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        img = cv2.resize(img, (320, 240))
        boxes, _ = hog.detectMultiScale(img, winStride=(8, 8), padding=(8, 8), scale=1.05)
        recent = [(t, buf) for t, buf in depth_frames if 0 <= stamp-t <= 40000000]
        z = None
        if len(boxes) and recent:
            _, buf = max(recent, key=lambda pair: pair[0])
            pos = buf.find(b'\x89PNG')
            if pos >= 0:
                z = cv2.imdecode(np.frombuffer(buf[pos:], np.uint8), cv2.IMREAD_UNCHANGED)
        values = []
        for x, y, w, h in boxes:
            distance = -1.
            if z is not None and z.dtype == np.uint16 and z.shape == (480, 640):
                core = z[2*y+h//2:2*y+3*h//2, 2*x+w//2:2*x+3*w//2]
                valid = core[(core > 300) & (core < 12000)]
                if len(valid) >= 16:
                    distance = np.median(valid) / 1000.
            values.extend([x, y, w, h, distance])
        print(stamp, (time.perf_counter()-begin)*1000, len(boxes), *values, file=out)
