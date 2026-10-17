#!/usr/bin/env python3
"""Post-run fixed-40 pose sensitivity for one seed (CPU only).

Reads ctl/cand ``terminal_fixed40/measurements.csv`` plus ``alternatives.csv``
and reports whether either alternative odom pose flips the +0.2 dB adoption
decision.  It never changes the main 40 denominator or the main pose.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils import terminal_eval as te  # noqa: E402


def _read(path):
    with open(path, newline='') as stream:
        return list(csv.DictReader(stream))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--ctl-dir', required=True)
    parser.add_argument('--cand-dir', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--threshold-db', type=float, default=0.2)
    args = parser.parse_args(argv)

    def load(arm_dir):
        base = Path(arm_dir) / 'terminal_fixed40'
        main = _read(base / 'measurements.csv')
        alt = _read(base / 'alternatives.csv')
        for row in main + alt:
            row['psnr'] = float(row['psnr'])
            row['odom_record_index'] = int(row.get('odom_record_index', -1))
        return main, alt

    ctl_main, ctl_alt = load(args.ctl_dir)
    cand_main, cand_alt = load(args.cand_dir)
    result = te.pose_sensitivity(ctl_main, cand_main, ctl_alt, cand_alt,
                                 threshold_db=args.threshold_db)
    result.update(schema='tmr-kf-e-pose-sensitivity-v1',
                  ctl_dir=str(Path(args.ctl_dir).resolve()),
                  cand_dir=str(Path(args.cand_dir).resolve()),
                  threshold_db=args.threshold_db,
                  main_denominator=len(ctl_main),
                  semantics='sensitivity only; main 40/pose frozen; pose_sensitive '
                            'rejects adoption instead of switching pose')
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
