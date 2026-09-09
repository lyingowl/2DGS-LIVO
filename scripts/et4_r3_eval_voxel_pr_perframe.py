"""E-T4-R3 臂 B 逐帧快照评估（docs/stage4/et4_r3_protocol.md §2.1，冻结）。

对每个评估帧 kf（150..290 步长 10），加载该帧时间点的 confirmed 快照
（B_ordered/snapshots/voxel_map_kf{kf}.pkl），用 t4_eval_voxel_pr 的同一
project_voxels_to_frame / rasterize_labelme / metrics 计算该帧 voxel mask 的
P/R，然后 pooled。仅改变"快照加载"逻辑，投影/匹配函数原样复用。

运行：
  conda run -n gs_env python -B scripts/et4_r3_eval_voxel_pr_perframe.py \
      --snapshots output/et4_r3/B_ordered/snapshots --out output/et4_r3/B_ordered/voxel_pr_perframe.json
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

from t3_eval_mask import rasterize_labelme, metrics  # noqa: E402
from t4_eval_voxel_pr import project_voxels_to_frame  # noqa: E402

LABELS = REPO / 'output/stage3_annotation/frames'
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--snapshots', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--kf_dir', default=str(KF_DIR))
    ap.add_argument('--labels', default=str(LABELS))
    ap.add_argument('--height', type=int, default=240)
    ap.add_argument('--width', type=int, default=320)
    args = ap.parse_args()

    snap_dir = Path(args.snapshots)
    csv_path = Path(args.labels) / 'stage3_annotation_template.csv'
    scope = {}
    with open(csv_path, newline='') as f:
        for r in csv.DictReader(f):
            scope[int(r['kf'])] = r['dynamic_semantics']

    per_frame = []
    pooled = {'tp': 0, 'fp': 0, 'fn': 0}
    for kf, sem in sorted(scope.items()):
        snap = snap_dir / f'voxel_map_kf{kf}.pkl'
        if not snap.exists():
            print(f'kf{kf}: snapshot missing', flush=True)
            continue
        with open(snap, 'rb') as f:
            vm = pickle.load(f)
        centres = np.asarray(vm['centres'], dtype=np.float32)
        ref = rasterize_labelme(Path(args.labels) / f'kf{kf:06d}_rgb.json',
                                args.width, args.height)
        pred = (project_voxels_to_frame(centres, args.kf_dir, kf, args.height,
                                        args.width, float(vm['voxel_size']))
                if len(centres) else np.zeros((args.height, args.width), dtype=bool))
        tp = int((pred & ref).sum()); fp = int((pred & ~ref).sum())
        fn = int((ref & ~pred).sum())
        m = metrics(tp, fp, fn)
        m.update({'kf': kf, 'semantics': sem, 'ref_pixels': int(ref.sum()),
                  'pred_pixels': int(pred.sum()),
                  'n_confirmed_voxels': int(len(centres))})
        per_frame.append(m)
        pooled['tp'] += tp; pooled['fp'] += fp; pooled['fn'] += fn

    p = metrics(pooled['tp'], pooled['fp'], pooled['fn'])
    dynamic_frames = [m for m in per_frame if m['semantics'] == 'dynamic']
    static_fp = sum(m['fp'] for m in per_frame if m['semantics'] == 'static')
    out = {
        'script': 'et4_r3_eval_voxel_pr_perframe',
        'snapshots_dir': str(snap_dir),
        'mode': 'per-eval-frame snapshot (same-time confirmed voxels projected to that frame)',
        'pooled': p,
        'pooled_dynamic_only': metrics(
            sum(m['tp'] for m in dynamic_frames),
            sum(m['fp'] for m in dynamic_frames),
            sum(m['fn'] for m in dynamic_frames)) if dynamic_frames else None,
        'n_frames': len(per_frame), 'n_dynamic_frames': len(dynamic_frames),
        'n_static_frames': sum(1 for m in per_frame if m['semantics'] == 'static'),
        'static_frame_fp_pixels': static_fp,
        'per_frame': per_frame,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, default=str))
    print(f'[et4-r3-perframe] wrote {args.out}')
    print(f'[et4-r3-perframe] pooled: P={p["precision"]:.4f} R={p["recall"]:.4f} '
          f'F1={p["f1"]:.4f} (tp={p["tp"]} fp={p["fp"]} fn={p["fn"]})', flush=True)
    if dynamic_frames:
        d = out['pooled_dynamic_only']
        print(f'[et4-r3-perframe] dyn-only: P={d["precision"]:.4f} R={d["recall"]:.4f}')
    print(f'[et4-r3-perframe] static-frame FP: {static_fp} px', flush=True)


if __name__ == '__main__':
    main()
