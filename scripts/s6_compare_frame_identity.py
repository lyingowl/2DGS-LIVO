"""T-S6-R3-Q0 frame-identity cross-run comparison (plan.md section 12.8.9).

Reads two or more ``frame_identity_probe.jsonl`` files produced by
``train_slam.py --frame_identity_probe_path`` and measures, for each of the
three candidate identity keys, whether the same physical frame receives the
same key across runs.  Physical identity is established independently of the
keys by the raw image MD5 recorded by the probe.

Schemes:
  sensor  key = round(lidar_cloud_ts, 3)  (LiDAR sensor/republish timestamp)
  header  key = round(header_ts, 3)       (RGB header stamp)
  uid     key = ingestion uid             (camera ingestion counter)

Run:
  python scripts/s6_compare_frame_identity.py \
      --probe docs/stage6/s6_r3q0_run001_raw_results/frame_identity_probe.jsonl \
      --probe docs/stage6/s6_r3q0_run002_raw_results/frame_identity_probe.jsonl \
      --labels run001 run002 \
      --out docs/stage6/s6_r3q0_frame_identity_comparison.json
"""

import argparse
import hashlib
import json
import math
import os
import sys

SCHEMES = ('sensor', 'header', 'uid')
TS_TOLERANCES = (0.0, 1e-6, 1e-3, 1e-2, 5e-2)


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


def _key(rec, scheme):
    if scheme == 'sensor':
        v = rec.get('lidar_cloud_ts')
        if v is None or not math.isfinite(float(v)):
            return None
        return round(float(v), 3)
    if scheme == 'header':
        v = rec.get('header_ts')
        if v is None or not math.isfinite(float(v)):
            return None
        return round(float(v), 3)
    if scheme == 'uid':
        return int(rec['uid'])
    raise ValueError(scheme)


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
        key_counts = {}
        missing = 0
        key_to_md5 = {}
        collision_keys = []
        for fr in frames:
            k = _key(fr, scheme)
            if k is None:
                missing += 1
                continue
            key_counts[k] = key_counts.get(k, 0) + 1
            key_to_md5.setdefault(k, set()).add(str(fr['image_md5']))
        for k, c in key_counts.items():
            if c > 1:
                collision_keys.append(k)
        multi_md5_keys = [k for k, s in key_to_md5.items() if len(s) > 1]
        summary['schemes'][scheme] = {
            'n_keys': len(key_counts),
            'n_missing_keys': missing,
            'n_collision_keys': len(collision_keys),
            'max_multiplicity': max(key_counts.values()) if key_counts else 0,
            'n_keys_with_multiple_md5': len(multi_md5_keys),
            'collision_examples': sorted(collision_keys)[:5],
        }
    return summary


def _md5_to_frame(frames):
    out = {}
    for fr in frames:
        md5 = str(fr['image_md5'])
        out.setdefault(md5, []).append(fr)
    return out


def _nearest_key_match(ref_frames, oth_frames, matched, ref_md5, oth_md5, scheme,
                       max_delta=0.1):
    import bisect
    other_keys = []
    key_to_frame = {}
    for fr in oth_frames:
        k = _key(fr, scheme)
        if k is None:
            continue
        other_keys.append(k)
        key_to_frame.setdefault(k, fr)
    other_keys.sort()
    n_ref = 0
    n_hit = 0
    n_no_frame = 0
    deltas = []
    for md5 in matched:
        ra = ref_md5[md5]
        if len(ra) != 1:
            continue
        ka = _key(ra[0], scheme)
        if ka is None:
            continue
        n_ref += 1
        idx = bisect.bisect_left(other_keys, ka)
        candidates = []
        if idx < len(other_keys):
            candidates.append(other_keys[idx])
        if idx > 0:
            candidates.append(other_keys[idx - 1])
        if not candidates:
            n_no_frame += 1
            continue
        best = min(candidates, key=lambda v: abs(v - ka))
        if abs(best - ka) > max_delta:
            n_no_frame += 1
            continue
        deltas.append(abs(best - ka))
        n_hit += int(str(key_to_frame[best]['image_md5']) == md5)
    return {
        'n_reference_frames': n_ref,
        'n_matched_physical': n_hit,
        'match_fraction': (n_hit / n_ref) if n_ref else None,
        'n_no_frame_within_max_delta': n_no_frame,
        'max_delta_sec': max_delta,
        'abs_delta_of_matches_sec': _stats(deltas),
    }


