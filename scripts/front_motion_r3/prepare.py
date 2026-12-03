"""Freeze disjoint D03-new and D01-new audit windows with temporal-separation audit."""
import json
import sys
from collections import deque
from pathlib import Path

import numpy as np
import rosbag


def select_disjoint_window(prior: Path, bag: Path, min_sep_ns: int):
    excluded_samples = json.loads((prior / 'samples.json').read_text())
    excluded = np.array([int(s['stamp']) for s in excluded_samples], dtype=np.int64)
    old_contexts = [(int(s['context'][0]), int(s['context'][-1])) for s in excluded_samples]
    stamps = np.array([int(r.split()[0]) for r in (prior / 'regions.txt').open()], dtype=np.int64)
    trace = next(prior.glob(f'{bag.stem}.*/Dboth/state.txt'))
    lio = {int(r[13]) for line in trace.open() if (r := line.split())[8] == 'L'}
    chosen = []
    skipped_bins = []
    for i, group in enumerate(np.array_split(stamps, 48)):
        valid = [int(t) for t in group if t in lio and int(np.min(np.abs(excluded - t))) > min_sep_ns]
        if valid:
            t = min(valid, key=lambda x: abs(x - int(group[len(group) // 2])))
            j = int(np.searchsorted(stamps, t))
            ctx = [int(x) for x in stamps[[max(0, j - 15), j, min(len(stamps) - 1, j + 15)]]]
            chosen.append(dict(id=f'F{i + 1:02}', stamp=t, context=ctx))
        else:
            skipped_bins.append(i + 1)

    new_stamps = np.array([s['stamp'] for s in chosen], dtype=np.int64)
    min_center_sep_s = float(np.min(np.abs(new_stamps[:, None] - excluded[None, :])) * 1e-9) if len(chosen) else None
    inter_sample_min_s = float(np.min(np.diff(new_stamps)) * 1e-9) if len(chosen) > 1 else None
    ctx_overlaps = []
    for s in chosen:
        a, b = s['context'][0], s['context'][-1]
        for idx_old, (oa, ob) in enumerate(old_contexts):
            if max(a, oa) <= min(b, ob):
                ctx_overlaps.append(dict(new_id=s['id'], old_idx=idx_old, new_ctx=[a, b], old_ctx=[oa, ob]))
    audit = dict(
        sequence=bag.stem,
        min_sep_threshold_s=min_sep_ns * 1e-9,
        selected_frames=len(chosen),
        skipped_bins=skipped_bins,
        min_center_sep_s=min_center_sep_s,
        inter_sample_min_s=inter_sample_min_s,
        context_overlaps=ctx_overlaps,
    )
    return chosen, audit


def extract_frames(root: Path, bag: Path, chosen: list, audit: dict):
    rgb = '/camera/color/image_raw/compressed'
    depth = '/camera/aligned_depth_to_color/image_raw/compressedDepth'
    frames = root / 'frames'
    history = root / 'history'
    for path in (frames, history):
        path.mkdir(parents=True, exist_ok=True)
    centers = {s['stamp']: s for s in chosen}
    wanted = {t for s in chosen for t in s['context']}
    last_rgb = deque(maxlen=3)
    last_depth = deque(maxlen=4)
    with rosbag.Bag(str(bag)) as stream:
        for topic, msg, _ in stream.read_messages(topics=[rgb, depth]):
            t = msg.header.stamp.to_nsec()
            if topic == depth:
                last_depth.append((t, msg.data))
                continue
            if t in wanted:
                (frames / f'{t}.jpg').write_bytes(msg.data)
            valid = [pair for pair in last_depth if 0 <= t - pair[0] <= 40_000_000]
            source = max(valid, key=lambda v: v[0]) if valid else None
            if t in centers:
                s = centers[t]
                past, img, pdepth = last_rgb[0]
                assert len(last_rgb) == 3 and past < t
                s['past'] = past
                (history / f'{t}.jpg').write_bytes(img)
                for directory, pair, key, epoch in [
                    (frames, source, 'depth_stamp', t),
                    (history, pdepth, 'past_depth_stamp', past),
                ]:
                    s.pop(key, None)
                    if pair is None:
                        continue
                    stamp, data = pair
                    start = data.find(b'\x89PNG')
                    if start < 0:
                        continue
                    assert 0 <= epoch - stamp <= 40_000_000
                    (directory / f'{t}.png').write_bytes(data[start:])
                    s[key] = stamp
            last_rgb.append((t, msg.data, source))
    assert all('past' in s for s in chosen)
    audit['with_both_depths'] = sum(1 for s in chosen if 'depth_stamp' in s and 'past_depth_stamp' in s)
    (root / 'samples.json').write_text(json.dumps(chosen, indent=2))
    (root / 'targets.txt').write_text(''.join(f"{s['stamp']}\n" for s in chosen))
    (root / 'window_audit.json').write_text(json.dumps(audit, indent=2))


if __name__ == '__main__':
    root, prior, bag = map(Path, sys.argv[1:4])
    sep_ns = int(float(sys.argv[4]) * 1_000_000_000)
    chosen, audit = select_disjoint_window(prior, bag, sep_ns)
    extract_frames(root, bag, chosen, audit)
    print(json.dumps(audit))
