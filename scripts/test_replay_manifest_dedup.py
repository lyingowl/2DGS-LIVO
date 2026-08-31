"""Regression test: replay manifest dedup must keep window selection correct.

Root cause (found 2026-08-31 while running T7): run_003's manifest.jsonl
accumulated TWO recording passes because ReplayRecorder appends without
truncating (580 keyframes + 2005 pointclouds from an aborted first pass, then
609 + 6913 from the second pass).  The npz files on disk are the second pass's
overwritten output.  Because ReplayCameraProvider slices the keyframe list by
*position* (--replay_start_keyframe), the duplicate entries shifted every
selection: W-C (201-232) actually trained on ~100-116, W-D (440-471) on
~220-235.  That invalidated the T5/T6a held-out baseline numbers.

The fix deduplicates the manifest by (idx, type) keeping the last occurrence
in `_load_manifest`, restoring the intended mapping:
  --replay_start_keyframe 201 -> kf201..kf232, held-out 208/216/224/232
  --replay_start_keyframe 440 -> kf440..kf471, held-out 447/455/463/471

CUDA REQUIRED.  This test builds `Camera` objects through ReplayCameraProvider
(and reads run_003 keyframes whose `lidar_depth` is moved with `.cuda()`), so
it must run on a machine with CUDA; on a CPU-only box it raises
`RuntimeError: No CUDA GPUs are available` (not a silent PASS).  Exit 0 == pass.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from replay_bridge import ReplayCameraProvider  # noqa: E402
from replay_bridge import _load_manifest  # noqa: E402


def main():
    rep = str(Path(__file__).resolve().parent.parent /
              'output/record_run_v3/recordings/run_003')
    if not Path(rep).exists():
        print('SKIP: run_003 missing')
        return 0

    entries = _load_manifest(rep)
    kf = [e for e in entries if e.get('type') == 'keyframe']
    pc = [e for e in entries if e.get('type') == 'pointcloud']
    # After dedup the manifest must match the files on disk.
    import json
    raw = [json.loads(l) for l in
           (Path(rep) / 'manifest.jsonl').read_text().splitlines() if l.strip()]
    assert len(kf) == 609, f'expected 609 keyframes after dedup, got {len(kf)}'
    assert len(pc) == 6913, f'expected 6913 pointclouds after dedup, got {len(pc)}'
    assert len(entries) < len(raw), 'dedup must shrink the manifest'
    print('[dedup] manifest {} -> {} (kf={} pc={})'.format(
        len(raw), len(entries), len(kf), len(pc)))

    # Registered windows must now map to the intended keyframes.
    checks = [
        (201, 'W-C', [208, 216, 224, 232]),
        (440, 'W-D', [447, 455, 463, 471]),
    ]
    for start, label, expected_test in checks:
        p = ReplayCameraProvider(replay_dir=rep, window_size=32, test_every=8,
                                 max_keyframes=32, start_keyframe=start,
                                 ingest_every_n_iters=0)
        tr = sorted(c.replay_index for c in p.get_train_cameras())
        te = sorted(c.replay_index for c in p.get_test_cameras())
        assert te == expected_test, (
            f'{label} held-out mismatch: {te} != {expected_test}')
        assert tr[0] == start and tr[-1] == start + 30, (
            f'{label} train range {tr[0]}..{tr[-1]} != {start}..{start + 30} '
            '(max train idx is start+30 because kf start+31 is held out)')
        # held-out must not leak into train
        assert not set(te) & set(tr), f'{label} held-out overlaps train'
        print('[window] {} kf{}..{} test={} train_count={} OK'.format(
            label, tr[0], tr[-1], te, len(tr)))

    print('[dedup-window] PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
