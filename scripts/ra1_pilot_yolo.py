"""R-A1-PILOT（plan.md §9.15 选项 a-1 阶段 1）：YOLOv8 零样本人检测前置测试。

在 D-01 15 帧标注集（kf150..290 步长 10，9 动态 + 6 静态）上跑
YOLOv8n-pose（COCO 预训练，conf=0.25），与 labelme 参考矩形对照：
- per-frame + pooled 2D bbox P/R（IoU≥0.5，贪心匹配）
- per-frame AP50（COCO 101 点插值）
- 静态帧 / 含静止人动态帧的未被匹配检测单列（边界报告）
- 可视化（GT 绿 / 检测红 + conf）

评估语义冻结见 docs/stage3/ra1_pilot_protocol.md。

运行（gs_env, CUDA）：
  conda run -n gs_env python -B scripts/ra1_pilot_yolo.py
"""
import argparse
import csv
import hashlib
import json
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

import numpy as np
import cv2
from PIL import Image

from t3_eval_mask import rasterize_labelme  # noqa: E402  (bbox GT 提取复用其形状解析)

WIDTH, HEIGHT = 320, 240
CONF = 0.25
IMGSZ = 640
IOU_THR = 0.5
LABELS_DIR = REPO / 'output/stage3_annotation/frames'
OUT_DIR = REPO / 'output/ra1_pilot'
WEIGHTS = OUT_DIR / 'yolov8n-pose.pt'


def load_gt_boxes(labelme_json, width, height):
    """GT boxes from labelme shapes labelled dynamic_human/dynamic (bbox = shape extent)."""
    boxes = []
    if not labelme_json.exists():
        return boxes
    data = json.loads(labelme_json.read_text())
    for shape in data.get('shapes', []):
        if shape.get('label') not in ('dynamic_human', 'dynamic'):
            continue
        pts = np.asarray(shape['points'], dtype=np.float32)
        if len(pts) < 2:
            continue
        x0, y0 = min(pts[:, 0]), min(pts[:, 1])
        x1, y1 = max(pts[:, 0]), max(pts[:, 1])
        boxes.append([x0, y0, x1, y1])
    return boxes


def iou(a, b):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    iw = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    ih = max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    area_a = max(0.0, ax1 - ax0) * max(0.0, ay1 - ay0)
    area_b = max(0.0, bx1 - bx0) * max(0.0, by1 - by0)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def match_greedy(gt_boxes, det_boxes):
    """Per-frame greedy matching by IoU>=0.5, one detection per GT.
    Returns (tp, fp); fp = detections not matched."""
    matched_det = set()
    n_tp = 0
    for gt in gt_boxes:
        best_iou, best_idx = IOU_THR, None
        for idx, det in enumerate(det_boxes):
            if idx in matched_det:
                continue
            i = iou(gt, det)
            if i >= best_iou:
                best_iou, best_idx = i, idx
        if best_idx is not None:
            matched_det.add(best_idx)
            n_tp += 1
    n_fp = len(det_boxes) - n_tp
    return n_tp, n_fp


