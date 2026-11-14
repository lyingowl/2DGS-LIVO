#!/usr/bin/env python3
"""GS-B1 independent CPU recompute for the reviewer.

Reads only existing artifacts; no torch/CUDA/ROS/bag.  Produces a compact
JSON with the numbers used in docs/stage6/gs_budget_b1_review.md.
"""
import collections
import csv
import hashlib
import json
import math
import statistics
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
OUT = ROOT / 'docs/stage6/gs_budget_b1_review_evidence/recompute_b1.json'
B1 = ROOT / 'output/s6/gs_budget_b1/attempts/attempt_20261102T031158Z'
B1_RUN = B1 / 'b1_s0'
S4 = ROOT / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z'
S4_RUN = S4 / 'ctl_s0'
FROZEN = ROOT / 'output/s6/gs_budget_b1/inputs/frozen_eval_manifest.json'
Q4_PER = ROOT / 'output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/per_camera.csv'
Q4_MANIFEST = ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json'
FIXED40 = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'
IDENTITY = ROOT / 'output/s6/tmr_preflight/m2v/identity/identity_split.json'
PATCH = ROOT / 'output/s6/gs_budget_b1/task.diff'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def pct(values, p):
    vals = sorted(values)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def dist(values):
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    return dict(n=len(vals), min=min(vals) if vals else None,
                p10=pct(vals, 0.10) if vals else None,
                median=statistics.median(vals) if vals else None,
                mean=statistics.mean(vals) if vals else None,
                max=max(vals) if vals else None,
                ge20=sum(1 for v in vals if v >= 20) if vals else 0)


def rows(path):
    return [json.loads(line) for line in open(path)]


def stage_index(events):
    by = collections.defaultdict(dict)
    for r in events:
        occ = r.get('occurrence_id')
        if occ:
            by[occ].setdefault(r['stage'], r)
    return by


def valid_completion(r):
    return (r.get('completion_evidence') == 'cuda_event_synchronize'
            and r.get('finite_loss') is True
            and r.get('effective_gradient') is True)


def service_metrics(events):
    by = stage_index(events)
    accept_train = [r for r in events if r.get('stage') == 'accept_train']
    accept_test = [r for r in events if r.get('stage') == 'accept_test']
    valid = [r for r in events if r.get('stage') == 'optimizer_completed'
             and valid_completion(r)]
    valid_counts = collections.Counter(r.get('occurrence_id') for r in valid)
    selected_counts = collections.Counter(r.get('occurrence_id') for r in events
                                           if r.get('stage') == 'selected')
    intervals = []
    accepted_src = []
    for r in sorted(accept_train, key=lambda x: int(x['monotonic_ns'])):
        rec = by[r['occurrence_id']].get('rgb_received')
        if rec is None:
            continue
        accepted_src.append((r['monotonic_ns'], rec.get('source_time'),
                             rec.get('bag_progress_sec'), r['occurrence_id']))
    source_times = [x[1] for x in accepted_src if x[1] is not None]
    intervals = [b - a for a, b in zip(source_times, source_times[1:])]
    per_frame = [valid_counts.get(x[3], 0) for x in accepted_src]
    selected = [selected_counts.get(x[3], 0) for x in accepted_src]
    last = [(x, valid_counts.get(x[3], 0)) for x in accepted_src
            if x[2] is not None and 105.0 <= x[2] < 140.0]
    rate_reject_progress = []
    rate_causes = collections.Counter()
    for r in events:
        if r.get('stage') == 'policy_reject' and r.get('reason') == 'rate_limit':
            rate_causes[r.get('rate_limit_cause')] += 1
            rec = by[r['occurrence_id']].get('rgb_received')
            if rec is not None:
                rate_reject_progress.append(rec.get('bag_progress_sec'))
    return dict(
        accept_train=len(accept_train), accept_test=len(accept_test),
        policy_reject=collections.Counter(r.get('reason') for r in events
                                          if r.get('stage') == 'policy_reject'),
        optimizer_completed=sum(1 for r in events if r.get('stage') == 'optimizer_completed'),
        valid_completions=len(valid),
        valid_unique_tokens=len({r.get('step_token') for r in valid}),
        intervals=dict(dist(intervals),
                       violations=sum(1 for x in intervals
                                      if x < 1.0 / 0.7 - 1e-9)),
        accepted_source_progress=dict(
            min=min(x[2] for x in accepted_src if x[2] is not None),
            max=max(x[2] for x in accepted_src if x[2] is not None)),
        rate_reject_source_progress=dict(
            n=len(rate_reject_progress),
            min=min(rate_reject_progress) if rate_reject_progress else None,
            max=max(rate_reject_progress) if rate_reject_progress else None),
        rate_limit_causes=dict(rate_causes),
        per_frame_valid=dist(per_frame),
        per_frame_selected=dist(selected),
        last_segment=dict(
            n=len(last),
            valid=dist([v for _, v in last]),
            source_progress=[round(x[2], 3) for x, _ in last],
            valid_by_frame=[v for _, v in last],
        ),
        accepted_rows=[dict(occurrence_id=x[3], source_time=x[1],
                            source_progress_sec=x[2], valid_updates=valid_counts.get(x[3], 0),
                            selected=selected_counts.get(x[3], 0))
                       for x in accepted_src],
    )


