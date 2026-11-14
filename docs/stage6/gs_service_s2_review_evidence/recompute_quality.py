#!/usr/bin/env python3
"""Independent CPU recomputation of GS-S2 subset PSNR and the Q2 paired delta.

Uses only the per-image CSVs, the frozen fixed-40 manifest and the two RGB
admission cutoffs taken from the ledger dequeue/admitted stage.  No rendering.
"""
import csv
import hashlib
import json
import statistics
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
S2_CSV = ROOT / 'output/s6/gs_service_s2/fixed40_rgb_watermark_subset/per_image.csv'
Q2_CSV = ROOT / 'output/s6/gs_quality_q2/fixed40_partial_diagnostic/per_image.csv'
MANIFEST = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'
S2_CUT = 136.637282
Q2_CUT = 82.307303


def read(path):
    with open(path, newline='') as fh:
        return list(csv.DictReader(fh))


def stats(values):
    v = sorted(values)
    return dict(n=len(v), mean=round(statistics.mean(v), 4), median=round(statistics.median(v), 4),
                min=round(v[0], 4), max=round(v[-1], 4))


def main():
    manifest_bytes = MANIFEST.read_bytes()
    manifest = json.loads(manifest_bytes)
    s2_rows = read(S2_CSV)
    q2_rows = read(Q2_CSV)

    entries = manifest.get('identities') or manifest.get('entries') or manifest.get('images')
    out = dict(manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
               manifest_top_keys=sorted(manifest.keys()))
    if entries:
        out['manifest_n'] = len(entries)
    out['s2_csv_rows'] = len(s2_rows)
    out['q2_csv_rows'] = len(q2_rows)

    s2_in = [r for r in s2_rows if float(r['rgb_progress_sec']) <= S2_CUT]
    s2_out = [r for r in s2_rows if float(r['rgb_progress_sec']) > S2_CUT]
    out['s2_in_watermark_n'] = len(s2_in)
    out['s2_in_watermark_psnr'] = stats([float(r['psnr']) for r in s2_in])
    out['s2_csv_all_n'] = len(s2_rows)

    q2_in = [r for r in q2_rows if float(r['rgb_progress_sec']) <= Q2_CUT]
    q2_out = [r for r in q2_rows if float(r['rgb_progress_sec']) > Q2_CUT]
    out['q2_csv_rows_in_Q2_cutoff'] = len(q2_in)
    out['q2_excluded_by_Q2_cutoff'] = [dict(md5=r['image_md5'], rgb=float(r['rgb_progress_sec']))
                                       for r in q2_out]
    out['q2_in_watermark_psnr'] = stats([float(r['psnr']) for r in q2_in])

    s2_by = {r['image_md5']: r for r in s2_in}
    q2_by = {r['image_md5']: r for r in q2_in}
    common = sorted(set(s2_by) & set(q2_by))
    deltas = [float(s2_by[m]['psnr']) - float(q2_by[m]['psnr']) for m in common]
    out['common_n'] = len(common)
    out['common_delta_db'] = dict(mean=round(statistics.mean(deltas), 4),
                                  median=round(statistics.median(deltas), 4),
                                  positive=sum(1 for d in deltas if d > 0),
                                  negative=sum(1 for d in deltas if d < 0))

    # Q2 row not in the common set because its own RGB progress is above Q2 cutoff.
    s2_only_vs_q2 = sorted(set(s2_by) - set(q2_by))
    q2_only_vs_s2 = sorted(set(q2_by) - set(s2_by))
    out['s2_in_not_common_md5'] = [dict(md5=m, rgb=float(s2_by[m]['rgb_progress_sec'])) for m in s2_only_vs_q2]
    out['q2_in_not_common_md5'] = [dict(md5=m, rgb=float(q2_by[m]['rgb_progress_sec'])) for m in q2_only_vs_s2]

    import random
    from math import comb

    def paired(ms):
        d = [float(s2_by[m]['psnr']) - float(q2_by[m]['psnr']) for m in ms]
        pos = sum(x > 0 for x in d)
        neg = sum(x < 0 for x in d)
        n = pos + neg
        p = min(1.0, 2 * sum(comb(n, k) for k in range(0, min(pos, neg) + 1)) / 2 ** n) if n else None
        random.seed(0)
        boot = sorted(statistics.mean(random.choices(d, k=len(d))) for _ in range(20000)) if d else []
        return dict(n=len(d), mean=round(statistics.mean(d), 4) if d else None,
                    median=round(statistics.median(d), 4) if d else None,
                    positive=pos, negative=neg, sign_test_p=round(p, 3) if p is not None else None,
                    bootstrap95=[round(boot[500], 3), round(boot[19500], 3)] if boot else None)

    span = [m for m in common if float(s2_by[m]['rgb_progress_sec']) <= 28.607137]
    beyond = [m for m in common if float(s2_by[m]['rgb_progress_sec']) > 28.607137]
    out['paired_all_common'] = paired(common)
    out['paired_common_in_photometric_training_span_le_28_607'] = paired(span)
    out['paired_common_beyond_28_607'] = paired(beyond)

    # Same identity, same frame: check the common rows share image md5 and ordinal set.
    out['common_md5_in_s2_all'] = len(set(r['image_md5'] for r in s2_rows) & set(q2_by))
    out['common_md5_in_q2_all'] = len(set(r['image_md5'] for r in q2_rows) & set(s2_by))
    # Mean of the ALL-25 Q2 set vs S2 39 set is reported only as a non-paired fact.
    out['q2_all_csv_psnr'] = stats([float(r['psnr']) for r in q2_rows])
    out['s2_all_csv_psnr'] = stats([float(r['psnr']) for r in s2_rows])

    Path(__file__).with_name('recompute_quality.json').write_text(
        json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False) + '\n')
    print(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == '__main__':
    main()
