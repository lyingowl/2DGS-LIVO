#!/usr/bin/env python3
"""GS-B4-N: CPU-only correction of the online mean-noise gate.

The B3 gate compared a *set-mean* difference against ``2 * mean_i |d_i|``.
That mixes per-image spread with the uncertainty of a set mean.  This script
recomputes the scale from the frozen R1/B1 repeat only and re-registers the
existing endpoint tables.  No image is re-rendered, no checkpoint is touched,
no GPU is queried.

For each frozen set / source segment and each metric (PSNR, SSIM) separately::

    d_i = metric_R1_i - metric_B1_i
    D   = |mean(d)|
    SD  = sample standard deviation of d (ddof = 1)
    SE  = SD / sqrt(n)
    s   = max(D, SE)
    gate = 2 * s

``N = mean_i |d_i|`` is kept only as a per-image stability descriptor; it is
never used to classify a set mean.  Missing rows, duplicate keys and n < 2 are
hard errors, not zeros.

Candidate comparisons reuse the *same* frozen identities and the *same* R1/B1
scale ``s`` for the matching set/segment/metric.  A candidate is never allowed
to define its own noise scale.
"""
import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

SEGMENTS = (('0_35', 0.0, 35.0), ('35_70', 35.0, 70.0),
            ('70_105', 70.0, 105.0), ('105_140', 105.0, 140.0))

DEFAULT_PATHS = dict(
    r1='output/s6/gs_budget_b3/r1/attempts/attempt_20261102T072758Z/endpoint_eval/per_image.csv',
    b1='output/s6/gs_budget_b1/attempts/attempt_20261102T031158Z/endpoint_eval/per_image.csv',
    s4='output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/per_camera.csv',
    b2='output/s6/gs_budget_b2/attempts/attempt_20261102T053422Z/endpoint_eval/per_image.csv',
    r3='output/s6/gs_budget_b3/r3/attempts/attempt_20261102T073215Z/endpoint_eval/per_image.csv',
)

COMPARISONS = (
    ('b1_minus_s4', 'B1 - S4 (Q4 endpoint)', 'b1', 's4'),
    ('b2_minus_b1', 'B2 - B1', 'b2', 'b1'),
    ('r3_minus_b1', 'R3 - B1', 'r3', 'b1'),
    ('r3_minus_r1', 'R3 - R1', 'r3', 'r1'),
)


def _sha256_file(path):
    import hashlib
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _load_rows(path):
    rows = list(csv.DictReader(open(path)))
    if not rows:
        raise SystemExit('empty table: %s' % path)
    for row in rows:
        if 'image_md5' not in row or 'source_time' not in row:
            raise SystemExit('table lacks image_md5/source_time: %s' % path)
        if 'psnr' not in row or 'ssim' not in row:
            raise SystemExit('table lacks psnr/ssim: %s' % path)
    return rows


def _key(row):
    return (row['image_md5'], float(row['source_time']))


def _index(rows, source):
    index = {}
    duplicates = []
    for row in rows:
        key = _key(row)
        if key in index:
            duplicates.append([key[0], key[1]])
        index[key] = row
    if duplicates:
        raise SystemExit('duplicate pairing keys in %s: %s' % (source, duplicates[:5]))
    return index


def _groups(rows):
    """Frozen B3 identities: fixed-40, its source segments, last-98, tail-43."""
    def progress(row):
        return float(row['source_progress_sec'])

    groups = dict(
        fixed40=[r for r in rows if r['split'] == 'fixed40'],
        last_train_98=[r for r in rows if r['split'] == 'last_train'],
        tail43_125_140=[r for r in rows if r['split'] == 'last_train'
                        and 125.0 <= progress(r) < 140.0],
    )
    for name, lo, hi in SEGMENTS:
        groups['fixed40_' + name] = [
            r for r in rows if r['split'] == 'fixed40' and lo <= progress(r) < hi]
        groups['last_train_' + name] = [
            r for r in rows if r['split'] == 'last_train' and lo <= progress(r) < hi]
    groups['fixed40_first_segment'] = groups['fixed40_0_35']
    return groups


def _pair(cand_rows, ref_rows, cand_name, ref_name):
    """Index both tables; duplicates are fatal, coverage is checked per group."""
    return _index(cand_rows, cand_name), _index(ref_rows, ref_name)


def _require(index, key, name, group):
    row = index.get(key)
    if row is None:
        raise SystemExit('%s missing frozen identity %s in %s' % (name, key, group))
    return row


