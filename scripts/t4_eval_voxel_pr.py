"""C-T4-3 (plan.md §10.5): project confirmed high-hit voxels back to each
annotated frame's 2D pixel space, compute pooled precision/recall against the
labelme reference, in the same protocol/eval semantics as scripts/t3_eval_mask.py.

Each confirmed voxel is splatted as a square footprint whose pixel radius is
its physical world size (voxel_size) projected through that frame's pinhole
model at that voxel's depth -- a single-pixel point would systematically
under-count overlap with the (much larger) bounding-box reference and make
precision/recall incomparable to the 2D mask baselines.

Usage:
  python scripts/t4_eval_voxel_pr.py \
      --voxel_map output/stage4_voxel/voxel_map.pkl \
      --out output/stage4_voxel/t4_voxel_pr.json
"""
import argparse
import csv
import json
import pickle
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np

import train_slam as ts
from replay_bridge import _keyframe_to_camera
from t3_eval_mask import rasterize_labelme, metrics


def load_keyframe_record(kf_dir, kf):
    d = np.load(str(Path(kf_dir) / f'{kf:06d}.npz'), allow_pickle=True)
    return {k: d[k] for k in d.files}


def project_voxels_to_frame(centres, kf_dir, kf, height, width, voxel_size,
                            near_clip_m=0.3, max_radius_px=20.0):
    """Splat each confirmed voxel as a square of its physical footprint.

    A fixed-size voxel subtends more pixels as it gets closer to the camera
    (radius ~ 1/z), which blows up without bound as z -> 0. Real scene depth
    here never goes below ~1.2m (this rig's LiDAR near range), so points that
    reproject with z < near_clip_m are near-camera back-projection artifacts
    (e.g. from noisy surf_depth at a residual-flagged pixel in their source
    frame), not real nearby geometry. Dropping them, plus capping the radius,
    keeps one degenerate voxel from painting most of the image.
    """
    rec = load_keyframe_record(kf_dir, kf)
    cam = _keyframe_to_camera(rec, cam_id=0, replay_index=kf)
    w2c = ts._camera_w2c(cam)
    R_w2c, t = w2c[:3, :3], w2c[:3, 3]
    points_cam = centres @ R_w2c.T + t
    z = points_cam[:, 2]
    valid_z = z > near_clip_m
    fx, fy, cx, cy = ts._camera_intrinsics(cam, height, width)
    safe_z = np.where(valid_z, z, 1.0)
    u = fx * points_cam[:, 0] / safe_z + cx
    v = fy * points_cam[:, 1] / safe_z + cy
    radius_px = np.clip(0.5 * voxel_size * ((fx + fy) / 2.0) / safe_z, 1.0, max_radius_px)

    mask = np.zeros((height, width), dtype=bool)
    for i in range(len(centres)):
        if not valid_z[i]:
            continue
        r = radius_px[i]
        x0 = max(0, int(np.floor(u[i] - r))); x1 = min(width, int(np.ceil(u[i] + r)) + 1)
        y0 = max(0, int(np.floor(v[i] - r))); y1 = min(height, int(np.ceil(v[i] + r)) + 1)
        if x1 > x0 and y1 > y0:
            mask[y0:y1, x0:x1] = True
    return mask


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--voxel_map', default=str(REPO / 'output/stage4_voxel/voxel_map.pkl'))
    ap.add_argument('--kf_dir',
                    default=str(REPO / 'output/record_run_v3/recordings/run_003/keyframes'))
    ap.add_argument('--labels', default=str(REPO / 'output/stage3_annotation/frames'))
    ap.add_argument('--out', default=str(REPO / 'output/stage4_voxel/t4_voxel_pr.json'))
    ap.add_argument('--height', type=int, default=240)
    ap.add_argument('--width', type=int, default=320)
    args = ap.parse_args()

    with open(args.voxel_map, 'rb') as f:
        vm = pickle.load(f)
    centres = np.asarray(vm['centres'], dtype=np.float32)
    voxel_size = float(vm['voxel_size'])
    print(f'[t4-eval] loaded {len(centres)} high-hit voxel centres (voxel_size={voxel_size})',
          flush=True)

    csv_path = Path(args.labels) / 'stage3_annotation_template.csv'
    scope = {}
    with open(csv_path, newline='') as f:
        for r in csv.DictReader(f):
            scope[int(r['kf'])] = r['dynamic_semantics']

    per_frame = []
    pooled = {'tp': 0, 'fp': 0, 'fn': 0}
    for kf, sem in sorted(scope.items()):
        ref = rasterize_labelme(Path(args.labels) / f'kf{kf:06d}_rgb.json', args.width, args.height)
        pred = (project_voxels_to_frame(centres, args.kf_dir, kf, args.height, args.width, voxel_size)
                if len(centres) else np.zeros((args.height, args.width), dtype=bool))
        tp = int((pred & ref).sum()); fp = int((pred & ~ref).sum()); fn = int((ref & ~pred).sum())
        m = metrics(tp, fp, fn)
        m.update({'kf': kf, 'semantics': sem, 'ref_pixels': int(ref.sum()), 'pred_pixels': int(pred.sum())})
        per_frame.append(m)
        pooled['tp'] += tp; pooled['fp'] += fp; pooled['fn'] += fn

    p = metrics(pooled['tp'], pooled['fp'], pooled['fn'])
    dynamic_frames = [m for m in per_frame if m['semantics'] == 'dynamic']
    static_fp = sum(m['fp'] for m in per_frame if m['semantics'] == 'static')

    out = {
        'script': 't4_eval_voxel_pr',
        'voxel_map': args.voxel_map,
        'voxel_size': voxel_size,
        'n_high_hit_voxels': int(len(centres)),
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
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, default=str))
    print(f'[t4-eval] wrote {out_path}', flush=True)
    print(f'[t4-eval] pooled (all {len(per_frame)} frames): P={p["precision"]:.3f} '
          f'R={p["recall"]:.3f} F1={p["f1"]:.3f} (tp={p["tp"]} fp={p["fp"]} fn={p["fn"]})',
          flush=True)
    if dynamic_frames:
        d = out['pooled_dynamic_only']
        print(f'[t4-eval] pooled dynamic-only ({len(dynamic_frames)} frames): '
              f'P={d["precision"]:.3f} R={d["recall"]:.3f} F1={d["f1"]:.3f}', flush=True)
    print(f'[t4-eval] static-frame false positives: {static_fp} px', flush=True)


if __name__ == '__main__':
    main()
