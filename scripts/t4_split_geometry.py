"""T4 (plan.md §7.11.6): split-geometry audit, thresholds frozen before training.

Non-near-duplicate iff translation >= 0.05 m AND rotation >= 1.0 deg
from held-out camera to nearest train camera (camera-center metric).
"""
import json
from pathlib import Path

import numpy as np

THRESH_T = 0.05
THRESH_R = 1.0
TEST_EVERY = 8
WINDOW = 32


def cam_center_w2c(pose):
    pose = np.asarray(pose, dtype=np.float64)
    R, t = pose[:3, :3], pose[:3, 3]
    return (-R.T @ t)


def rot_deg(p1, p2):
    R = p1[:3, :3].T @ p2[:3, :3]
    cos_val = float(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0))
    return float(np.degrees(np.arccos(cos_val)))


def held_out(start):
    return [start + i for i in range(WINDOW) if (i + 1) % TEST_EVERY == 0]


def train_idx(start):
    return [start + i for i in range(WINDOW) if (i + 1) % TEST_EVERY != 0]


def load_poses(kf_dir, indices):
    out = {}
    for i in indices:
        z = np.load(str(Path(kf_dir) / f'{i:06d}.npz'), allow_pickle=True)
        out[i] = np.asarray(z['pose'], dtype=np.float64)
    return out


def audit(name, kf_dir, start):
    ho = held_out(start)
    tr = train_idx(start)
    poses = load_poses(kf_dir, list(range(start, start + WINDOW)))
    rows = []
    all_ok = True
    for h in ho:
        hc = cam_center_w2c(poses[h])
        best_t, best_r, nearest = 1e9, 1e9, -1
        for t in tr:
            dt = float(np.linalg.norm(hc - cam_center_w2c(poses[t])))
            dr = rot_deg(poses[h], poses[t])
            if dt < best_t:
                best_t, best_r, nearest = dt, dr, t
        ok = best_t >= THRESH_T and best_r >= THRESH_R
        all_ok = all_ok and ok
        rows.append({
            'held_out_kf': h,
            'nearest_train_kf': nearest,
            'min_dist_m': round(best_t, 5),
            'min_rot_deg': round(best_r, 4),
            'pass': ok,
        })
        print(f'[{name}] ho kf{h} nearest train kf{nearest} '
              f'dist={best_t:.4f}m rot={best_r:.3f}deg pass={ok}', flush=True)
    return {
        'start_kf': start,
        'end_kf': start + WINDOW - 1,
        'n_train': len(tr),
        'n_held_out': len(ho),
        'held_out_indices': ho,
        'train_indices': tr,
        'held_out_distances': rows,
        'pass': all_ok,
    }


def main():
    out = {
        'thresholds': {
            'translation_m': THRESH_T,
            'rotation_deg': THRESH_R,
            'rule': 'non-near-duplicate iff dist>=0.05m AND rot>=1.0deg (camera center)',
            'basis': 'plan.md §7.11.6 T4; W-A adjacent median 0.162m / 3.46deg, ~1/3 as lower bound',
            'metric': 'camera_center from w2c pose; rotation from relative R_w2c',
        },
        'W-A': audit('W-A', 'output/record_run_v2/recordings/run_002/keyframes', 374),
        'W-C': audit('W-C', 'output/record_run_v3/recordings/run_003/keyframes', 201),
    }
    path = Path('output/S1_1_static_baseline/split_geometry.json')
    # keep old W2/W3 under archive key if present
    if path.exists():
        old = json.loads(path.read_text())
        if 'W2' in old or 'W3' in old:
            out['legacy_W2_W3_audit_only'] = {k: old[k] for k in ('W2', 'W3') if k in old}
    path.write_text(json.dumps(out, indent=2))
    print(f'W-A pass={out["W-A"]["pass"]}  W-C pass={out["W-C"]["pass"]}', flush=True)
    print(f'wrote {path}', flush=True)


if __name__ == '__main__':
    main()
