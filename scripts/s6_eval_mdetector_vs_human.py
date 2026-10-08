#!/usr/bin/env python3
"""T-S6-R3-Q1: M-detector vs human calibration mask consistency.

Two metric sets are reported separately (never averaged): the human labelme
masks and the M-detector masks.  For the 21 calibration frames:

  * pixel-level positive=dynamic confusion matrix over the COMMON VALID DOMAIN
    (pixels where neither mask is unknown), plus the full-frame variant with
    detector-unknown treated as not-covered (FN by construction);
  * per-frame precision / recall / IoU and pooled values;
  * dynamic/unknown/static pixel ratios for both sources;
  * a dilation sweep for the detector dynamic class (radius in pixels) to
    calibrate a frozen densification radius on the calibration subset only.

Usage:
  python3 scripts/s6_eval_mdetector_vs_human.py \
      --mdetector-masks output/s6/r3q1_maskpack_dense/masks \
      --human-masks docs/stage6/s6_r3q1_calibration_pack/masks \
      --human-records docs/stage6/s6_r3q1_calibration_pack/converted_records.csv \
      --out docs/stage6/s6_r3q1_mdetector_vs_human.json
"""

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

STATIC, DYNAMIC, UNKNOWN = 0, 1, 2


def load_mask(path):
    with Image.open(path) as im:
        return np.asarray(im.convert('L'), dtype=np.uint8)


def dilate(mask, radius):
    if radius <= 0:
        return mask
    try:
        from scipy import ndimage
        struct = np.ones((2 * radius + 1, 2 * radius + 1), dtype=bool)
        dyn = ndimage.binary_dilation(mask == DYNAMIC, structure=struct)
    except Exception:
        # PIL MaxFilter fallback (square structuring element)
        im = Image.fromarray(((mask == DYNAMIC).astype(np.uint8)) * 255)
        im = im.filter(ImageFilter_MaxFilter(2 * radius + 1))
        dyn = np.asarray(im) > 127
    out = mask.copy()
    out[dyn] = DYNAMIC
    return out


def ImageFilter_MaxFilter(size):
    from PIL import ImageFilter
    return ImageFilter.MaxFilter(size)


def confusion(det, hum, treat_unknown_as_static=False):
    if treat_unknown_as_static:
        d = np.where(det == UNKNOWN, STATIC, det)
    else:
        common = (det != UNKNOWN) & (hum != UNKNOWN)
        d = det[common]
        h = hum[common]
        tp = int(((d == DYNAMIC) & (h == DYNAMIC)).sum())
        fp = int(((d == DYNAMIC) & (h != DYNAMIC)).sum())
        fn = int(((d != DYNAMIC) & (h == DYNAMIC)).sum())
        return tp, fp, fn, int(common.sum())
    h = hum
    tp = int(((d == DYNAMIC) & (h == DYNAMIC)).sum())
    fp = int(((d == DYNAMIC) & (h != DYNAMIC)).sum())
    fn = int(((d != DYNAMIC) & (h == DYNAMIC)).sum())
    return tp, fp, fn, int(d.size)


