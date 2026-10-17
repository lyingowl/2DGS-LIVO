"""Freeze KF-E's 40 test identities from the existing fixed split.

Rule (no quality column is read):
  * domain: split=test, eligible, unambiguous, 0 <= bag_progress_sec < 140.0
  * sort by (bag_progress_sec, record_index), split into 10 equal-count strata
  * inside each stratum, order by SHA256('kf-e-fixed40-v1:'+image_md5) and
    take the first 4 distinct image identities

Usage:
    python scripts/tm_kf_e_freeze.py \
        --split output/s6/tmr_preflight/m2v/identity/identity_split.json \
        --out output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json
"""
import argparse
import hashlib
import json
from pathlib import Path

RULE = 'kf-e-fixed40-v1'
PREFIX_END_SEC = 140.0
PER_STRATUM = 4
STRATA = 10


def canonical_sha256(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(',', ':'),
                   allow_nan=False).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--split', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    split = json.loads(Path(args.split).read_text())
    domain = [r for r in split['records']
              if r.get('split') == 'test' and r.get('eligible') is True
              and not r.get('ambiguous', False)
              and 0.0 <= float(r['bag_progress_sec']) < PREFIX_END_SEC]
    domain.sort(key=lambda r: (float(r['bag_progress_sec']),
                               int(r['record_index'])))
    if len(domain) < STRATA * PER_STRATUM:
        selected = domain
    else:
        selected = []
        seen = set()
        for index in range(STRATA):
            start = index * len(domain) // STRATA
            end = (index + 1) * len(domain) // STRATA
            stratum = sorted(
                domain[start:end],
                key=lambda r: hashlib.sha256(
                    (RULE + ':' + r['image_md5']).encode()).hexdigest())
            picked = 0
            for record in stratum:
                if record['image_md5'] in seen:
                    continue
                seen.add(record['image_md5'])
                selected.append(dict(
                    stratum=index,
                    image_md5=record['image_md5'],
                    payload_md5=record['payload_md5'],
                    record_index=int(record['record_index']),
                    rgb_source_ordinal=int(record['rgb_source_ordinal']),
                    header_time_sec=float(record['header_time_sec']),
                    bag_progress_sec=float(record['bag_progress_sec']),
                    encoding=record.get('encoding'),
                    width=int(record.get('width', 0)),
                    height=int(record.get('height', 0)),
                ))
                picked += 1
                if picked == PER_STRATUM:
                    break
            if picked != PER_STRATUM:
                raise AssertionError('stratum %d supplied only %d identities'
                                     % (index, picked))
    selected.sort(key=lambda r: (r['bag_progress_sec'], r['record_index']))
    identities = [{k: r[k] for k in ('image_md5', 'payload_md5', 'record_index',
                                     'rgb_source_ordinal', 'header_time_sec',
                                     'bag_progress_sec')} for r in selected]
    manifest = dict(
        schema='tmr-kf-e-frozen-test-v1',
        rule=RULE,
        rule_text=('split=test & eligible & unambiguous & 0<=bag_progress_sec<140; '
                   '10 equal-count source-time strata; per stratum first 4 by '
                   "SHA256('kf-e-fixed40-v1:'+image_md5); no quality column read"),
        source_split=str(args.split),
        source_split_sha256=hashlib.sha256(Path(args.split).read_bytes()).hexdigest(),
        bag_sha256=split.get('bag_sha256'),
        prefix_end_sec=PREFIX_END_SEC,
        domain_count=len(domain),
        frozen_count=len(selected),
        strata=STRATA,
        per_stratum=PER_STRATUM,
        selected=selected,
        identities=identities,
        identity_list_sha256=canonical_sha256(identities),
    )
    manifest['manifest_sha256'] = canonical_sha256(
        {k: v for k, v in manifest.items() if k != 'manifest_sha256'})
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True,
                              allow_nan=False) + '\n')
    print(json.dumps(dict(frozen=len(selected), domain=len(domain),
                          identity_list_sha256=manifest['identity_list_sha256'],
                          manifest_sha256=manifest['manifest_sha256'],
                          max_progress=max(r['bag_progress_sec'] for r in selected)),
                     indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