def _stats(values):
    n = len(values)
    if n < 2:
        return None
    mean = statistics.mean(values)
    sd = statistics.stdev(values)  # ddof=1
    se = sd / math.sqrt(n)
    return dict(n=n, mean=mean, sd=sd, se=se)


def _noise_block(pairs):
    d_psnr = [p['psnr_r1'] - p['psnr_b1'] for p in pairs]
    d_ssim = [p['ssim_r1'] - p['ssim_b1'] for p in pairs]
    out = {}
    for metric, values in (('psnr', d_psnr), ('ssim', d_ssim)):
        st = _stats(values)
        if st is None:
            out[metric] = dict(
                n=len(values), status='not_testable_n_lt_2',
                note='n < 2: no D/SD/SE/s is reported and no zero is substituted',
                N_mean_abs_delta=(statistics.mean(abs(v) for v in values)
                                  if values else None))
            continue
        D = abs(st['mean'])
        s = max(D, st['se'])
        out[metric] = dict(
            n=st['n'], status='ok', mean_delta=st['mean'], D=D, sd=st['sd'],
            se=st['se'], s=s, threshold_2s=2.0 * s,
            N_mean_abs_delta=statistics.mean(abs(v) for v in values),
            n_definition='paired R1-B1 rows on frozen image_md5+source_time',
            scale_rule='s = max(|mean(R1-B1)|, SE(R1-B1)); gate = 2s')
        out[metric]['rows'] = [
            dict(image_md5=p['image_md5'],
                 source_time=p['source_time'],
                 source_progress_sec=p['source_progress_sec'],
                 d=d)
            for p, d in zip(pairs, values)]
    return out


def _classify(mean_delta, threshold):
    if abs(mean_delta) >= threshold:
        return 'above_noise_improved' if mean_delta > 0 else 'above_noise_declined'
    return 'no_conclusion'


