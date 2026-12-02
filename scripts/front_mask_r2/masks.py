"""Compute the frozen LR-ASPP person contours for each unique sampled RGB."""
import json
import hashlib
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image
from torchvision.models.segmentation import LRASPP_MobileNet_V3_Large_Weights, lraspp_mobilenet_v3_large

weights, frames, samples, dest = map(Path, sys.argv[1:])
assert hashlib.sha256(weights.read_bytes()).hexdigest().startswith('d234d4ea')
torch.set_num_threads(4)
profile = LRASPP_MobileNet_V3_Large_Weights.DEFAULT
model = lraspp_mobilenet_v3_large(weights=None, weights_backbone=None, num_classes=21)
model.load_state_dict(torch.load(weights, map_location='cpu', weights_only=True))
model.eval()
transform = profile.transforms()
person = profile.meta['categories'].index('person')
dest.mkdir(exist_ok=True)
records = {}
with torch.inference_mode():
    for stamp in sorted({s['stamp'] for s in json.loads(samples.read_text())}):
        start = time.monotonic()
        rgb = Image.open(frames/f'{stamp}.jpg').convert('RGB')
        pred = model(transform(rgb).unsqueeze(0))['out'][0].argmax(dim=0)
        mask = cv2.resize((pred==person).numpy().astype(np.uint8),(320,240),interpolation=cv2.INTER_NEAREST)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        boxes = []
        for index, (x,y,w,h,area) in enumerate(stats[1:],1):
            if area < 64:
                mask[labels==index]=0
            else:
                boxes.append(list(map(int,(x,y,x+w,y+h))))
        cv2.imwrite(str(dest/f'{stamp}.png'),mask*255)
        records[stamp] = dict(boxes=boxes,ms=(time.monotonic()-start)*1000)
(dest/'pred.json').write_text(json.dumps(records))
