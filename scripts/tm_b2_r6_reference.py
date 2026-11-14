#!/usr/bin/env python3
"""Read-only reference extraction for B2-R6.

The old B2-R 30 s ON logs predate the current warm-up, so they are only read
here: no old arm is rerun.  ``main = lio_points_removed - ancestor copy`` and the
[0, 6) window use the same playback-relative clock as the B2-R report.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tm_b2_r30_analyze as r30  # noqa: E402

OLD = ROOT / 'output/s6/tmr_preflight/b2_r30'
OLD_RUNS = ('on1', 'on2', 'on3')


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path,
                    default=ROOT / 'output/s6/tmr_preflight/b2_r6/analysis/reference_deletions.json')
    args = ap.parse_args()
    payload = {
        'schema': 'tmr-b2-r6-reference-deletions-v1',
        'source': str(OLD),
        'runs': {n: r30.deletion_counts(OLD / n) for n in OLD_RUNS},
        'note': ('read-only extraction from existing b2_r30 logs; these runs '
                 'predate the current 6.0 s warm-up and were not rerun'),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n',
                        encoding='utf-8')
    print(json.dumps({n: {
        'early_main': d['early_0_6s']['main'],
        'full_main': d['full_run']['main'],
        'ratio': d['early_main_over_full_main'],
    } for n, d in payload['runs'].items()}, indent=2))


if __name__ == '__main__':
    main()
