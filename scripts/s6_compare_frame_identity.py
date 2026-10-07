"""T-S6-R3-Q0 frame-identity cross-run comparison (plan.md 12.8.9 + 12.8.10 W-2).

Reads two or more ``frame_identity_probe.jsonl`` files produced by
``train_slam.py --frame_identity_probe_path`` and measures, for each candidate
identity key, whether the same physical frame receives the same key across runs.
Physical identity is established independently by the raw image MD5 recorded by
the probe.

Schemes:
  sensor  = raw lidar_cloud_ts (LiDAR binding proxy; NOT the RGB source stamp)
  header  = raw header_ts (RGB header stamp)
  uid     = ingestion uid counter

W-2 correction (review P1): the three statistics are reported SEPARATELY and the
word "exact" is only used for unrounded raw values:
  * raw_exact_equal            -- float/int equality of unrounded values
  * quantized_equal_{q}        -- equality after explicit fixed-point quantization
  * raw_tolerance_within_{t}   -- |raw_a - raw_b| <= t
Coverage is also reported over ALL reference frames (not only frames present in
both runs): exact-key coverage and nearest-key coverage (<=100 ms, with
ambiguity/missing/wrong-physical counts).

Run:
  python scripts/s6_compare_frame_identity.py \
      --probe docs/stage6/s6_r3q0_run001_raw_results/frame_identity_probe.jsonl \
      --probe docs/stage6/s6_r3q0_run002_raw_results/frame_identity_probe.jsonl \
      --labels live_run001 live_run002 \
      --out docs/stage6/s6_r3q0_frame_identity/live_pair.json
"""

import argparse
import bisect
import hashlib
import json
import math
import os
import sys

SCHEMES = ('sensor', 'header', 'uid')
TS_QUANTIZATIONS = (0.001, 0.01, 0.05)
TS_TOLERANCES = (0.0, 1e-6, 1e-3, 1e-2, 5e-2)
NEAREST_MAX_DELTA = 0.1
QUANT_LABELS = {0.001: '1ms', 0.01: '10ms', 0.05: '50ms'}


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def _stats(values):
    if not values:
        return {'n': 0}
    vals = sorted(float(v) for v in values)
    mean = sum(vals) / len(vals)
    return {
        'n': len(vals),
        'min': vals[0],
        'p10': _quantile(vals, 0.10),
        'median': _quantile(vals, 0.50),
        'p90': _quantile(vals, 0.90),
        'max': vals[-1],
        'mean': mean,
    }


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load_probe(path):
    frames = []
    drops = []
    flushes = []
    events = []
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            event = rec.get('event')
            events.append(event)
            if event == 'frame':
                frames.append(rec)
            elif event == 'drop':
                drops.append(rec)
            elif event == 'flush':
                flushes.append(rec)
    return {'frames': frames, 'drops': drops, 'flushes': flushes, 'events': events}


def raw_key(rec, scheme):
    """Unrounded key value (float for timestamps, int for uid). None if missing."""
    if scheme == 'sensor':
        v = rec.get('lidar_cloud_ts')
        if v is None or not math.isfinite(float(v)):
            return None
        return float(v)
    if scheme == 'header':
        v = rec.get('header_ts')
        if v is None or not math.isfinite(float(v)):
            return None
        return float(v)
    if scheme == 'uid':
        return int(rec['uid'])
    raise ValueError(scheme)


def quantize(value, q):
    return math.floor(float(value) / q + 0.5) * q


def _collision_stats(frames, key_fn):
    key_counts = {}
    key_md5 = {}
    missing = 0
    keys_with_multi_md5 = 0
    for fr in frames:
        k = key_fn(fr)
        if k is None:
            missing += 1
            continue
        key_counts[k] = key_counts.get(k, 0) + 1
        key_md5.setdefault(k, set()).add(str(fr['image_md5']))
    for s in key_md5.values():
        if len(s) > 1:
            keys_with_multi_md5 += 1
    collision_keys = sorted(k for k, c in key_counts.items() if c > 1)
    return {
        'n_keys': len(key_counts),
        'n_missing_keys': missing,
        'n_collision_keys': len(collision_keys),
        'max_multiplicity': max(key_counts.values()) if key_counts else 0,
        'n_keys_with_multiple_md5': keys_with_multi_md5,
        'collision_examples': collision_keys[:5],
    }


