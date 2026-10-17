#!/usr/bin/env python3
"""SVC-D7 single 30 s run: reuse the fixed D6 short entry with limited snapshots.

Only one training run is allowed.  The D6 cleanup decision, 0.1 m cell, 100 ms
age and 1% batch guard are unchanged.  The only additions are:
  * a default-off recorder that copies the pre-prune Gaussian state and the real
    mask for the pre-declared groups;
  * the already-fixed detector CPU/RSS monitor attachment.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_dynamic_cleanup_d6_run as d6  # noqa: E402

PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_render_d7'
ROI_JSON = PACKAGE / 'rois_d7.json'
SNAPSHOT_DIR = PACKAGE / 'snapshots'
SNAPSHOT_CONFIG = PACKAGE / 'snapshot_capture_config.json'
BAG_ORIGIN = 1732437229.7428532


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def prepare_capture_config():
    payload = dict(
        schema='tmr-d7-snapshot-capture-config-v1',
        dir=str(SNAPSHOT_DIR),
        bag_origin_sec=BAG_ORIGIN,
        max_snapshots=3,
        white_background=False,
        person_windows=[
            dict(name='uid31', start=8.0, end=12.0, label_uid=31),
            dict(name='uid79', start=24.0, end=27.0, label_uid=79),
        ],
        selection_rule=(
            'person windows: first successful batch in window; if none, first '
            'consumed confirmed no-match batch in window as zero-mask fallback. '
            'roi_out_max: successful batch with max (deleted - moving - static), '
            'ties by lower bag record index. Fixed before the run.'),
    )
    _write(SNAPSHOT_CONFIG, payload)
    return payload


def main():
    if (PACKAGE / 'started_marker.json').is_file():
        raise SystemExit('refusing a second D7 run: started marker exists')
    cfg = prepare_capture_config()
    d6.PACKAGE = PACKAGE
    d6.ROI_JSON = ROI_JSON
    d6.SNAPSHOT_CONFIG = str(SNAPSHOT_CONFIG)
    d6.ARM = 'ctl_s0'
    print(json.dumps(dict(schema='tmr-d7-run-config-v1', package=str(PACKAGE),
                          roi=str(ROI_JSON), capture=cfg), indent=2, sort_keys=True))
    result = d6.run(PACKAGE)
    _write(PACKAGE / 'd7_run_result.json', result)
    return 0 if result.get('ok') else 1


if __name__ == '__main__':
    raise SystemExit(main())
