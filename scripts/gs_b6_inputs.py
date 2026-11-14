#!/usr/bin/env python3
"""GS-B6 input freeze: reuse the B5/B1 identities and B4 full-precision gate.

No image is re-selected and no run artifact is rewritten.  The B5 fixed40/98
lists and split are reused byte-for-byte; the gate is not re-estimated.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    root = Path(args.out)
    frozen_path = root / 'frozen_eval_manifest.json'
    noise_path = root / 'b4_noise_gate.json'
    b1_commands = root / 'b1_commands.json'
    b1_cfg = root / 'b1_slam_cfg.json'
    b1_prepare = root / 'b1_prepare.json'
    b5_inputs = Path('/home/zcyf/Project/2d-gaussian-splatting/'
                     'output/s6/gs_budget_b5/inputs')

    frozen = json.loads(frozen_path.read_text())
    noise = json.loads(noise_path.read_text())
    tail = [row for row in frozen['last_train']
            if 125.0 <= float(row['source_progress_sec']) < 140.0]
    fixed_keys = {(row['image_md5'], round(float(row['source_time']), 6))
                  for row in frozen['fixed40']}
    train_keys = {(row['image_md5'], round(float(row['source_time']), 6))
                  for row in frozen['last_train']}
    gates = {(row['set_or_segment'], row['metric']): row['threshold_2s']
             for row in noise['table']}

    checks = dict(
        fixed40_n=len(frozen['fixed40']) == 40,
        last_train_n=len(frozen['last_train']) == 98,
        tail43_n=len(tail) == 43,
        fixed40_train_intersection_zero=not (fixed_keys & train_keys),
        fixed40_psnr_gate=gates.get(('fixed40', 'psnr')),
        fixed40_ssim_gate=gates.get(('fixed40', 'ssim')),
        last98_psnr_gate=gates.get(('last_train_98', 'psnr')),
        last98_ssim_gate=gates.get(('last_train_98', 'ssim')),
        tail43_psnr_gate=gates.get(('tail43_125_140', 'psnr')),
        tail43_ssim_gate=gates.get(('tail43_125_140', 'ssim')),
        same_as_b5_frozen=(
            _sha256(frozen_path) == _sha256(b5_inputs / 'frozen_eval_manifest.json')),
        same_as_b5_gate=(
            _sha256(noise_path) == _sha256(b5_inputs / 'b4_noise_gate.json')),
    )
    ok = all(value is True or isinstance(value, float)
             for value in checks.values())
    payload = dict(
        schema='gs-b6-source-inputs-v1',
        checks=checks,
        ok=bool(ok),
        frozen_eval_manifest=dict(path=str(frozen_path),
                                  sha256=_sha256(frozen_path)),
        noise_gate=dict(path=str(noise_path), sha256=_sha256(noise_path),
                        scale_rule=noise.get('scale_rule'),
                        pairing=noise.get('pairing'),
                        repeat=noise.get('repeat')),
        b1_commands=dict(path=str(b1_commands), sha256=_sha256(b1_commands)),
        b1_slam_cfg=dict(path=str(b1_cfg), sha256=_sha256(b1_cfg)),
        b1_prepare=dict(path=str(b1_prepare), sha256=_sha256(b1_prepare)),
        b5_inputs_dir=str(b5_inputs),
        identity_rule='image_md5 + source_time; run-local uid is never used to join',
        sets=dict(fixed40=len(frozen['fixed40']),
                  last_train_98=len(frozen['last_train']),
                  tail43_125_140=len(tail)),
        source_segments='[0,35) [35,70) [70,105) [105,140) from frozen source_progress_sec',
    )
    root.joinpath('source_inputs.json').write_text(
        json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