def run_summary(probe):
    frames = probe['frames']
    drops_by_reason = {}
    for d in probe['drops']:
        r = str(d.get('reason', 'unknown'))
        drops_by_reason[r] = drops_by_reason.get(r, 0) + 1
    split_counts = {}
    for fr in frames:
        s = str(fr.get('split', ''))
        split_counts[s] = split_counts.get(s, 0) + 1
    flushed_frames = sum(int(f.get('count', 0)) for f in probe['flushes'])
    uids = [int(fr['uid']) for fr in frames]
    md5s = [str(fr['image_md5']) for fr in frames]
    summary = {
        'n_frames': len(frames),
        'split_counts': split_counts,
        'n_drops': drops_by_reason,
        'n_flushed_frames': flushed_frames,
        'uid_min': min(uids) if uids else None,
        'uid_max': max(uids) if uids else None,
        'uid_strictly_increasing': all(b > a for a, b in zip(uids, uids[1:])),
        'n_unique_image_md5': len(set(md5s)),
        'schemes': {},
    }
    for scheme in SCHEMES:
        scheme_res = {'raw': _collision_stats(
            frames, lambda fr, s=scheme: raw_key(fr, s))}
        if scheme in ('sensor', 'header'):
            scheme_res['quantized'] = {}
            for q in TS_QUANTIZATIONS:
                scheme_res['quantized'][QUANT_LABELS[q]] = _collision_stats(
                    frames, lambda fr, s=scheme, qq=q: (
                        None if raw_key(fr, s) is None else quantize(raw_key(fr, s), qq)))
        summary['schemes'][scheme] = scheme_res
    return summary


def _md5_to_frame(frames):
    out = {}
    for fr in frames:
        md5 = str(fr['image_md5'])
        out.setdefault(md5, []).append(fr)
    return out


def _comparable_pairs(matched, ref_md5, oth_md5, scheme):
    pairs = []
    for md5 in matched:
        ra = ref_md5[md5]
        rb = oth_md5[md5]
        if len(ra) != 1 or len(rb) != 1:
            continue
        ka = raw_key(ra[0], scheme)
        kb = raw_key(rb[0], scheme)
        if ka is None or kb is None:
            continue
        pairs.append((md5, ra[0], rb[0], ka, kb))
    return pairs


