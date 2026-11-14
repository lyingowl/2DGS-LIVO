#!/usr/bin/env python3
"""GS-A2 prepare stage 2 (gs_env): YOLOv8n-pose on the 140 s RGB frames.

Reuses the already published E-A1 boxes verbatim for matching identities, runs
the existing n-pose weights on the remaining frames, and writes the frozen
detection cache plus the fixed40 evaluation person-exclusion masks from the
same cache (independent of any GS prediction).
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A2_ROOT = WORKTREE / 'output/stage_sota/gs_a2'
DUMP = A2_ROOT / 'prepare/dump_detections.json'
EA1_BOXES = WORKTREE / 'output/ea1/yolo_boxes_kf.json'
RUN003_KEYFRAMES = WORKTREE / 'output/record_run_v3/recordings/run_003/keyframes'
YOLO_WEIGHTS = WORKTREE / 'output/ra1_pilot/yolov8n-pose.pt'
FIXED40 = (WORKTREE / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
           'fixed40_eval_manifest.json')
OUT = A2_ROOT / 'prepare'
CONF = 0.25
IMGSZ = 640
WINDOW_SEC = 140.0
PERSON_BOX_DILATE = 5  # pixels for the conservative background evaluation mask


def _ea1_md5_map():
    """Map E-A1 keyframe index -> RGB md5 by re-hashing the published image."""
    boxes = json.loads(EA1_BOXES.read_text())
    out = {}
    for key, value in boxes.items():
        ts = int(key)
        npz = RUN003_KEYFRAMES / ('%06d.npz' % ts)
        if not npz.exists():
            continue
        img = np.load(npz, allow_pickle=True)['image']
        # The keyframe NPZ stores BGR; canonical identity is the RGB digest.
        rgb = np.ascontiguousarray(img[:, :, ::-1])
        out[hashlib.md5(rgb.tobytes()).hexdigest()] = value
    return out


def main():
    import cv2
    from ultralytics import YOLO
    payload = json.loads(DUMP.read_text())
    items = payload['items']
    t0 = min(it['ts'] for it in items)
    in_window = [it for it in items if it['ts'] < t0 + WINDOW_SEC]
    ea1 = _ea1_md5_map()
    model = YOLO(str(YOLO_WEIGHTS))
    detections = {}
    sources = {'ea1_reused': 0, 'yolo': 0, 'empty_after_detect': 0}
    started = time.time()
    for index, item in enumerate(in_window):
        md5 = item['md5']
        if md5 in ea1:
            detections[md5] = ea1[md5]
            sources['ea1_reused'] += 1
            continue
        img_path = Path(payload['dump_dir']) / item['image']
        img = cv2.imread(str(img_path))
        if img is None:
            detections[md5] = []
            sources['empty_after_detect'] += 1
            continue
        if img.shape[0] != 240 or img.shape[1] != 320:
            img = cv2.resize(img, (320, 240), interpolation=cv2.INTER_NEAREST)
        result = model.predict(img, conf=CONF, imgsz=IMGSZ, verbose=False)[0]
        boxes = []
        for i in range(len(result.boxes)):
            x0, y0, x1, y1 = result.boxes.xyxy[i].cpu().numpy().tolist()
            boxes.append([float(x0), float(y0), float(x1), float(y1),
                          float(result.boxes.conf[i])])
        detections[md5] = boxes
        sources['yolo' if boxes else 'empty_after_detect'] += 1
    elapsed = time.time() - started
    detections_payload = dict(
        schema='gs-a2-detections-v1',
        bag=payload['bag'], bag_sha256=payload['bag_sha256'],
        conf=CONF, imgsz=IMGSZ, weights=str(YOLO_WEIGHTS),
        ea1_cache=str(EA1_BOXES), run003_keyframes=str(RUN003_KEYFRAMES),
        identities=len(detections), sources=sources,
        wall_time_sec=elapsed, in_window=len(in_window),
        total_dump=len(items), t0=t0, window_sec=WINDOW_SEC,
        detections=detections,
    )
    out = OUT / 'semantic_detections.json'
    out.write_text(json.dumps(detections_payload, indent=2, sort_keys=True) + '\n')

    # Frozen evaluation person-exclusion masks for all 40 fixed40 images.
    manifest = json.loads(FIXED40.read_text())
    (OUT / 'eval_masks').mkdir(exist_ok=True)
    import cv2
    for entry in manifest['cameras']:
        ordinal = int(entry['ordinal'])
        gt_path = Path(entry['image_path'])
        img = cv2.imread(str(gt_path))
        if img is None:
            print('missing fixed40 image', gt_path)
            continue
        md5 = entry['image_md5']
        boxes = detections.get(md5) or []
        mask = np.zeros(img.shape[:2], dtype=np.uint8)
        for box in boxes:
            x0, y0, x1, y1 = [int(round(v)) for v in box[:4]]
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(img.shape[1] - 1, x1), min(img.shape[0] - 1, y1)
            if x1 >= x0 and y1 >= y0:
                cv2.rectangle(mask, (x0, y0), (x1, y1), 1, -1)
        mask = cv2.dilate(mask, np.ones((11, 11), np.uint8), iterations=1)
        cv2.imwrite(str(OUT / 'eval_masks' / ('person_masks_%02d.png' % ordinal)),
                    mask * 255)
        overlay = img.copy()
        if mask.any():
            overlay[mask > 0] = (0.35 * overlay[mask > 0]
                                 + 0.65 * np.array([0, 0, 255], dtype=np.uint8)[None, :])
        cv2.imwrite(str(OUT / 'eval_masks' / ('overlay_gt_%02d.png' % ordinal)), overlay)
    summary = dict(
        schema='gs-a2-prepare-yolo-v1', identities=len(detections),
        sources=sources, wall_time_sec=elapsed,
        in_window_records=len(in_window), out=str(out),
        eval_masks=str(OUT / 'eval_masks'),
        fixed40_identities_covered=int(sum(
            1 for e in manifest['cameras'] if e['image_md5'] in detections)),
        fixed40_total=len(manifest['cameras']),
    )
    (OUT / 'prepare_detections_summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n')
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