def _bucket_consistency(ref_frames, oth_frames, matched, ref_md5, oth_md5, scheme,
                        quantizations=(0.001, 0.01, 0.05, 0.1, 0.25)):
    def bucket(v, q):
        return int(math.floor(float(v) / q + 0.5)) * q

    out = {}
    for q in quantizations:
        same = 0
        comparable = 0
        for md5 in matched:
            ra = ref_md5[md5]
            rb = oth_md5[md5]
            if len(ra) != 1 or len(rb) != 1:
                continue
            ka = _key(ra[0], scheme)
            kb = _key(rb[0], scheme)
            if ka is None or kb is None:
                continue
            comparable += 1
            if bucket(ka, q) == bucket(kb, q):
                same += 1
        def collides(frames):
            seen = {}
            for fr in frames:
                k = _key(fr, scheme)
                if k is None:
                    continue
                b = bucket(k, q)
                seen.setdefault(b, set()).add(str(fr['image_md5']))
            return sum(1 for s in seen.values() if len(s) > 1)
        out[str(q)] = {
            'same_bucket_fraction_matched': (same / comparable) if comparable else None,
            'n_comparable': comparable,
            'reference_bucket_collisions': collides(ref_frames),
            'other_bucket_collisions': collides(oth_frames),
        }
    return out