def _nearest_match_all_reference(ref_frames, oth_frames, matched, ref_md5, oth_md5,
                                 scheme, max_delta=NEAREST_MAX_DELTA):
    """Nearest-key matching evaluated over ALL reference frames (W-2).

    A reference frame is a hit when the nearest other-run key within max_delta
    belongs to a frame with the same image MD5. Frames with no key, no frame
    within max_delta, duplicate best keys or a second candidate also within
    max_delta are counted as missing/ambiguous rather than hits.
    """
    other_pairs = []
    for fr in oth_frames:
        k = raw_key(fr, scheme)
        if k is not None:
            other_pairs.append((k, fr))
    other_pairs.sort(key=lambda kv: kv[0])
    keys = [k for k, _ in other_pairs]
    key_count = {}
    key_first = {}
    for k, fr in other_pairs:
        key_count[k] = key_count.get(k, 0) + 1
        key_first.setdefault(k, fr)
    md5_ok = {m: str(ref_md5[m][0]['image_md5']) for m in matched
              if len(ref_md5[m]) == 1 and len(oth_md5[m]) == 1}

    n_all = len(ref_frames)
    n_keyed = 0
    n_hit = 0
    n_no_frame = 0
    n_ambiguous = 0
    n_wrong_physical = 0
    deltas = []
    for fr in ref_frames:
        ka = raw_key(fr, scheme)
        if ka is None:
            continue
        n_keyed += 1
        idx = bisect.bisect_left(keys, ka)
        candidates = []
        if idx < len(keys):
            candidates.append(keys[idx])
        if idx > 0:
            candidates.append(keys[idx - 1])
        if not candidates:
            n_no_frame += 1
            continue
        best = min(candidates, key=lambda v: abs(v - ka))
        second = max(candidates, key=lambda v: abs(v - ka)) \
            if len(candidates) > 1 else None
        if abs(best - ka) > max_delta:
            n_no_frame += 1
            continue
        deltas.append(abs(best - ka))
        if key_count.get(best, 0) > 1 or (second is not None
                                          and abs(second - ka) <= max_delta):
            n_ambiguous += 1
            continue
        if str(key_first[best]['image_md5']) == str(fr['image_md5']):
            n_hit += 1
        else:
            n_wrong_physical += 1
    return {
        'scheme': scheme,
        'max_delta_sec': max_delta,
        'n_all_reference_frames': n_all,
        'n_reference_frames_with_key': n_keyed,
        'n_hit_same_physical': n_hit,
        'coverage_of_all_reference_frames': (n_hit / n_all) if n_all else None,
        'precision_among_keyed': (n_hit / n_keyed) if n_keyed else None,
        'n_no_frame_within_max_delta': n_no_frame,
        'n_ambiguous': n_ambiguous,
        'n_wrong_physical': n_wrong_physical,
        'abs_delta_of_hits_sec': _stats(deltas),
    }


def pair_split_metrics(ref_frames, oth_frames, scheme='header'):
    ref_md5 = _md5_to_frame(ref_frames)
    oth_md5 = _md5_to_frame(oth_frames)
    ref_set = set(ref_md5)
    oth_set = set(oth_md5)
    matched = sorted(ref_set & oth_set)
    union = ref_set | oth_set
    near = (_nearest_match_all_reference(ref_frames, oth_frames, matched,
                                         ref_md5, oth_md5, scheme)
            if matched else {})
    uid_deltas = []
    for md5 in matched:
        ra = ref_md5[md5]
        rb = oth_md5[md5]
        if len(ra) == 1 and len(rb) == 1:
            uid_deltas.append(int(rb[0]['uid']) - int(ra[0]['uid']))
    return {
        'n_reference_frames': len(ref_frames),
        'n_other_frames': len(oth_frames),
        'n_matched_md5': len(matched),
        'n_only_reference': len(ref_set - oth_set),
        'n_only_other': len(oth_set - ref_set),
        'coverage_of_reference': (len(matched) / len(ref_set)) if ref_set else None,
        'coverage_of_other': (len(matched) / len(oth_set)) if oth_set else None,
        'jaccard': (len(matched) / len(union)) if union else None,
        'header_nearest_100ms_coverage_all_reference':
            near.get('coverage_of_all_reference_frames'),
        'header_nearest_100ms_precision_among_keyed':
            near.get('precision_among_keyed'),
        'uid_delta': _stats(uid_deltas),
    }