def pr_iou(tp, fp, fn):
    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    iou = tp / (tp + fp + fn) if (tp + fp + fn) else None
    return prec, rec, iou


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mdetector-masks', required=True)
    ap.add_argument('--human-masks', required=True)
    ap.add_argument('--human-records', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--dilation-sweep', nargs='*', type=int,
                    default=[0, 1, 2, 3, 5, 7, 10, 15])
    args = ap.parse_args()

    records = list(csv.DictReader(open(args.human_records)))
    uids = [int(r['uid']) for r in records]
    per_frame = []

    # T-Q1R-3: dilation sweep uses FIXED denominator (human known domain)
    # We compute the fixed denominator once (common valid domain at r=0)
    # and dilate ONLY the detector prediction, keeping the reference fixed.
    sweep = {r: {"tp": 0, "fp": 0, "fn": 0, "n_fixed_domain": 0} for r in args.dilation_sweep}
    pooled = {'tp': 0, 'fp': 0, 'fn': 0}
    pooled_full = {'tp': 0, 'fp': 0, 'fn': 0}
    ratios = {'human_dynamic': 0, 'mdet_dynamic': 0, 'mdet_unknown': 0,
              'mdet_static': 0, 'total': 0}

    for uid in uids:
        h = load_mask(Path(args.human_masks) / f'kf{uid:06d}.png')
        d_orig = load_mask(Path(args.mdetector_masks) / f'kf{uid:06d}.png')

        # r=0 common domain confusion (unchanged)
        tp, fp, fn, n_common = confusion(d_orig, h, treat_unknown_as_static=False)
        tp_f, fp_f, fn_f, n_all = confusion(d_orig, h, treat_unknown_as_static=True)
        pooled['tp'] += tp
        pooled['fp'] += fp
        pooled['fn'] += fn
        pooled_full['tp'] += tp_f
        pooled_full['fp'] += fp_f
        pooled_full['fn'] += fn_f
        ratios['human_dynamic'] += int((h == DYNAMIC).sum())
        ratios['mdet_dynamic'] += int((d_orig == DYNAMIC).sum())
        ratios['mdet_unknown'] += int((d_orig == UNKNOWN).sum())
        ratios['mdet_static'] += int((d_orig == STATIC).sum())
        ratios['total'] += int(h.size)
        prec, rec, iou = pr_iou(tp, fp, fn)
        per_frame.append({'uid': uid, 'tp_common': tp, 'fp_common': fp,
                          'fn_common': fn, 'n_common': n_common,
                          'precision_common': prec, 'recall_common': rec,
                          'iou_common': iou,
                          'tp_full': tp_f, 'fp_full': fp_f, 'fn_full': fn_f,
                          'human_dynamic_pixels': int((h == DYNAMIC).sum()),
                          'mdet_dynamic_pixels': int((d_orig == DYNAMIC).sum()),
                          'mdet_unknown_ratio': float((d_orig == UNKNOWN).mean())})

        # T-Q1R-3: Dilation sweep on a FIXED denominator.
        #
        # The domain must be fixed BEFORE dilation, otherwise the denominator
        # expands with the radius: dilating the detector turns unknown pixels
        # into dynamic, which adds them to the "common" set and inflates both
        # tp and the denominator (the defect the reviewer flagged: r=15 recall
        # 71.46% was measured on a prediction-dependent domain).
        #
        # Fix: compute the common domain ONCE from the ORIGINAL masks, then
        # evaluate every dilated prediction restricted to that fixed pixel set.
        # The denominator (tp+fp+fn) is then identical for all radii.
        fixed_domain = (d_orig != UNKNOWN) & (h != UNKNOWN)
        n_fixed = int(fixed_domain.sum())
        for r in args.dilation_sweep:
            d_dilated = dilate(d_orig, r)
            tp2 = int(((d_dilated == DYNAMIC) & (h == DYNAMIC) & fixed_domain).sum())
            fp2 = int(((d_dilated == DYNAMIC) & (h != DYNAMIC) & fixed_domain).sum())
            fn2 = int(((d_dilated != DYNAMIC) & (h == DYNAMIC) & fixed_domain).sum())
            sweep[r]['tp'] += tp2
            sweep[r]['fp'] += fp2
            sweep[r]['fn'] += fn2
            sweep[r]['n_fixed_domain'] += n_fixed

    pooled_pr = pr_iou(pooled['tp'], pooled['fp'], pooled['fn'])
    pooled_full_pr = pr_iou(pooled_full['tp'], pooled_full['fp'], pooled_full['fn'])
    sweep_out = {}
    for r, s in sweep.items():
        pr = pr_iou(s['tp'], s['fp'], s['fn'])
        sweep_out[str(r)] = {
            'radius_px': r,
            'tp': s['tp'], 'fp': s['fp'], 'fn': s['fn'],
            'denominator': s['tp'] + s['fp'] + s['fn'],
            'n_fixed_domain_pixels': s.get('n_fixed_domain', 0),
            'precision_common': pr[0], 'recall_common': pr[1], 'iou_common': pr[2],
            'note': 'Fixed denominator = human known domain; dilation expands detector prediction only'}
    report = {
        'schema': 2,  # T-Q1R-3: bumped schema for fixed-denominator dilation
        'n_frames': len(uids),
        'uids': uids,
        'source_masks': {'human': args.human_masks,
                         'mdetector': args.mdetector_masks},
        'common_valid_domain': {
            'pooled': {'tp': pooled['tp'], 'fp': pooled['fp'],
                       'fn': pooled['fn'],
                       'precision': pooled_pr[0], 'recall': pooled_pr[1],
                       'iou': pooled_pr[2]},
            'note': 'positive=dynamic; pixels unknown in either source excluded',
        },
        'full_frame_detector_unknown_as_not_covered': {
            'pooled': {'tp': pooled_full['tp'], 'fp': pooled_full['fp'],
                       'fn': pooled_full['fn'],
                       'precision': pooled_full_pr[0],
                       'recall': pooled_full_pr[1],
                       'iou': pooled_full_pr[2]},
            'note': 'detector-unknown counted as not-dynamic (conservative FN)',
        },
        'pixel_ratios': {k: (v / ratios['total'] if k != 'total' else v)
                         for k, v in ratios.items()},
        'dilation_sweep_fixed_denominator': sweep_out,
        'per_frame': per_frame,
        'limitations': [
            'calibration frames only (W-4); not the acceptance subset',
            'human masks are rectangles (labelme rect); boundaries include '
            'background inside the rectangle',
            'M-detector mask projection is LiDAR-sparse; unknown is reported '
            'separately and never folded into static',
            'T-Q1R-3: dilation sweep uses fixed denominator (human known domain); '
            'expanding dilation radius does not change the denominator',
        ],
    }
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: report[k] for k in (
        'n_frames', 'common_valid_domain', 'full_frame_detector_unknown_as_not_covered',
        'pixel_ratios', 'dilation_sweep_fixed_denominator')}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