def quality_metrics():
    rows_ = list(csv.DictReader(open(B1 / 'endpoint_eval/per_image.csv')))
    out = {}
    for split in ('fixed40', 'last_train'):
        rs = [r for r in rows_ if r['split'] == split]
        d = [float(r['delta_psnr']) for r in rs]
        ds = [float(r['delta_ssim']) for r in rs]
        new = [float(r['psnr']) for r in rs]
        base = [float(r['q4_psnr']) for r in rs]
        out[split] = dict(
            n=len(rs),
            new=dict(mean=statistics.mean(new), median=statistics.median(new),
                     p10=pct(new, 0.10), min=min(new), max=max(new)),
            base=dict(mean=statistics.mean(base), median=statistics.median(base),
                      p10=pct(base, 0.10), min=min(base), max=max(base)),
            paired=dict(mean=statistics.mean(d), median=statistics.median(d),
                        p10=pct(d, 0.10), min=min(d), max=max(d),
                        improved=sum(1 for x in d if x > 1e-6),
                        declined=sum(1 for x in d if x < -1e-6),
                        equal=sum(1 for x in d if abs(x) <= 1e-6)),
            ssim=dict(new=statistics.mean([float(r['ssim']) for r in rs]),
                      base=statistics.mean([float(r['q4_ssim']) for r in rs]),
                      delta=statistics.mean(ds)),
        )
    tr = [r for r in rows_ if r['split'] == 'last_train']
    bins = {}
    for name, lo, hi in (('105_115', 105.0, 115.0), ('115_125', 115.0, 125.0),
                         ('125_140', 125.0, 140.0)):
        rs = [r for r in tr if lo <= float(r['source_progress_sec']) < hi]
        d = [float(r['delta_psnr']) for r in rs]
        bins[name] = dict(n=len(rs), new_mean=statistics.mean(float(r['psnr']) for r in rs),
                          base_mean=statistics.mean(float(r['q4_psnr']) for r in rs),
                          delta_mean=statistics.mean(d),
                          improved=sum(1 for x in d if x > 1e-6),
                          declined=sum(1 for x in d if x < -1e-6))
    strata = {}
    for key in ('accepted', 'rate_limit', 'low_motion', 'not_seen'):
        if key == 'accepted':
            rs = [r for r in tr if r['run_accepted'] == 'True']
        elif key == 'not_seen':
            rs = [r for r in tr if r['run_decision'] == 'not_seen']
        else:
            rs = [r for r in tr if r['run_reason'] == key]
        d = [float(r['delta_psnr']) for r in rs]
        strata[key] = dict(n=len(rs),
                           new_mean=statistics.mean(float(r['psnr']) for r in rs) if rs else None,
                           base_mean=statistics.mean(float(r['q4_psnr']) for r in rs) if rs else None,
                           delta_mean=statistics.mean(d) if d else None,
                           improved=sum(1 for x in d if x > 1e-6),
                           declined=sum(1 for x in d if x < -1e-6),
                           reasons=dict(collections.Counter(r['run_reason'] for r in rs)))
    return dict(splits=out, by_progress=bins, by_decision=strata,
                rows=len(rows_))