def pairwise(reference, other, ref_label, other_label):
    ref_frames = reference['frames']
    oth_frames = other['frames']
    ref_md5 = _md5_to_frame(ref_frames)
    oth_md5 = _md5_to_frame(oth_frames)
    ref_set = set(ref_md5)
    oth_set = set(oth_md5)
    matched = sorted(ref_set & oth_set)
    only_ref = sorted(ref_set - oth_set)
    only_other = sorted(oth_set - ref_set)
    union = ref_set | oth_set
    result = {
        'reference': ref_label,
        'other': other_label,
        'n_ref_frames': len(ref_frames),
        'n_other_frames': len(oth_frames),
        'n_ref_unique_md5': len(ref_set),
        'n_other_unique_md5': len(oth_set),
        'n_matched_md5': len(matched),
        'n_only_reference': len(only_ref),
        'n_only_other': len(only_other),
        'physical_frame_jaccard': (len(matched) / len(union)) if union else None,
        'physical_frame_coverage_of_reference': (len(matched) / len(ref_set)) if ref_set else None,
        'physical_frame_coverage_of_other': (len(matched) / len(oth_set)) if oth_set else None,
        'schemes': {},
    }
    pose_deltas = []
    split_disagreements = 0
    comparable_split = 0
    for md5 in matched:
        ra = ref_md5[md5]
        rb = oth_md5[md5]
        if len(ra) == 1 and len(rb) == 1:
            pa = ra[0].get('pose_t')
            pb = rb[0].get('pose_t')
            if pa and pb and len(pa) == 3 and len(pb) == 3:
                pose_deltas.append(math.sqrt(sum(
                    (float(x) - float(y)) ** 2 for x, y in zip(pa, pb))))
            comparable_split += 1
            split_disagreements += int(ra[0].get('split') != rb[0].get('split'))
    result['pose_translation_delta_m'] = _stats(pose_deltas)
    result['n_split_disagreement_among_matched'] = split_disagreements
    result['n_split_comparable_among_matched'] = comparable_split

    for scheme in SCHEMES:
        pairs = _comparable_pairs(matched, ref_md5, oth_md5, scheme)
        n_comp = len(pairs)
        raw_exact = sum(1 for _, _, _, ka, kb in pairs if ka == kb)
        scheme_res = {
            'n_comparable_matched_frames': n_comp,
            'raw_exact_equal': {
                'n': raw_exact,
                'fraction_of_comparable': (raw_exact / n_comp) if n_comp else None,
            },
        }
        if scheme in ('sensor', 'header'):
            quant = {}
            for q in TS_QUANTIZATIONS:
                ok = sum(1 for _, _, _, ka, kb in pairs
                         if quantize(ka, q) == quantize(kb, q))
                quant[QUANT_LABELS[q]] = {
                    'n': ok,
                    'fraction_of_comparable': (ok / n_comp) if n_comp else None,
                    'quantization': f'{QUANT_LABELS[q]} fixed-point '
                                    f'(floor(v/{q} + 0.5)*{q})',
                }
            scheme_res['quantized_equal'] = quant
            tol = {}
            deltas = [abs(ka - kb) for _, _, _, ka, kb in pairs]
            for t in TS_TOLERANCES:
                ok = sum(1 for d in deltas if d <= t)
                label = 'exact' if t == 0.0 else f'{t:g}s'
                tol[label] = {  # noqa: E501
                    'n': ok,
                    'fraction_of_comparable': (ok / n_comp) if n_comp else None,
                }
            scheme_res['raw_tolerance_within'] = tol
            scheme_res['abs_raw_key_delta_sec'] = _stats(deltas)
        else:
            uid_deltas = [int(kb) - int(ka) for _, _, _, ka, kb in pairs]
            scheme_res['uid_delta'] = _stats(uid_deltas)
            abs_delta = [abs(v) for v in uid_deltas]
            scheme_res['uid_abs_delta_within'] = {
                str(t): {
                    'n': sum(1 for d in abs_delta if d <= t),
                    'fraction_of_comparable':
                        (sum(1 for d in abs_delta if d <= t) / n_comp) if n_comp else None,
                } for t in (0, 1, 2, 5, 10)
            }
        if scheme in ('sensor', 'header'):
            scheme_res['nearest_match_100ms'] = _nearest_match_all_reference(
                ref_frames, oth_frames, matched, ref_md5, oth_md5, scheme)
        else:
            other_uid = {int(fr['uid']): fr for fr in oth_frames}
            hit = 0
            for fr in ref_frames:
                cand = other_uid.get(int(fr['uid']))
                if cand is not None and str(cand['image_md5']) == str(fr['image_md5']):
                    hit += 1
            scheme_res['exact_uid_coverage_of_all_reference_frames'] = {
                'n_hit_same_physical': hit,
                'fraction_of_all_reference_frames':
                    (hit / len(ref_frames)) if ref_frames else None,
            }
        result['schemes'][scheme] = scheme_res
    result['all_frames'] = pair_split_metrics(ref_frames, oth_frames)
    result['test_frames'] = pair_split_metrics(
        [fr for fr in ref_frames if fr.get('split') == 'test'],
        [fr for fr in oth_frames if fr.get('split') == 'test'])
    return result


