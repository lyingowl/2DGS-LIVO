#!/usr/bin/env python3
"""CPU-only 360s full-window TLS & GT reference preparation for OXF-FULL-B1-R1.

Explicitly separated from the frozen 140s asset (`geometry/reference_trajectory_140s.npy`
and `geometry/tls_roi_voxel002.npy`), which are NEVER modified or mixed with the
360s full-window contract.

Pre-registered, prediction-independent window matching the frozen FIX replay
(`20261119T_oxf_ram_fix/replay`):
  * reference trajectory = official `gt-tum.txt` positions in
    `[BAG_START, FIX_SOURCE_LAST]` (`1710256665.0026193` .. `1710257026.4747427`)
  * common ROI = points within 25.0 m of the nearest reference position
  * voxel = 0.02 m on both TLS and reconstructed clouds
  * TLS = official `merged-cloud-1cm.pcd` streamed in 2M-point chunks
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
TLS = OX / 'assets' / 'downloads' / 'merged-cloud-1cm.pcd'
GT = OX / 'assets' / 'downloads' / 'gt-tum.txt'
FIX_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
DEFAULT_OUT = OX / 'geometry_b1_360s'

BAG_START = 1710256665.0026193
ROI_RADIUS_M = 25.0
VOXEL_M = 0.02

sys.path.insert(0, str(ROOT))
from cross_dataset.oxford_spires import geometry_eval  # noqa: E402


def _fix_source_last(replay_dir: Path) -> float:
    manifest = replay_dir / 'manifest.jsonl'
    if not manifest.is_file():
        raise SystemExit(f'missing FIX replay manifest: {manifest}')
    last_ts = None
    for line in manifest.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        uid = str(row.get('color_source_uid') or row.get('source_uid') or '')
        if uid.startswith('cam0:'):
            t = float(uid.split(':', 1)[1])
            if last_ts is None or t > last_ts:
                last_ts = t
    if last_ts is None:
        raise SystemExit(f'could not determine FIX source_last from {manifest}')
    return float(last_ts)


def prepare_360s_tls(
    out_dir: Path = DEFAULT_OUT,
    replay_dir: Path = FIX_REPLAY,
    tls_path: Path = TLS,
    gt_path: Path = GT,
    roi_radius_m: float = ROI_RADIUS_M,
    voxel_m: float = VOXEL_M,
):
    t0 = time.time()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    source_last = _fix_source_last(Path(replay_dir))
    gt = np.loadtxt(gt_path)
    m = (gt[:, 0] >= BAG_START) & (gt[:, 0] <= source_last)
    if int(m.sum()) < 100:
        raise SystemExit(f'unexpectedly few GT rows in FIX window: {int(m.sum())}')
    gt_win = gt[m]
    ref = gt_win[:, 1:4].astype(np.float64)

    hdr = geometry_eval.read_pcd_header(tls_path)
    lo = ref.min(0) - float(roi_radius_m)
    hi = ref.max(0) + float(roi_radius_m)

    payload = {
        'schema': 'oxf-b1-tls-prepare-360s-v1',
        'roi_kind': '360s_full_window',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'frozen': {
            'roi_radius_m': float(roi_radius_m),
            'voxel_m': float(voxel_m),
            'reference': 'official gt-tum positions in [bag_start, fix_source_last]',
            'bag_start_sec': BAG_START,
            'fix_source_last_sec': source_last,
            'gt_start_time': float(gt_win[0, 0]),
            'gt_end_time': float(gt_win[-1, 0]),
            'window_sec': float(gt_win[-1, 0] - gt_win[0, 0]),
            'reference_rows': int(m.sum()),
            'reference_bbox_min': ref.min(0).tolist(),
            'reference_bbox_max': ref.max(0).tolist(),
            'independent_of_prediction': True,
        },
        'pcd': {
            'path': str(tls_path),
            'points': hdr['points'],
            'stride': hdr['stride'],
            'fields': hdr['fields'],
            'data': hdr['data'],
            'bytes': Path(tls_path).stat().st_size,
        },
        'bbox_with_margin': [lo.tolist(), hi.tolist()],
    }

    p = geometry_eval.load_pcd_xyz_roi(
        tls_path, bbox=((lo[0], hi[0]), (lo[1], hi[1]), (lo[2], hi[2]))
    )
    payload['bbox_crop'] = {
        'read_points': p['read_points'],
        'kept_points': p['kept_points'],
        'xyz_bytes': int(p['xyz'].nbytes),
    }
    roi = geometry_eval.crop_roi(p['xyz'], ref, float(roi_radius_m))
    payload['roi_crop'] = {
        'before': roi['before'],
        'after': roi['after'],
        'radius_m': float(roi_radius_m),
    }
    vox = geometry_eval.voxel_downsample(roi['points'], float(voxel_m))
    payload['voxel'] = {
        'before': vox['before'],
        'after': vox['after'],
        'voxel_m': float(voxel_m),
    }
    if vox['after']:
        pts = vox['points']
        payload['roi_extent_m'] = (pts.max(0) - pts.min(0)).tolist()
        payload['roi_density_points_per_m2'] = float(
            vox['after'] / max((pts[:, 0].max() - pts[:, 0].min()) * (pts[:, 1].max() - pts[:, 1].min()), 1e-9)
        )

    tls_out = out_dir / 'tls_roi_360s_voxel002.npy'
    ref_out = out_dir / 'reference_trajectory_360s.npy'
    meta_out = out_dir / 'tls_prepare_360s.json'
    np.save(tls_out, vox['points'].astype(np.float32))
    np.save(ref_out, ref.astype(np.float64))
    payload['outputs'] = {
        'tls_points': str(tls_out),
        'reference_trajectory': str(ref_out),
        'meta': str(meta_out),
    }
    payload['wall_sec'] = round(time.time() - t0, 2)
    meta_out.write_text(json.dumps(payload, indent=2) + '\n')
    print(f'[b1-tls-360s] rows={int(m.sum())} span={payload["frozen"]["window_sec"]:.3f}s '
          f'tls_voxel={vox["after"]} wall={payload["wall_sec"]}s -> {out_dir}')
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', default=str(DEFAULT_OUT))
    ap.add_argument('--replay-dir', default=str(FIX_REPLAY))
    ap.add_argument('--tls', default=str(TLS))
    ap.add_argument('--gt', default=str(GT))
    args = ap.parse_args(argv)
    prepare_360s_tls(
        out_dir=Path(args.out_dir),
        replay_dir=Path(args.replay_dir),
        tls_path=Path(args.tls),
        gt_path=Path(args.gt),
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