def pair_split_metrics(ref_frames, oth_frames, scheme='header'):
    ref_md5 = _md5_to_frame(ref_frames)
    oth_md5 = _md5_to_frame(oth_frames)
    ref_set = set(ref_md5)
    oth_set = set(oth_md5)
    matched = sorted(ref_set & oth_set)
    union = ref_set | oth_set
    near = (_nearest_key_match(ref_frames, oth_frames, matched, ref_md5, oth_md5,
                               scheme)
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
        'header_nearest_100ms_match_fraction': near.get('match_fraction'),
        'header_nearest_100ms_n_reference': near.get('n_reference_frames'),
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
    for md5 in matched:
        ra = ref_md5[md5]
        rb = oth_md5[md5]
        if len(ra) == 1 and len(rb) == 1:
            pa = ra[0].get('pose_t')
            pb = rb[0].get('pose_t')
            if pa and pb and len(pa) == 3 and len(pb) == 3:
                pose_deltas.append(math.sqrt(sum(
                    (float(x) - float(y)) ** 2 for x, y in zip(pa, pb))))
    result['pose_translation_delta_m'] = _stats(pose_deltas)

    for scheme in SCHEMES:
        exact_equal = 0
        comparable = 0
        ts_deltas = []
        uid_deltas = []
        key_missing = 0
        for md5 in matched:
            ra = ref_md5[md5]
            rb = oth_md5[md5]
            if len(ra) != 1 or len(rb) != 1:
                continue
            ka = _key(ra[0], scheme)
            kb = _key(rb[0], scheme)
            if ka is None or kb is None:
                key_missing += 1
                continue
            comparable += 1
            if ka == kb:
                exact_equal += 1
            if scheme in ('sensor', 'header'):
                ts_deltas.append(abs(float(ka) - float(kb)))
            elif scheme == 'uid':
                uid_deltas.append(int(kb) - int(ka))
        scheme_res = {
            'n_comparable_matched_frames': comparable,
            'n_exact_key_equal': exact_equal,
            'exact_key_equal_fraction': (exact_equal / comparable) if comparable else None,
            'n_key_missing': key_missing,
        }
        if scheme in ('sensor', 'header'):
            tol_res = {}
            for tol in TS_TOLERANCES:
                n_ok = sum(1 for d in ts_deltas if d <= tol)
                tol_res[str(tol)] = {
                    'n_within': n_ok,
                    'fraction': (n_ok / comparable) if comparable else None,
                }
            scheme_res['tolerance_within'] = tol_res
            scheme_res['abs_key_delta_sec'] = _stats(ts_deltas)
        else:
            scheme_res['uid_delta'] = _stats(uid_deltas)
            abs_delta = [abs(v) for v in uid_deltas]
            for tol in (0, 1, 2, 5, 10):
                n_ok = sum(1 for d in abs_delta if d <= tol)
                scheme_res.setdefault('uid_abs_delta_within', {})[str(tol)] = {
                    'n_within': n_ok,
                    'fraction': (n_ok / comparable) if comparable else None,
                }
        if scheme in ('sensor', 'header'):
            scheme_res['nearest_stamp_match_100ms'] = _nearest_key_match(
                ref_frames, oth_frames, matched, ref_md5, oth_md5, scheme)
            scheme_res['bucket_consistency'] = _bucket_consistency(
                ref_frames, oth_frames, matched, ref_md5, oth_md5, scheme)
        result['schemes'][scheme] = scheme_res
    result['all_frames'] = pair_split_metrics(ref_frames, oth_frames)
    result['test_frames'] = pair_split_metrics(
        [fr for fr in ref_frames if fr.get('split') == 'test'],
        [fr for fr in oth_frames if fr.get('split') == 'test'])
    return result


def compare(probes, labels):
    loaded = [load_probe(p) for p in probes]
    out = {
        'runs': {},
        'per_run': {},
        'pairwise': [],
    }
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
            print(f"   {scheme:6s} keys={ss['n_keys']} missing={ss['n_missing_keys']} "
                  f"collisions={ss['n_collision_keys']} "
                  f"keys_with_multiple_md5={ss['n_keys_with_multiple_md5']}")
    for p in result['pairwise']:
        jac = p['physical_frame_jaccard']
        cov = p['physical_frame_coverage_of_reference']
        jac_s = f"{jac:.3f}" if jac is not None else 'n/a'
        cov_s = f"{cov:.3f}" if cov is not None else 'n/a'
        pose = p.get('pose_translation_delta_m', {})
        print(f"== pair {p['reference']} -> {p['other']}: "
              f"matched_md5={p['n_matched_md5']} "
              f"jaccard={jac_s} coverage_ref={cov_s} "
              f"pose_delta_median_m={pose.get('median')}")
        tf = p.get('test_frames', {})
        print(f"   test-only: ref={tf.get('n_reference_frames')} "
              f"matched={tf.get('n_matched_md5')} "
              f"coverage_ref={tf.get('coverage_of_reference')} "
              f"header_nearest100ms_match={tf.get('header_nearest_100ms_match_fraction')} "
              f"duid_median={tf.get('uid_delta', {}).get('median')}")
        for scheme, ss in p['schemes'].items():
            frac = ss['exact_key_equal_fraction']
            frac_s = f"{frac:.4f}" if frac is not None else 'n/a'
            print(f"   {scheme:6s} exact_equal={ss['n_exact_key_equal']}/"
                  f"{ss['n_comparable_matched_frames']} ({frac_s})")
            if scheme in ('sensor', 'header'):
                st = ss['abs_key_delta_sec']
                nm = ss.get('nearest_stamp_match_100ms', {})
                bc = ss.get('bucket_consistency', {}).get('0.05', {})
                print(f"          |dts| median={st.get('median')} "
                      f"p90={st.get('p90')} max={st.get('max')} | "
                      f"nearest<=100ms md5-match={nm.get('match_fraction')} | "
                      f"50ms-bucket same={bc.get('same_bucket_fraction_matched')}")
            else:
                st = ss['uid_delta']
                print(f"          duid median={st.get('median')} "
                      f"min={st.get('min')} max={st.get('max')}")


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
            f.write(json.dumps(rec(0, 'm0', 0.001, 10.5, 10.5)) + '\n')
            f.write(json.dumps(rec(2, 'm2', 0.101, 10.7, 10.7)) + '\n')
            f.write(json.dumps(rec(3, 'm3', 0.151, 10.8, 10.8)) + '\n')
            f.write(json.dumps({'event': 'end'}) + '\n')
        res = compare([a, b], ['a', 'b'])
        pair = res['pairwise'][0]
        assert pair['n_matched_md5'] == 2, pair
        for scheme in SCHEMES:
            ss = pair['schemes'][scheme]
            assert ss['n_comparable_matched_frames'] == 2, ss
            assert ss['n_exact_key_equal'] == 2, (scheme, ss)
        assert res['per_run']['b']['schemes']['uid']['n_keys'] == 3
        assert res['per_run']['a']['schemes']['header']['n_collision_keys'] == 0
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