def compare(probes, labels):
    loaded = [load_probe(p) for p in probes]
    out = {'runs': {}, 'per_run': {}, 'pairwise': []}
    for label, path, probe in zip(labels, probes, loaded):
        out['runs'][label] = {
            'path': path,
            'sha256': _sha256(path),
            'n_lines': len(probe['events']),
        }
        out['per_run'][label] = run_summary(probe)
    for i in range(1, len(loaded)):
        out['pairwise'].append(
            pairwise(loaded[0], loaded[i], labels[0], labels[i]))
    return out


def print_summary(result):
    for label, s in result['per_run'].items():
        print(f"== run {label}: frames={s['n_frames']} splits={s['split_counts']} "
              f"drops={s['n_drops']} flushed={s['n_flushed_frames']}")
        for scheme, ss in s['schemes'].items():
            raw = ss['raw']
            print(f"   {scheme:6s} raw keys={raw['n_keys']} missing={raw['n_missing_keys']} "
                  f"collisions={raw['n_collision_keys']} "
                  f"keys_with_multiple_md5={raw['n_keys_with_multiple_md5']}")
            for qlabel, qs in ss.get('quantized', {}).items():
                print(f"          quantized[{qlabel}] collisions={qs['n_collision_keys']} "
                      f"missing={qs['n_missing_keys']}")
    for p in result['pairwise']:
        jac = p['physical_frame_jaccard']
        cov = p['physical_frame_coverage_of_reference']
        jac_s = f"{jac:.3f}" if jac is not None else 'n/a'
        cov_s = f"{cov:.3f}" if cov is not None else 'n/a'
        pose = p.get('pose_translation_delta_m', {})
        print(f"== pair {p['reference']} -> {p['other']}: "
              f"matched_md5={p['n_matched_md5']} jaccard={jac_s} coverage_ref={cov_s} "
              f"split_disagreements="
              f"{p.get('n_split_disagreement_among_matched')}/"
              f"{p.get('n_split_comparable_among_matched')} "
              f"pose_delta_median_m={pose.get('median')}")
        tf = p.get('test_frames', {})
        print(f"   test-only: ref={tf.get('n_reference_frames')} "
              f"matched={tf.get('n_matched_md5')} "
              f"coverage_ref={tf.get('coverage_of_reference')} "
              f"header_nearest100ms_cov="
              f"{tf.get('header_nearest_100ms_coverage_all_reference')} "
              f"duid_median={tf.get('uid_delta', {}).get('median')}")
        for scheme, ss in p['schemes'].items():
            raw = ss['raw_exact_equal']
            raw_s = f"{raw['fraction_of_comparable']:.4f}" \
                if raw['fraction_of_comparable'] is not None else 'n/a'
            print(f"   {scheme:6s} raw_exact={raw['n']}/"
                  f"{ss['n_comparable_matched_frames']} ({raw_s})")
            if scheme in ('sensor', 'header'):
                q = ss['quantized_equal']
                qs = ' '.join(f"{k}={v['fraction_of_comparable']:.4f}"
                              for k, v in q.items())
                tol = ss['raw_tolerance_within']
                ts = ' '.join(f"{k}={v['fraction_of_comparable']:.4f}"
                              for k, v in tol.items())
                st = ss['abs_raw_key_delta_sec']
                nm = ss['nearest_match_100ms']
                print(f"          quantized: {qs}")
                print(f"          raw_tolerance: {ts} | |d| median={st.get('median')} "
                      f"p90={st.get('p90')} max={st.get('max')}")
                print(f"          nearest<=100ms: coverage_all_ref="
                      f"{nm['coverage_of_all_reference_frames']} "
                      f"precision_keyed={nm['precision_among_keyed']} "
                      f"no_frame={nm['n_no_frame_within_max_delta']} "
                      f"ambiguous={nm['n_ambiguous']} wrong={nm['n_wrong_physical']}")
            else:
                st = ss['uid_delta']
                cov = ss['exact_uid_coverage_of_all_reference_frames']
                print(f"          uid_delta median={st.get('median')} "
                      f"min={st.get('min')} max={st.get('max')} | exact_uid "
                      f"coverage_all_ref={cov['fraction_of_all_reference_frames']}")


