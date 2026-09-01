"""T3-2 (plan.md §9.5): evaluate dynamic-mask ablations against user reference.

CPU-only (numpy + PIL, no torch CUDA).  Given:
  - a labelme JSON reference mask per frame (rectangles/polygons labelled
    `dynamic_human`), and
  - predicted dynamic masks saved by train_slam as grayscale PNG
    (`--dynamic_mask_dir`), optionally with a CSV reporting per-frame which
    pixel count was predicted,
computes per-frame and pooled precision / recall / F1.

Semantics (plan.md §9.7 / user-confirmed 2026-09-01):
  - reference = union of `dynamic_human` polygons in the labelme file; frames
    without a labelme file have an all-false reference mask (no dynamic object).
  - predicted = thresholded PNG (pixel > 0.5).
  - true positive = predicted & reference; false positive = predicted & ~ref;
    false negative = ~predicted & ref.
  - Static-only frames with a spurious predicted mask raise precision but must
    be reported separately so a "empty-reference" frame is not silently merged.

Usage:
  python scripts/t3_eval_mask.py --pred_dir output/S3_1_residual/masks \
      --labels output/stage3_annotation/frames --out output/stage3_eval/s3_1.json

Exit 0 on success (metrics may still be below pass threshold; that is a
Planner verdict, not a script failure).
"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent


def rasterize_labelme(json_path, width, height):
    """Rasterize all `dynamic_human` shapes in a labelme file to a bool mask.

    Supports shape_type rectangle (two corner points) and polygon (N points),
    using integer bbox fill / point-in-polygon rasterisation.  Other labels are
    ignored (the reference set is only the persistent moving object).
    """
    import json as _json

    mask = np.zeros((height, width), dtype=bool)
    if not os.path.exists(json_path):
        return mask
    data = _json.load(open(json_path))
    for shape in data.get('shapes', []):
        if shape.get('label') not in ('dynamic_human', 'dynamic'):
            continue
        pts = np.asarray(shape['points'], dtype=np.float32)
        if len(pts) < 2:
            continue
        if shape.get('shape_type') == 'rectangle' or len(pts) == 2:
            x0, y0 = int(np.floor(min(pts[:, 0]))), int(np.floor(min(pts[:, 1])))
            x1, y1 = int(np.ceil(max(pts[:, 0]))), int(np.ceil(max(pts[:, 1])))
            x0 = max(0, min(width - 1, x0)); y0 = max(0, min(height - 1, y0))
            x1 = max(0, min(width, x1)); y1 = max(0, min(height, y1))
            mask[y0:y1, x0:x1] = True
        else:
            # polygon: scanline rasterisation
            ys = np.linspace(0, height - 1, height)
            xmin = np.full(height, width, dtype=np.float32)
            xmax = np.full(height, -1, dtype=np.float32)
            n = len(pts)
            for i in range(n):
                xa, ya = pts[i]
                xb, yb = pts[(i + 1) % n]
                if ya == yb:
                    continue
                ylo, yhi = min(ya, yb), max(ya, yb)
                sel = (ys >= ylo) & (ys <= yhi)
                xs = xa + (ys - ya) * (xb - xa) / (yb - ya)
                xmin[sel] = np.minimum(xmin[sel], xs)
                xmax[sel] = np.maximum(xmax[sel], xs)
            for y in range(height):
                x0 = max(0, int(np.ceil(xmin[y])))
                x1 = min(width - 1, int(np.floor(xmax[y])))
                if x1 >= x0:
                    mask[y, x0:x1 + 1] = True
    return mask


def load_pred_mask(png_path):
    im = Image.open(png_path).convert('L')
    arr = np.asarray(im, dtype=np.float32)
    if arr.max() <= 1.0:
        return arr > 0.5
    return arr > 127.5


def metrics(tp, fp, fn):
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0
    return {'tp': int(tp), 'fp': int(fp), 'fn': int(fn),
            'precision': round(float(prec), 4), 'recall': round(float(rec), 4),
            'f1': round(float(f1), 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pred_dir', required=True, help='directory of predicted mask PNGs')
    ap.add_argument('--labels', required=True,
                    help='directory of labelme JSON + template CSV (stage3_annotation/frames)')
    ap.add_argument('--out', required=True, help='output JSON path')
    ap.add_argument('--fuse', choices=('and', 'or'), default=None,
                    help='when two masks per frame exist, fuse residual+depth this way')
    args = ap.parse_args()

    pred_dir = Path(args.pred_dir)
    labels_dir = Path(args.labels)

    # which frames are in scope: use the template CSV (dynamic/static semantics)
    scope = {}
    csv_path = labels_dir / 'stage3_annotation_template.csv'
    with open(csv_path, newline='') as f:
        for r in csv.DictReader(f):
            scope[int(r['kf'])] = r

    frames = sorted(scope)
    per_frame = []
    pooled = {'tp': 0, 'fp': 0, 'fn': 0}
    empty_ref_results = []
    pred_files = {p.stem for p in pred_dir.glob('*.png')}

    for kf in frames:
        sem = scope[kf]['dynamic_semantics']
        json_path = labels_dir / f'kf{kf:06d}_rgb.json'
        ref = rasterize_labelme(json_path, 320, 240)
        ref_n = int(ref.sum())

        # find predicted masks for this frame (name variants)
        pred = np.zeros_like(ref)
        names = [f'kf{kf:06d}', f'kf{kf}', f'frame_{kf:06d}', str(kf)]
        found = []
        for n in names:
            p = pred_dir / f'{n}.png'
            if p.exists():
                found.append(p)
        if not found:
            for p in pred_dir.glob('*.png'):
                if p.stem.split('_')[0].lstrip('kf').strip() == str(kf) or p.stem == f'{kf:06d}':
                    found.append(p)
        if not found:
            print(f'  kf{kf}: no predicted mask found (pred_dir has {sorted(pred_files)[:5]}...)')
            continue

        masks = [load_pred_mask(p) for p in found]
        if args.fuse and len(masks) > 1:
            # interpret multi-file as residual & depth masks
            if args.fuse == 'and':
                pred = np.logical_and(*masks)
            else:
                pred = np.logical_or(*masks)
        else:
            pred = masks[0]
        pred_n = int(pred.sum())
        tp = int((pred & ref).sum())
        fp = int((pred & ~ref).sum())
        fn = int((ref & ~pred).sum())

        m = metrics(tp, fp, fn)
        m.update({'kf': kf, 'semantics': sem, 'ref_pixels': ref_n,
                  'pred_pixels': pred_n, 'files': [str(p) for p in found]})
        per_frame.append(m)
        pooled['tp'] += tp; pooled['fp'] += fp; pooled['fn'] += fn
        if ref_n == 0:
            empty_ref_results.append(m)

    p = metrics(pooled['tp'], pooled['fp'], pooled['fn'])

    # static-only frames: predicted positives there are pure false positives that
    # still lower precision; report them explicitly for attribution.
    static_fp = sum(m['fp'] for m in per_frame if m['semantics'] == 'static')
    dynamic_frames = [m for m in per_frame if m['semantics'] == 'dynamic']

    out = {
        'script': 't3_eval_mask',
        'pred_dir': str(pred_dir),
        'labels_dir': str(labels_dir),
        'fuse': args.fuse,
        'n_frames': len(per_frame),
        'n_dynamic_frames': len(dynamic_frames),
        'n_static_frames': sum(1 for m in per_frame if m['semantics'] == 'static'),
        'pooled': p,
        'pooled_dynamic_only': metrics(
            sum(m['tp'] for m in dynamic_frames),
            sum(m['fp'] for m in dynamic_frames),
            sum(m['fn'] for m in dynamic_frames)) if dynamic_frames else None,
        'static_frame_fp_pixels': static_fp,
        'per_frame': per_frame,
        'frames_with_no_ref': empty_ref_results,
        'depth_valid_ratio': None,  # filled by s3 runner when depth maps provided
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, default=str))
    print(f'[t3-2] wrote {out_path}')
    print(f'[t3-2] pooled (all {len(per_frame)} frames): P={p["precision"]:.3f} '
          f'R={p["recall"]:.3f} F1={p["f1"]:.3f} (tp={p["tp"]} fp={p["fp"]} fn={p["fn"]})')
    if dynamic_frames:
        d = out['pooled_dynamic_only']
        print(f'[t3-2] pooled dynamic-only ({len(dynamic_frames)} frames): '
              f'P={d["precision"]:.3f} R={d["recall"]:.3f} F1={d["f1"]:.3f}')
    print(f'[t3-2] static-frame false positives: {static_fp} px')
    return 0


if __name__ == '__main__':
    sys.exit(main())