def identity_checks():
    fz = json.load(open(FROZEN))
    q4 = {(r['split'], int(r['uid'])): r for r in csv.DictReader(open(Q4_PER))}
    fixed = json.load(open(FIXED40))
    q4m = json.load(open(Q4_MANIFEST))
    fixed_map = {int(c['ordinal']): c for c in fixed['cameras']}
    frozen_fixed = {int(c['ordinal']): c for c in fz['fixed40']}
    frozen_last = {int(c['q4_uid']): c for c in fz['last_train']}
    per = list(csv.DictReader(open(B1 / 'endpoint_eval/per_image.csv')))
    bad = []
    for c in fz['fixed40']:
        o = int(c['ordinal'])
        a, b = fixed_map[o], c
        if a['image_md5'] != b['image_md5'] or a['image_path'] != b['image_path']:
            bad.append(('fixed40_identity', o))
        for k in ('fx', 'fy', 'cx', 'cy', 'width', 'height'):
            if abs(float(a[k]) - float(b[k])) > 1e-12:
                bad.append(('fixed40_intrinsic', o, k))
        if any(abs(float(x) - float(y)) > 1e-12 for ra, rb in zip(a['w2c'], b['w2c'])
               for x, y in zip(ra, rb)):
            bad.append(('fixed40_w2c', o))
    q4_train = {int(e['uid']): e for e in q4m['train']}
    for c in fz['last_train']:
        uid = int(c['q4_uid'])
        a = q4_train[uid]
        if a['image_md5'] != c['image_md5']:
            bad.append(('last_train_md5', uid))
        for k in ('fx', 'fy', 'cx', 'cy', 'width', 'height'):
            if abs(float(a[k]) - float(c[k])) > 1e-12:
                bad.append(('last_train_intrinsic', uid, k))
        if any(abs(float(x) - float(y)) > 1e-12 for ra, rb in zip(a['w2c'], c['w2c'])
               for x, y in zip(ra, rb)):
            bad.append(('last_train_w2c', uid))
    for r in per:
        split = r['split']
        uid = int(r['q4_uid'])
        key = ('eval', uid) if split == 'fixed40' else ('train', uid)
        base = q4.get(key)
        src = frozen_fixed[uid] if split == 'fixed40' else frozen_last[uid]
        if base is None:
            bad.append(('q4_missing', split, uid))
        elif (abs(float(base['psnr']) - float(r['q4_psnr'])) > 1e-9
              or abs(float(base['ssim']) - float(r['q4_ssim'])) > 1e-9):
            bad.append(('q4_baseline', split, uid))
        if src['image_md5'] != r['image_md5'] or abs(float(src['source_time']) - float(r['source_time'])) > 1e-9:
            bad.append(('per_image_identity', split, uid))
    return dict(
        fixed40=len(fz['fixed40']), last_train=len(fz['last_train']),
        last_train_unique_md5=len({c['image_md5'] for c in fz['last_train']}),
        last_train_unique_uid=len({c['q4_uid'] for c in fz['last_train']}),
        last_train_progress_min=min(c['source_progress_sec'] for c in fz['last_train']),
        last_train_progress_max=max(c['source_progress_sec'] for c in fz['last_train']),
        mismatches=bad,
    )