def _selftest():
    import tempfile

    def rec(uid, md5, ts, header, lidar):
        return {'event': 'frame', 'uid': uid, 'split': 'train' if uid % 2 else 'test',
                'ts': ts, 'header_ts': header, 'odom_header_ts': header,
                'recv_ts': header, 'lidar_cloud_ts': lidar, 'image_md5': md5}

    with tempfile.TemporaryDirectory() as tmp:
        a = os.path.join(tmp, 'a.jsonl')
        b = os.path.join(tmp, 'b.jsonl')
        with open(a, 'w') as f:
            f.write(json.dumps({'event': 'start'}) + '\n')
            f.write(json.dumps(rec(0, 'm0', 0.001, 10.5, 10.5)) + '\n')
            f.write(json.dumps(rec(1, 'm1', 0.051, 10.6, 10.6)) + '\n')
            f.write(json.dumps(rec(2, 'm2', 0.101, 10.7, 10.7)) + '\n')
            f.write(json.dumps({'event': 'end'}) + '\n')
        with open(b, 'w') as f:
            f.write(json.dumps({'event': 'start'}) + '\n')
            f.write(json.dumps(rec(0, 'm0', 0.001, 10.5000001, 10.5)) + '\n')
            f.write(json.dumps(rec(2, 'm2', 0.101, 10.7, 10.7)) + '\n')
            f.write(json.dumps(rec(3, 'm3', 0.151, 10.8, 10.8)) + '\n')
            f.write(json.dumps({'event': 'end'}) + '\n')
        res = compare([a, b], ['a', 'b'])
        pair = res['pairwise'][0]
        assert pair['n_matched_md5'] == 2, pair
        header = pair['schemes']['header']
        assert header['raw_exact_equal']['n'] == 1, header  # 10.6 exact, 10.5 differs by 1e-7
        assert abs(header['quantized_equal']['1ms']['fraction_of_comparable'] - 1.0) < 1e-9
        assert header['raw_tolerance_within']['1e-06s']['n'] == 2, header
        nm = header['nearest_match_100ms']
        assert nm['n_hit_same_physical'] == 2, nm
        # m1 (10.6) sits exactly between the two other-run keys -> ambiguous
        assert abs(nm['coverage_of_all_reference_frames'] - 2.0 / 3.0) < 1e-9, nm
        assert nm['n_ambiguous'] == 1, nm
        uid = pair['schemes']['uid']
        assert uid['raw_exact_equal']['n'] == 2, uid
        assert res['per_run']['b']['schemes']['uid']['raw']['n_keys'] == 3
        assert res['per_run']['a']['schemes']['header']['raw']['n_collision_keys'] == 0
        print('selftest OK')
        return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--probe', action='append', default=[], required=False,
                    help='Path to a frame_identity_probe.jsonl (repeat for each run).')
    ap.add_argument('--labels', nargs='*', default=None,
                    help='Labels for the probes (default: run1, run2, ...).')
    ap.add_argument('--out', default='',
                    help='Write the comparison JSON to this path.')
    ap.add_argument('--selftest', action='store_true', default=False,
                    help='Run an in-memory synthetic consistency check and exit.')
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()
    if len(args.probe) < 2:
        ap.error('at least two --probe files are required (or use --selftest)')
    for p in args.probe:
        if not os.path.exists(p):
            ap.error(f'probe not found: {p}')
    labels = args.labels or [f'run{i + 1}' for i in range(len(args.probe))]
    if len(labels) != len(args.probe):
        ap.error('--labels count must match --probe count')
    result = compare(args.probe, labels)
    print_summary(result)
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, sort_keys=True)
        print(f'wrote {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