def ap50_from_scores(gt_boxes, det_boxes, det_confs):
    """COCO-style 101-pt interpolated AP with IoU=0.5 (per frame with GT)."""
    order = np.argsort(-np.asarray(det_confs))
    det_boxes = [det_boxes[i] for i in order]
    matched_det = set()
    tp_flags = []
    for det_idx, det in enumerate(det_boxes):
        best_iou, best_gt = IOU_THR, None
        for gt_idx, gt in enumerate(gt_boxes):
            if gt_idx in matched_det:
                continue
            i = iou(gt, det)
            if i >= best_iou:
                best_iou, best_gt = i, gt_idx
        if best_gt is not None:
            matched_det.add(best_gt)
            tp_flags.append(1)
        else:
            tp_flags.append(0)
    tp_flags = np.asarray(tp_flags, dtype=float)
    if len(gt_boxes) == 0 or tp_flags.sum() == 0:
        return None
    n_gt = len(gt_boxes)
    cum_tp = np.cumsum(tp_flags)
    rec = cum_tp / n_gt
    prec = cum_tp / (np.arange(len(tp_flags)) + 1)
    ap = 0.0
    for t in np.linspace(0.0, 1.0, 101):
        mask = rec >= t
        ap += prec[mask].max() if mask.any() else 0.0
    return ap / 101.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights', default=str(WEIGHTS))
    args = ap.parse_args()

    from ultralytics import YOLO
    model = YOLO(args.weights)
    sha = hashlib.sha256(Path(args.weights).read_bytes()).hexdigest()
    wsize = Path(args.weights).stat().st_size

    csv_path = LABELS_DIR / 'stage3_annotation_template.csv'
    scope = []
    with open(csv_path, newline='') as f:
        for r in csv.DictReader(f):
            scope.append({'kf': int(r['kf']), 'sem': r['dynamic_semantics'],
                          'static_human': r['static_human_present'] == 'yes'})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    viz_dir = OUT_DIR / 'yolo_visualizations'
    viz_dir.mkdir(parents=True, exist_ok=True)

    pooled = {'tp': 0, 'fp': 0, 'gt': 0}
    per_frame = []
    for s in scope:
        kf = s['kf']
        image_path = LABELS_DIR / f'kf{kf:06d}_rgb.png'
        img = np.asarray(Image.open(image_path))
        json_path = LABELS_DIR / f'kf{kf:06d}_rgb.json'
        gt_boxes = [np.clip(np.asarray(b, dtype=float), 0, WIDTH - 1) for b in
                    load_gt_boxes(json_path, WIDTH, HEIGHT)]
        gt_boxes = [[b[0], b[1], b[2], b[3]] for b in gt_boxes]

        t0 = time.time()
        res = model.predict(img, conf=CONF, imgsz=IMGSZ, verbose=False)[0]
        infer_ms = (time.time() - t0) * 1000.0

        dets = []
        for i in range(len(res.boxes)):
            x0, y0, x1, y1 = res.boxes.xyxy[i].cpu().numpy().tolist()
            conf = float(res.boxes.conf[i])
            dets.append({'xyxy': [float(max(0, x0)), float(max(0, y0)),
                                  float(min(WIDTH, x1)), float(min(HEIGHT, y1))],
                         'conf': round(conf, 4),
                         'cls': int(res.boxes.cls[i])})
        det_boxes = [d['xyxy'] for d in dets]
        det_confs = [d['conf'] for d in dets]

        tp, fp = match_greedy(gt_boxes, det_boxes)
        ap50 = ap50_from_scores(gt_boxes, det_boxes, det_confs)
        iou_max = max([iou(g, d) for g in gt_boxes for d in det_boxes], default=0.0)

        pooled['tp'] += tp; pooled['fp'] += fp; pooled['gt'] += len(gt_boxes)
        per_frame.append({
            'kf': kf, 'semantics': s['sem'], 'static_human_present': s['static_human'],
            'gt_boxes': len(gt_boxes), 'dets': len(dets), 'det_boxes': dets,
            'tp': tp, 'fp': fp, 'ap50': round(ap50, 4) if ap50 is not None else None,
            'max_iou_gt': round(iou_max, 4),
            'infer_ms': round(infer_ms, 1),
        })
        print(f'kf{kf:6d} {s["sem"][:3]} gt={len(gt_boxes)} dets={len(dets)} '
              f'tp={tp} fp={fp} ap50={per_frame[-1]["ap50"]} maxiou={iou_max:.3f} '
              f'{infer_ms:.0f}ms', flush=True)

        # visualization
        vis = img.copy()
        for g in gt_boxes:
            cv2.rectangle(vis, (int(g[0]), int(g[1])), (int(g[2]), int(g[3])), (0, 200, 0), 1)
        for d in dets:
            b = d['xyxy']
            cv2.rectangle(vis, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), (0, 0, 255), 1)
            cv2.putText(vis, f'{d["conf"]:.2f}', (int(b[0]), int(b[1]) - 2),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.3, (0, 0, 255), 1)
        Image.fromarray(vis).save(viz_dir / f'kf{kf:06d}_yolo.png')

    p = pooled['tp'] / (pooled['tp'] + pooled['fp']) if (pooled['tp'] + pooled['fp']) else 0.0
    r = pooled['tp'] / pooled['gt'] if pooled['gt'] else 0.0
    dyn = [f for f in per_frame if f['semantics'] == 'dynamic']
    sta = [f for f in per_frame if f['semantics'] == 'static']
    dyn_tp = sum(f['tp'] for f in dyn); dyn_fp = sum(f['fp'] for f in dyn)
    dyn_gt = sum(f['gt_boxes'] for f in dyn)
    static_fp = sum(f['fp'] for f in sta)
    static_huma = [f for f in dyn if f['static_human_present']]

    metrics = {
        'script': 'ra1_pilot_yolo', 'date': time.strftime('%Y-%m-%d'),
        'model': {'weights': args.weights, 'sha256_prefix': sha[:16], 'size_bytes': wsize,
                  'ultralytics': __import__('ultralytics').__version__,
                  'conf': CONF, 'imgsz': IMGSZ, 'names': model.names},
        'pooled': {'tp': pooled['tp'], 'fp': pooled['fp'], 'gt': pooled['gt'],
                   'precision': round(p, 4), 'recall': round(r, 4)},
        'pooled_dynamic_only': {'tp': dyn_tp, 'fp': dyn_fp, 'gt': dyn_gt,
                                'precision': round(dyn_tp / (dyn_tp + dyn_fp), 4) if (dyn_tp + dyn_fp) else 0.0,
                                'recall': round(dyn_tp / dyn_gt, 4) if dyn_gt else 0.0},
        'static_frames': len(sta),
        'static_frame_fp': static_fp,
        'dynamic_frames_with_static_human': len(static_huma),
        'unmatched_dets_on_static_human_frames': sum(f['fp'] for f in static_huma),
        'ap50_dynamic_mean': round(float(np.mean([f['ap50'] for f in dyn if f['ap50'] is not None])), 4)
        if any(f['ap50'] is not None for f in dyn) else None,
        'gate_verdict': 'pass' if (p >= 0.7 and r >= 0.5)
        else ('intermediate' if p >= 0.7 else 'fail (P<0.7 per plan §9.15)'),
        'per_frame': per_frame,
    }
    dets_payload = {f'kf{f["kf"]:06d}': {
        'semantics': f['semantics'], 'static_human_present': f['static_human_present'],
        'dets': f['det_boxes']} for f in per_frame}
    (OUT_DIR / 'yolo_detections.json').write_text(json.dumps(dets_payload, indent=2))
    (OUT_DIR / 'yolo_metrics.json').write_text(json.dumps(metrics, indent=2))
    (OUT_DIR / 'ra1_pilot_run_summary.json').write_text(json.dumps(
        {'verdict_if_frozen': metrics['gate_verdict'],
         'pooled_p': round(p, 4), 'pooled_r': round(r, 4)}, indent=2))
    print(f'\n[R-A1] pooled: P={p:.4f} R={r:.4f} (tp={pooled["tp"]} fp={pooled["fp"]} gt={pooled["gt"]})')
    print(f'[R-A1] dynamic-only: P={metrics["pooled_dynamic_only"]["precision"]:.4f} '
          f'R={metrics["pooled_dynamic_only"]["recall"]:.4f}')
    print(f'[R-A1] static-frame fp={static_fp} (6 frames); static-human-frame dets: '
          f'{len(static_huma)} frames, unmatched={metrics["unmatched_dets_on_static_human_frames"]}')
    print(f'[R-A1] AP50 mean (dyn): {metrics["ap50_dynamic_mean"]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
