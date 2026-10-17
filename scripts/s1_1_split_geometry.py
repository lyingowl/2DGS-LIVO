"""S1.1 task 2: split geometry audit for W2 and W3.

Reports each held-out frame's translation and rotation distance to the nearest
train frame, to verify no held-out frame is a near-duplicate of a train frame.
"""
import json
import os
import sys

import numpy as np

REPLAY_DIR = 'output/record_run_v2/recordings/run_002/keyframes'
OUT_PATH = 'output/S1_1_static_baseline/split_geometry.json'

WINDOWS = {
    'W2': {'start': 82, 'end': 113, 'held_out': [89, 97, 105, 113]},
    # test_every=8 → positions (i+1)%8==0 → i=7,15,23,31 → kf89,97,105,113
    'W3': {'start': 114, 'end': 145, 'held_out': [121, 129, 137, 145]},
    # test_every=8 → i=7,15,23,31 → kf121,129,137,145
}


def load_pose(kf_dir, idx):
    d = np.load(os.path.join(kf_dir, f'{idx:06d}.npz'), allow_pickle=True)
    return d['pose'].astype(float)


def pose_distance(p1, p2):
    dt = float(np.linalg.norm(p2[:3, 3] - p1[:3, 3]))
    R = p1[:3, :3].T @ p2[:3, :3]
    cos_val = float(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0))
    dr_deg = float(np.degrees(np.arccos(cos_val)))
    return dt, dr_deg


def main():
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)

    result = {}
    for wname, cfg in WINDOWS.items():
        indices = list(range(cfg['start'], cfg['end'] + 1))
        held_out = set(cfg['held_out'])
        train = [i for i in indices if i not in held_out]

        train_poses = {i: load_pose(REPLAY_DIR, i) for i in train}

        rows = []
        for ho_idx in sorted(held_out):
            ho_pose = load_pose(REPLAY_DIR, ho_idx)
            min_dt, min_dr = float('inf'), float('inf')
            nearest_train = -1
            for tr_idx, tr_pose in train_poses.items():
                dt, dr = pose_distance(tr_pose, ho_pose)
                if dt < min_dt:
                    min_dt, min_dr, nearest_train = dt, dr, tr_idx
            rows.append({
                'held_out_kf': ho_idx,
                'nearest_train_kf': nearest_train,
                'min_dist_m': round(min_dt, 5),
                'min_rot_deg': round(min_dr, 4),
            })
            print(f'[split] {wname} held-out kf{ho_idx}: nearest train kf{nearest_train} '
                  f'dist={min_dt:.4f}m rot={min_dr:.3f}deg')

        result[wname] = {
            'start_kf': cfg['start'],
            'end_kf': cfg['end'],
            'n_train': len(train),
            'n_held_out': len(held_out),
            'held_out_indices': sorted(held_out),
            'train_indices': train,
            'held_out_distances': rows,
        }

    with open(OUT_PATH, 'w') as f:
        json.dump(result, f, indent=2)
    print(f'[split] written to {OUT_PATH}')


if __name__ == '__main__':
    main()
