"""E-B1 C-B1-3 (plan.md §9.4): edge-ring precision/recall evaluation.

Only the dynamic-object EDGE RING is scored:
  edge = cv2.dilate(reference_mask, 5x5) - reference_mask   (5 px outer ring)

Metrics are computed inside that ring only (tp/fp/fn restricted to the ring),
pooled across the 9 dynamic frames, mirroring t3_eval_mask.py semantics.

CPU-only (numpy + PIL + cv2).  Usage:
  python scripts/eb1_eval_edge.py \
      --pred_dir output/eb1/masks/combined \
      --labels output/stage3_annotation/frames \
      --out output/eb1/C-B1-3_edge_metrics.json \
      --overlay_dir output/eb1/visualizations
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
    return dil & ~ref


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
        ring = edge_ring(ref)
        if ring.sum() == 0:
            print(f'  kf{kf}: empty edge ring, skipped')
            continue

        pred = np.zeros_like(ref)
        names = [f'kf{kf:06d}', f'kf{kf}', f'frame_{kf:06d}', str(kf)]
        found = [p for n in names if (p := pred_dir / f'{n}.png').exists()]
        if not found:
            print(f'  kf{kf}: no predicted mask found in {pred_dir}')
            continue
        pred = load_pred_mask(found[0])

        tp = int((pred & ring).sum())
        fp = int((pred & ~ring).sum())
        fn = int((ring & ~pred).sum())
        m = metrics(tp, fp, fn)
        m.update({'kf': kf, 'semantics': sem, 'edge_pixels': int(ring.sum()),
                  'ref_pixels': int(ref.sum()),
                  'pred_pixels_in_edge': int((pred & ring).sum()),
                  'pred_pixels_total': int(pred.sum())})
        per_frame.append(m)
        pooled['tp'] += tp; pooled['fp'] += fp; pooled['fn'] += fn

        if overlay_dir is not None:
            overlay_dir.mkdir(parents=True, exist_ok=True)
            rgb = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
            rgb[ring] = (0, 255, 255)            # cyan = edge ring (reference ring)
            rgb[pred & ring] = (255, 0, 255)     # magenta = TP edge
            rgb[pred & ~ring] = (255, 0, 0)      # red = FP edge
            Image.fromarray(rgb).save(overlay_dir / f'kf{kf:06d}_edge_overlay.png')

    p = metrics(pooled['tp'], pooled['fp'], pooled['fn'])
    dyn = [m for m in per_frame if m['semantics'] == 'dynamic']
    out = {
        'script': 'eb1_eval_edge',
        'pred_dir': str(pred_dir),
        'edge_definition': f'dilate{5}x{RING}-ref outer ring ({RING}px)',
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