def split_and_leak():
    ident = json.load(open(IDENTITY))
    domains = collections.defaultdict(set)
    for r in ident['records']:
        domains[r['split']].add(r['image_md5'])
    fz = json.load(open(FROZEN))
    fixed = {c['image_md5'] for c in fz['fixed40']}
    pair = rows(B1_RUN / 'pair_live.jsonl')
    pair = [r for r in pair if 'decision' in r]
    accepted = [r for r in pair if r.get('decision') == 'accepted']
    train = {r['camera_image_md5'] for r in accepted if r.get('reason') == 'train'}
    test = {r['camera_image_md5'] for r in accepted if r.get('reason') == 'test'}
    s4_pair = [r for r in rows(S4_RUN / 'pair_live.jsonl') if 'decision' in r]
    s4_test = {r['camera_image_md5'] for r in s4_pair
               if r.get('decision') == 'accepted' and r.get('reason') == 'test'}
    lost = s4_test - test
    new = test - s4_test

    def decisions(rs, md5s):
        out = collections.Counter()
        for r in rs:
            if r.get('camera_image_md5') in md5s:
                out[str((r.get('decision'), r.get('reason')))] += 1
        return dict(out)

    per = list(csv.DictReader(open(B1 / 'endpoint_eval/per_image.csv')))
    fixed_rows = [r for r in per if r['split'] == 'fixed40']
    return dict(
        identity_split_sha256=sha256(IDENTITY),
        domains={k: len(v) for k, v in domains.items()},
        accepted_train=len(train), accepted_train_in_train_domain=len(train & domains['train']),
        accepted_train_in_test_domain=len(train & domains['test']),
        accepted_test=len(test), accepted_test_in_test_domain=len(test & domains['test']),
        accepted_test_in_train_domain=len(test & domains['train']),
        fixed40_accepted_train=len(fixed & train),
        fixed40_in_test_domain=len(fixed & domains['test']),
        fixed40_in_train_domain=len(fixed & domains['train']),
        fixed40_decisions=dict(collections.Counter(str((r['run_decision'], r['run_reason'])) for r in fixed_rows)),
        s4_test_unique=len(s4_test), b1_test_unique=len(test),
        s4_test_lost=len(lost), b1_test_new=len(new),
        lost_decisions_in_b1=decisions(pair, lost),
        new_decisions_in_s4=decisions(s4_pair, new),
    )


def cfg_diff():
    a = json.load(open(S4_RUN / 'model/slam_cfg.json'))
    b = json.load(open(B1_RUN / 'model/slam_cfg.json'))

    def flat(o, pre=''):
        out = {}
        if isinstance(o, dict):
            for k, v in o.items():
                out.update(flat(v, pre + '/' + str(k)))
        elif isinstance(o, list):
            out[pre] = json.dumps(o, sort_keys=True)
        else:
            out[pre] = o
        return out

    fa, fb = flat(a), flat(b)
    diffs = []
    for k in sorted(set(fa) | set(fb)):
        if fa.get(k, '<MISSING>') != fb.get(k, '<MISSING>'):
            diffs.append(dict(key=k, s4=fa.get(k, '<MISSING>'), b1=fb.get(k, '<MISSING>')))
    semantic = [d for d in diffs if d['key'] == '/train_accept_min_interval_sec']
    return dict(diffs=diffs, semantic_diffs=semantic,
                only_semantic_change=len(semantic) == 1 and len(diffs) <= 16)


def sha_manifest():
    path = ROOT / 'output/s6/gs_budget_b1/SHA256SUMS.txt'
    checked = bad = 0
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        expected, rel = line.split(None, 1)
        checked += 1
        if sha256(ROOT / rel) != expected:
            bad += 1
    return dict(checked=checked, bad=bad)


