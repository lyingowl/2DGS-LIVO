#!/usr/bin/env python3
"""GS-B1 read-only coverage/quality linkage from existing attempt artifacts."""
import argparse
import csv
import json
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--analysis', required=True)
    parser.add_argument('--endpoint-eval', required=True)
    parser.add_argument('--frozen', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    analysis = Path(args.analysis)
    service = json.loads((analysis / 'service.json').read_text())
    quality = json.loads((Path(args.endpoint_eval) / 'summary.json').read_text())
    frozen = json.loads(Path(args.frozen).read_text())
    accepted = list(csv.DictReader(open(analysis / 'service_accepted_train.csv')))
    rate = list(csv.DictReader(open(analysis / 'service_rate_rejects.csv')))

    frozen_keys = {(e['image_md5'], round(float(e['source_time']), 6))
                   for e in frozen['last_train']}
    accepted_last = [r for r in accepted
                     if 105.0 <= float(r['bag_progress_sec']) < 140.0]
    accepted_in_frozen = [r for r in accepted_last
                          if (r['image_md5'] if 'image_md5' in r else None,
                              round(float(r['source_time']), 6)) in frozen_keys]
    # service_accepted_train.csv has no image_md5; use the endpoint per-image
    # decisions to cross-check instead of inventing a uid join.
    per_image = list(csv.DictReader(open(Path(args.endpoint_eval) / 'per_image.csv')))
    old_train_rows = [r for r in per_image if r['split'] == 'last_train']
    accepted_old = [r for r in old_train_rows if r['run_accepted'] == 'True']
    rate_old = [r for r in old_train_rows if r['run_reason'] == 'rate_limit']
    low_old = [r for r in old_train_rows if r['run_reason'] == 'low_motion']
    unseen_old = [r for r in old_train_rows if r['run_decision'] == 'not_seen']

    payload = dict(
        schema='gs-b1-coverage-quality-v1',
        accepted_train_total=len(accepted),
        accepted_train_in_105_140=len(accepted_last),
        frozen_old_train_total=len(frozen['last_train']),
        frozen_old_train_accepted_this_run=len(accepted_old),
        frozen_old_train_rate_limited=len(rate_old),
        frozen_old_train_low_motion=len(low_old),
        frozen_old_train_not_seen=len(unseen_old),
        accepted_train_in_105_140_outside_frozen_old_train=(
            len(accepted_last) - len(accepted_old)),
        rate_limit_rejects_total=service['denominators']['rate_limit_total'],
        rate_limit_rejects_in_105_140=sum(
            1 for r in rate if 105.0 <= float(r['bag_progress_sec'] or -1) < 140.0),
        accepted_source_progress=service['rate_limit']['accepted_train_source_progress'],
        accepted_intervals=service['rate_limit']['accepted_train_intervals'],
        per_accepted_train_updates=service['per_accepted_train']['valid_updates'],
        per_accepted_train_attempts=service['per_accepted_train']['selected_attempts'],
        fixed40_quality=quality['fixed40'],
        last_train_quality=quality['last_train'],
        last_train_by_progress=quality['last_train_by_progress'],
        last_train_by_run_decision=quality['last_train_by_run_decision'],
        note='Quality identities are joined by image_md5 + source_time; run-local '
             'uids are never used. The frozen old train set is fixed before the run.',
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
