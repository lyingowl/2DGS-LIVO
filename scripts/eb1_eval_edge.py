"""Edge-ring precision/recall evaluation，R1（C-B1-3-R1）口径（plan §9.4 / §9.15 E-A1 复用）。

仅在动态物体 EDGE RING 及其扩展域（dil = ref ∪ ring）内计分（与 plan §9.13 裁决 1 一致）：
  ring = cv2.dilate(reference_mask, 5x5) - reference_mask   （5px 外环）
  tp = pred & ring（环内预测 = 正确边缘检测）
  fp = pred & ref （参考内部覆盖 = 边缘向内推；R1 语义）
  fn = ring & ~pred
评估限定于 ref ∪ ring 区域（环外溢出不计入分母，另在 per_frame 中报告）。

本文件为 C-B1-3-R1 修订版（原 E-B1 脚本在 2026-09-04 代码回退中被删除，按 review.md §AI
与 plan §9.10 裁决恢复；语义与 `output/eb1/C-B1-3-R1_edge_metrics.json` 一致）。

CPU-only。用法：
  python scripts/eb1_eval_edge.py --pred_dir <combined masks dir> \
      --labels output/stage3_annotation/frames --out <out.json> [--overlay_dir ...]
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from t3_eval_mask import rasterize_labelme, load_pred_mask, metrics  # noqa: E402

WIDTH, HEIGHT = 320, 240
RING = 5          # dilate kernel width (px) -> 5px outer ring


def edge_ring(ref):
    import cv2
    k = np.ones((RING, RING), dtype=np.uint8)
    dil = cv2.dilate(ref.astype(np.uint8), k, iterations=1).astype(bool)
    return dil & ~ref, dil


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pred_dir', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--overlay_dir', default='')
    args = ap.parse_args()

    pred_dir = Path(args.pred_dir)
    labels_dir = Path(args.labels)
    overlay_dir = Path(args.overlay_dir) if args.overlay_dir else None

    scope = {}
    csv_path = labels_dir / 'stage3_annotation_template.csv'
    with open(csv_path, newline='') as f:
        for r in csv.DictReader(f):
            scope[int(r['kf'])] = r

    per_frame = []
    pooled = {'tp': 0, 'fp': 0, 'fn': 0}
    for kf in sorted(scope):
        sem = scope[kf]['dynamic_semantics']
        ref = rasterize_labelme(labels_dir / f'kf{kf:06d}_rgb.json', WIDTH, HEIGHT)
        ring, dil = edge_ring(ref)
        if ring.sum() == 0:
            print(f'  kf{kf}: empty edge ring, skipped')
            continue

        names = [f'kf{kf:06d}', f'kf{kf}', f'frame_{kf:06d}', str(kf)]
        found = [p for n in names if (p := pred_dir / f'{n}.png').exists()]
        if not found:
            print(f'  kf{kf}: no predicted mask found in {pred_dir}')
            continue
        pred = load_pred_mask(found[0])

        # R1 语义：评估域 = dil（ref ∪ ring）
        tp = int((pred & ring).sum())
        fp = int((pred & ref).sum())
        fn = int((ring & ~pred).sum())
        m = metrics(tp, fp, fn)
        m.update({'kf': kf, 'semantics': sem, 'edge_pixels': int(ring.sum()),
                  'ref_pixels': int(ref.sum()),
                  'pred_pixels_in_edge': int((pred & ring).sum()),
                  'pred_pixels_total': int(pred.sum()),
                  'pred_pixels_beyond_dil': int((pred & ~dil).sum())})
        per_frame.append(m)
        pooled['tp'] += tp; pooled['fp'] += fp; pooled['fn'] += fn

        if overlay_dir is not None:
            overlay_dir.mkdir(parents=True, exist_ok=True)
            rgb = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
            rgb[ref] = (64, 64, 64)              # dark gray = ref interior
            rgb[ring] = (0, 255, 255)            # cyan = edge ring (reference ring)
            rgb[pred & ring] = (255, 0, 255)     # magenta = TP (pred in ring)
            rgb[pred & ref] = (255, 0, 0)        # red = FP (pred inside object)
            Image.fromarray(rgb).save(overlay_dir / f'kf{kf:06d}_edge_overlay.png')

    p = metrics(pooled['tp'], pooled['fp'], pooled['fn'])
    dyn = [m for m in per_frame if m['semantics'] == 'dynamic']
    out = {
        'script': 'eb1_eval_edge',
        'pred_dir': str(pred_dir),
        'edge_definition': 'R1: tp=pred&ring(5px外环), fp=pred&ref(内部覆盖), fn=ring&~pred; 评估域=ref∪ring',
        'pooled_all_frames': p,
        'pooled_dynamic_only': metrics(
            sum(m['tp'] for m in dyn), sum(m['fp'] for m in dyn),
            sum(m['fn'] for m in dyn)) if dyn else None,
        'n_dynamic_frames': len(dyn),
        'per_frame': per_frame,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, default=str))
    print(f'[C-B1-3] wrote {args.out}')
    print(f'[C-B1-3] pooled edge (all frames): P={p["precision"]:.3f} R={p["recall"]:.3f} '
          f'F1={p["f1"]:.3f} (tp={p["tp"]} fp={p["fp"]} fn={p["fn"]})')
    if dyn:
        d = out['pooled_dynamic_only']
        print(f'[C-B1-3] pooled edge dynamic-only ({len(dyn)} frames): '
              f'P={d["precision"]:.3f} R={d["recall"]:.3f} F1={d["f1"]:.3f}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