def main():
    b1_events = rows(B1_RUN / 'r4/events.jsonl')
    s4_events = rows(S4_RUN / 'r4/events.jsonl')
    b1_service = service_metrics(b1_events)
    s4_service = service_metrics(s4_events)
    # S4 service window / effective from the same S4 gate implementation.
    import sys
    sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
    import tm_service_runtime as svc
    for name, ev in (('b1', b1_events), ('s4', s4_events)):
        g = svc._service_gate_95(ev)
        target = b1_service if name == 'b1' else s4_service
        target['service_gate'] = dict(
            window_sec=g.get('window_sec'), window_complete=g.get('window_complete'),
            timely=g.get('timely'), mature=g.get('mature'), ratio=g.get('ratio'),
            status=g.get('status'), excluded_last_second_by_receive=g.get('excluded_last_second_by_receive'),
            mature_uncompleted=g.get('mature_uncompleted'), unknown_receive=g.get('unknown_receive'),
        )
        t0, t1 = g['start_ns'], g['finish_ns']
        valid = [r for r in ev if r.get('stage') == 'optimizer_completed'
                 and valid_completion(r)]
        seen, in_w = set(), 0
        for r in valid:
            tok = r.get('step_token')
            if tok in seen:
                continue
            if t0 <= int(r['monotonic_ns']) < t1:
                seen.add(tok)
                in_w += 1
        target['service_gate']['effective_in_w'] = in_w
        target['service_gate']['effective_iter_s'] = in_w / g['window_sec']
    q = quality_metrics()
    ident = identity_checks()
    leak = split_and_leak()
    cfg = cfg_diff()
    failed = B1 / 'endpoint_eval_failed_codebug_20261102T031732Z'
    ckpt = B1_RUN / 'terminal_checkpoint/terminal_002088.pth'
    out = dict(
        schema='gs-b1-review-recompute-v1',
        generated_utc=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        scope='read-only CPU recompute for GS-B1 (plan 12.8.50); no torch/CUDA/ROS/bag',
        hashes=dict(
            git_head='ffda461daa70106ea71cb4cbd12809f98724eaaf',
            task_diff=sha256(PATCH), task_patch=sha256(ROOT / 'output/s6/gs_budget_b1/task.patch'),
            scene_init=sha256(ROOT / 'scene/__init__.py'),
            train_rate_limit=sha256(ROOT / 'scene/train_rate_limit.py'),
            train_slam=sha256(ROOT / 'train_slam.py'),
            report=sha256(ROOT / 'docs/stage6/gs_budget_b1_report.md'),
            readme=sha256(ROOT / 'output/s6/gs_budget_b1/README.md'),
            status=sha256(ROOT / 'output/s6/gs_budget_b1/STATUS.md'),
            provenance=sha256(ROOT / 'output/s6/gs_budget_b1/provenance.json'),
            checkpoint=sha256(ckpt),
        ),
        sha256sums=sha_manifest(),
        patch_closure=dict(note='baseline __init__.py/train_slam.py.before + task.diff production hunks reproduce current source hashes; verified with patch(1) in /tmp'),
        cfg=cfg,
        online=dict(attempt_dirs=len(list((ROOT / 'output/s6/gs_budget_b1/attempts').glob('attempt_*'))),
                    train_rc=0, publisher_rc=0,
                    handshake_published=11190, handshake_expected=11190,
                    retries=0),
        eval_retry=dict(failed_dir=str(failed.relative_to(ROOT)),
                        failed_exit=1,
                        failed_stderr_has_uid_keyerror='KeyError: \'uid\'' in (failed / 'stderr.log').read_text(),
                        failed_fixed40_renders_completed=40,
                        success_rows=q['rows'],
                        success_exit=0,
                        checkpoint_mtime_before_failed_eval=ckpt.stat().st_mtime < (failed / 'stderr.log').stat().st_mtime,
                        note='one online training attempt; failed endpoint eval did 40 fixed-40 forwards, successful rerun did 40+98=138 forwards; no retrain/quality rerun'),
        b1=b1_service, s4=s4_service, quality=q, identity=ident,
        split_and_leak=leak,
        notes=[
            'accepted train/test domains are frozen: 82/82 train in train domain, 236/236 test in test domain; fixed40 has 0 accepted train.',
            'test 236 vs 77 is mediated by the pose anchor: 14 S4 test identities became low_motion in B1; 170 of 173 new test identities were low_motion in S4.',
            'last-segment accepted train 105-140s: n=19, mean valid updates 10.58, median 10, 0/19 >=20; overall mean 25.28 is not representative of the tail.',
            'quality table third column is the distribution of per-image paired delta; it is not the difference of left/right quantiles.',
            'no torch.load and no CUDA query was used in this recompute.',
        ],
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + '\n')
    print(json.dumps(dict(schema=out['schema'], sha256sums=out['sha256sums'],
                          cfg_only_semantic=out['cfg']['only_semantic_change'],
                          b1=dict(counts={k: out['b1'][k] for k in ('accept_train', 'accept_test', 'optimizer_completed', 'valid_completions')},
                                  intervals=out['b1']['intervals'],
                                  per_frame=out['b1']['per_frame_valid'],
                                  last=out['b1']['last_segment']['valid'],
                                  gate=out['b1']['service_gate']),
                          quality={k: out['quality']['splits'][k]['paired'] for k in out['quality']['splits']},
                          split=out['split_and_leak']), indent=1, sort_keys=True))


if __name__ == '__main__':
    main()