def main(argv=None):
    parser = argparse.ArgumentParser()
    for name, rel in DEFAULT_PATHS.items():
        parser.add_argument('--' + name, default=str(ROOT / rel))
    parser.add_argument('--out-dir', default=str(ROOT / 'output/s6/gs_budget_b4/noise'))
    parser.add_argument('--summary', default=None)
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = Path(args.summary) if args.summary else (
        ROOT / 'output/s6/gs_budget_b4/analysis/b4_noise_summary.json')

    paths = {name: getattr(args, name) for name in DEFAULT_PATHS}
    tables = {name: _load_rows(path) for name, path in paths.items()}
    b1_groups = _groups(tables['b1'])

    # R1/B1 repeat: the only source of the fixed empirical scale.
    cand_index, ref_index = _pair(tables['r1'], tables['b1'], 'R1', 'B1')
    noise_groups = {}
    noise_rows = []
    for group, members in b1_groups.items():
        pairs = []
        for ref in members:
            key = _key(ref)
            c = cand_index.get(key)
            if c is None:
                raise SystemExit('R1 missing frozen identity %s' % (key,))
            pairs.append(dict(image_md5=ref['image_md5'],
                              source_time=float(ref['source_time']),
                              source_progress_sec=float(ref['source_progress_sec']),
                              psnr_r1=float(c['psnr']), psnr_b1=float(ref['psnr']),
                              ssim_r1=float(c['ssim']), ssim_b1=float(ref['ssim'])))
        block = _noise_block(pairs)
        noise_groups[group] = block
        for metric in ('psnr', 'ssim'):
            m = block[metric]
            noise_rows.append(dict(
                set_or_segment=group, metric=metric, n=m['n'],
                status=m['status'], D=m.get('D'), sd=m.get('sd'),
                se=m.get('se'), s=m.get('s'),
                threshold_2s=m.get('threshold_2s'),
                N_mean_abs_delta=m.get('N_mean_abs_delta')))

    noise_payload = dict(
        schema='gs-b4-noise-v1',
        generated_utc=__import__('time').strftime('%Y-%m-%dT%H:%M:%SZ',
                                                  __import__('time').gmtime()),
        inputs={name: dict(path=str(Path(path).resolve()),
                           sha256=_sha256_file(path), rows=len(tables[name]))
                for name, path in paths.items()},
        pairing=dict(key='image_md5 + source_time', r1_vs_b1_missing=0,
                     duplicates=0, per_group_missing='hard error'),
        scale_rule='d_i=R1_i-B1_i; D=|mean(d)|; SE=stdev(d,ddof=1)/sqrt(n); '
                   's=max(D,SE); gate=2s; N=mean|d| is descriptor only',
        repeat=dict(pair='R1 - B1', single_repeat=True,
                    note='one repeat only; SE is an empirical reference, not a '
                         'sigma estimate, confidence interval or significance test'),
        groups=noise_groups,
        table=noise_rows,
    )
    _write_json(out_dir / 'b4_noise_gate.json', noise_payload)
    _write_json(out_dir / 'b4_noise_gate.rederived.json', noise_groups)

    with open(out_dir / 'b4_noise_pairs.csv', 'w', newline='') as stream:
        fields = ['set_or_segment', 'metric', 'image_md5', 'source_time',
                  'source_progress_sec', 'd']
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for group, block in noise_groups.items():
            for metric in ('psnr', 'ssim'):
                for row in block[metric].get('rows', []):
                    writer.writerow(dict(
                        set_or_segment=group, metric=metric,
                        image_md5=row['image_md5'], source_time=row['source_time'],
                        source_progress_sec=row['source_progress_sec'], d=row['d']))

    with open(out_dir / 'b4_noise_gate.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(noise_rows[0].keys()))
        writer.writeheader()
        writer.writerows(noise_rows)

    # Re-register the existing endpoint comparisons under the frozen R1/B1 scale.
    comparisons = {}
    for cid, label, cand_name, ref_name in COMPARISONS:
        cand_index, ref_index = _pair(tables[cand_name], tables[ref_name],
                                      cand_name.upper(), ref_name.upper())
        groups = {}
        for group, ref_members in b1_groups.items():
            pairs = []
            for member in ref_members:
                key = _key(member)
                c = _require(cand_index, key, cand_name.upper(), group)
                r = _require(ref_index, key, ref_name.upper(), group)
                pairs.append(dict(image_md5=member['image_md5'],
                                  source_time=float(member['source_time']),
                                  source_progress_sec=float(member['source_progress_sec']),
                                  cand_psnr=float(c['psnr']), ref_psnr=float(r['psnr']),
                                  cand_ssim=float(c['ssim']), ref_ssim=float(r['ssim'])))
            n = len(pairs)
            if n < 2:
                groups[group] = dict(
                    n=n, status='not_testable_n_lt_2',
                    note='n < 2: no set-mean difference or classification is reported',
                    mean_delta_psnr=(statistics.mean(
                        p['cand_psnr'] - p['ref_psnr'] for p in pairs) if pairs else None),
                    mean_delta_ssim=(statistics.mean(
                        p['cand_ssim'] - p['ref_ssim'] for p in pairs) if pairs else None))
                continue
            d_psnr = [p['cand_psnr'] - p['ref_psnr'] for p in pairs]
            d_ssim = [p['cand_ssim'] - p['ref_ssim'] for p in pairs]
            block = dict(n=n, status='ok',
                         mean_delta_psnr=statistics.mean(d_psnr),
                         mean_delta_ssim=statistics.mean(d_ssim),
                         N_psnr=statistics.mean(abs(v) for v in d_psnr),
                         N_ssim=statistics.mean(abs(v) for v in d_ssim))
            for metric, values in (('psnr', d_psnr), ('ssim', d_ssim)):
                noise = noise_groups[group][metric]
                if noise['status'] != 'ok':
                    block[metric] = dict(
                        mean_delta=statistics.mean(values),
                        status='not_testable_no_frozen_scale',
                        verdict='not_testable',
                        note='R1/B1 repeat has n < 2 for this group; no scale exists')
                    continue
                threshold = noise['threshold_2s']
                block[metric] = dict(
                    status='ok',
                    mean_delta=statistics.mean(values),
                    noise_D=noise['D'], noise_sd=noise['sd'], noise_se=noise['se'],
                    noise_s=noise['s'], threshold_2s=threshold,
                    N_mean_abs_delta=statistics.mean(abs(v) for v in values),
                    verdict=_classify(statistics.mean(values), threshold))
                block[metric]['rows'] = [
                    dict(image_md5=p['image_md5'], source_time=p['source_time'],
                         source_progress_sec=p['source_progress_sec'], d=v)
                    for p, v in zip(pairs, values)]
            groups[group] = block
        comparisons[cid] = dict(label=label, candidate=cand_name.upper(),
                                reference=ref_name.upper(), groups=groups)

    # The user explicitly asked B1 fixed-40 +1.91 dB to be registered as a real
    # benefit under this round's empirical rule.  Keep the label attached to the
    # computed verdict so it cannot drift; scope it to this one comparison.
    fixed40 = comparisons['b1_minus_s4']['groups']['fixed40']
    if fixed40['mean_delta_psnr'] > 0 and \
            fixed40['psnr']['verdict'] == 'above_noise_improved':
        comparisons['b1_minus_s4']['fixed40_user_label'] = dict(
            label='benefit_established',
            scope='B1 - S4 fixed-40 PSNR only; this round empirical gate',
            mean_delta_psnr=fixed40['mean_delta_psnr'],
            threshold_2s=fixed40['psnr']['threshold_2s'],
            note='not a claim about P1 overall, the tail segment or speed')

    comparison_payload = dict(
        schema='gs-b4-register-v1',
        generated_utc=noise_payload['generated_utc'],
        scale_source='output/s6/gs_budget_b4/noise/b4_noise_gate.json (R1/B1 repeat)',
        scale_rule=noise_payload['scale_rule'],
        note='a candidate never sets its own s; N is descriptor only',
        comparisons=comparisons,
    )
    _write_json(out_dir / 'b4_registered_comparisons.json', comparison_payload)

    flat = []
    for cid, comp in comparisons.items():
        for group, block in comp['groups'].items():
            for metric in ('psnr', 'ssim'):
                m = block.get(metric) or {}
                flat.append(dict(
                    comparison=cid, set_or_segment=group, metric=metric, n=block['n'],
                    status=block.get('status'), mean_delta=m.get('mean_delta'),
                    D=m.get('noise_D'), sample_sd=m.get('noise_sd'),
                    se=m.get('noise_se'), s=m.get('noise_s'),
                    threshold_2s=m.get('threshold_2s'),
                    N=m.get('N_mean_abs_delta'), verdict=m.get('verdict')))
    with open(out_dir / 'b4_registered_comparisons.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(flat[0].keys()))
        writer.writeheader()
        writer.writerows(flat)

    readable = dict(
        schema='gs-b4-noise-summary-v1',
        generated_utc=noise_payload['generated_utc'],
        scale=dict(pair='R1-B1', rule=noise_payload['scale_rule'],
                   fixed40=dict(psnr={k: noise_groups['fixed40']['psnr'][k]
                                      for k in ('n', 'D', 'sd', 'se', 's',
                                                'threshold_2s', 'N_mean_abs_delta')},
                               ssim={k: noise_groups['fixed40']['ssim'][k]
                                     for k in ('n', 'D', 'sd', 'se', 's',
                                               'threshold_2s', 'N_mean_abs_delta')}),
                   last_train_98=dict(
                       psnr={k: noise_groups['last_train_98']['psnr'][k]
                             for k in ('n', 'D', 'sd', 'se', 's',
                                       'threshold_2s', 'N_mean_abs_delta')},
                       ssim={k: noise_groups['last_train_98']['ssim'][k]
                             for k in ('n', 'D', 'sd', 'se', 's',
                                       'threshold_2s', 'N_mean_abs_delta')})),
        fixed40_b1_vs_s4=dict(
            psnr={k: v for k, v in comparisons['b1_minus_s4']['groups']['fixed40']['psnr'].items()
                  if k != 'rows'},
            ssim={k: v for k, v in comparisons['b1_minus_s4']['groups']['fixed40']['ssim'].items()
                  if k != 'rows'},
            user_label=comparisons['b1_minus_s4'].get('fixed40_user_label')),
        comparisons={cid: {
            group: {metric: dict(mean_delta=(block.get(metric) or {}).get('mean_delta'),
                                 threshold_2s=(block.get(metric) or {}).get('threshold_2s'),
                                 s=(block.get(metric) or {}).get('noise_s'),
                                 verdict=(block.get(metric) or {}).get('verdict', 'not_testable'),
                                 status=(block.get(metric) or {}).get('status'))
                    for metric in ('psnr', 'ssim')}
            for group, block in comp['groups'].items()}
            for cid, comp in comparisons.items()},
        counts=dict(
            comparisons=len(comparisons),
            groups=len(b1_groups),
            noise_rows=len(noise_rows),
            pair_rows=sum(len(block[m].get('rows', []))
                          for block in noise_groups.values()
                          for m in ('psnr', 'ssim'))),
    )
    _write_json(summary_path, readable)
    print(json.dumps(readable, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
