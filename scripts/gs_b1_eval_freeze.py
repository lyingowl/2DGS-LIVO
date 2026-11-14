#!/usr/bin/env python3
"""GS-B1: freeze the two offline-evaluation identity sets before the online run.

No image rendering, no CUDA.  Uses the Q4 identity/camera manifest and the
original fixed-40 manifest.  The frozen last-segment train set is
``105 <= source_progress_sec < 140`` from the Q4 manifest, independent of what
the GS-B1 online run later accepts.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXED40_SHA256 = 'eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1'
Q4_MANIFEST_SHA256 = '73894d616b22a219f14e2b7998c52b48c8398766cdaa183d9a04e2e4fff223b9'


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _camera_entry(entry, *, ordinal, split):
    return dict(
        split=split,
        ordinal=int(ordinal),
        q4_uid=int(entry['uid']),
        image_md5=entry['image_md5'],
        image_path=entry['image_path'],
        source_time=float(entry['source_time']),
        source_progress_sec=float(entry['source_progress_sec']),
        w2c=entry['w2c'],
        fx=float(entry['fx']), fy=float(entry['fy']),
        cx=float(entry['cx']), cy=float(entry['cy']),
        width=int(entry['width']), height=int(entry['height']),
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--camera-manifest', default=str(
        ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json'))
    parser.add_argument('--fixed40-manifest', default=str(
        ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'))
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    q4_path = Path(args.camera_manifest)
    fixed_path = Path(args.fixed40_manifest)
    q4_sha = _sha256(q4_path)
    fixed_sha = _sha256(fixed_path)
    if q4_sha != Q4_MANIFEST_SHA256:
        raise SystemExit('Q4 camera manifest hash changed: %s' % q4_sha)
    if fixed_sha != FIXED40_SHA256:
        raise SystemExit('fixed40 manifest hash changed: %s' % fixed_sha)

    q4 = json.loads(q4_path.read_text())
    fixed = json.loads(fixed_path.read_text())
    fixed40 = [_camera_entry(e, ordinal=i, split='eval')
               for i, e in enumerate(q4['eval'])]
    if len(fixed40) != 40:
        raise SystemExit('Q4 eval list is not 40')
    if len(fixed['cameras']) != 40:
        raise SystemExit('fixed40 manifest is not 40')
    # Cross-check Q4 eval identities against the frozen fixed-40 manifest,
    # without using mutable online UIDs.
    fixed_md5 = {c['image_md5'] for c in fixed['cameras']}
    q4_eval_md5 = {c['image_md5'] for c in fixed40}
    if fixed_md5 != q4_eval_md5:
        raise SystemExit('Q4 eval / fixed40 identity sets differ')

    last_train = []
    for entry in q4['train']:
        progress = float(entry['source_progress_sec'])
        if 105.0 <= progress < 140.0:
            last_train.append(_camera_entry(entry, ordinal=-1, split='train'))
    if not last_train:
        raise SystemExit('frozen last-segment train set is empty')

    missing = []
    for row in fixed40 + last_train:
        if not Path(row['image_path']).is_file():
            missing.append(row['image_path'])
    if missing:
        raise SystemExit('missing frozen GT images: %s' % missing[:3])

    payload = dict(
        schema='gs-b1-frozen-eval-v1',
        selection_rule=dict(
            fixed40='Q4 original eval/fixed-40 identities; no substitution',
            last_train='Q4 camera_manifest train with source_progress_sec in [105,140); '
                       'includes frames this run may not accept',
        ),
        counts=dict(fixed40=len(fixed40), last_train=len(last_train),
                    last_train_accepted_unknown_until_run=True),
        source_hashes=dict(camera_manifest=q4_sha, fixed40_manifest=fixed_sha),
        fixed40=fixed40,
        last_train=last_train,
        no_uid_binding_note='Evaluation keys are image_md5 + source_time; online frame_uid '
                            'is not used as an identity key.',
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(schema=payload['schema'], counts=payload['counts'],
                          source_hashes=payload['source_hashes']),
                     indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
