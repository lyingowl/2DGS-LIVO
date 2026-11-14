#!/usr/bin/env python3
"""Independent CPU-only recomputation for the GS-Q6-D review.

Reads only existing CSV/JSON/log/checkpoint files; launches no CUDA kernel,
no ROS, no training and no render.  Checkpoint tensors are read with
``map_location='cpu'`` and only shapes / counts / optimizer step numbers are
reported (no large arrays are printed).
"""
import csv
import hashlib
import json
import math
import os
import statistics
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent / 'recompute_q6d.json'
D = ROOT / 'output/s6/gs_quality_speed_d'
S4 = ROOT / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0'
Q4 = ROOT / 'output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z'
D1 = D / 'd1/attempt_20261102T023249Z'
D2AB = D / 'd2/attempt_20261102T023330Z'
D2C = D / 'd2/attempt_20261102T023649Z_c_retry'
D3 = D / 'd3/attempt_20261102T024107Z'
D3M = D3 / 'ctl_s0/model'
ORIGIN = 1732437229.7428532


def read_csv(path):
    with open(path, newline='') as fh:
        return list(csv.DictReader(fh))


def read_json(path):
    return json.loads(Path(path).read_text())


def med(vals):
    return statistics.median(vals) if vals else None


def p10(vals):
    if not vals:
        return None
    v = sorted(vals)
    if len(v) == 1:
        return v[0]
    pos = 0.1 * (len(v) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(v) - 1)
    return v[lo] * (1 - (pos - lo)) + v[hi] * (pos - lo)


def agg(rows, psnr_key, sse_key, n_key, pix_key):
    pv = [float(r[psnr_key]) for r in rows
          if r.get(psnr_key) not in ('', None) and math.isfinite(float(r[psnr_key]))]
    sv = [float(r[sse_key]) for r in rows
          if r.get(sse_key) not in ('', None) and math.isfinite(float(r[sse_key]))]
    nv = [int(r[n_key]) for r in rows if r.get(n_key) not in ('', None)]
    npix = sum(int(r[pix_key]) for r in rows if r.get(pix_key) not in ('', None))
    sse = sum(sv) if sv else None
    n = sum(nv) if nv else None
    mse = sse / n if sse is not None and n else None
    return dict(n_frames_valid=len(pv), psnr_mean=statistics.mean(pv) if pv else None,
                psnr_median=med(pv), psnr_p10=p10(pv),
                psnr_min=min(pv) if pv else None, psnr_max=max(pv) if pv else None,
                sse_rgb=sse, n_elements=n, n_pixels=npix, mse_rgb=mse,
                psnr_pooled=(-10.0 * math.log10(max(mse, 1e-12))) if mse is not None else None)


def close(a, b, tol):
    return a is not None and b is not None and abs(a - b) <= tol


out = {}

# ---------------------------------------------------------------- D1
new = read_csv(D1 / 'per_image.csv')
old0 = [r for r in read_csv(ROOT / 'output/s6/r3q1c_human_s0/prequential_eval.csv') if r['mask_found'] == '1']
old1 = [r for r in read_csv(ROOT / 'output/s6/r3q1c_human_s1/prequential_eval.csv') if r['mask_found'] == '1']
summary = read_json(D1 / 'summary.json')

d1 = {}
for dom, pk, sk, nk, pixk in [('full', 'psnr_full', 'full_sse_rgb', 'full_n_elements', 'n_total_pixels'),
                              ('static', 'psnr_static', 'static_sse_rgb', 'static_n_elements', 'n_static_pixels'),
                              ('dynamic', 'psnr_dynamic', 'dynamic_sse_rgb', 'dynamic_n_elements', 'n_dynamic_pixels')]:
    d1[dom] = agg(new, pk, sk, nk, pixk)

# per-row formula and domain decomposition
row_formula_max = 0.0
decomp_max = 0.0
for r in new:
    for pk, sk, nk in [('psnr_full', 'full_sse_rgb', 'full_n_elements'),
                       ('psnr_static', 'static_sse_rgb', 'static_n_elements'),
                       ('psnr_dynamic', 'dynamic_sse_rgb', 'dynamic_n_elements')]:
        if r.get(pk) in ('', None):
            continue
        sse, n = float(r[sk]), int(r[nk])
        expect = -10.0 * math.log10(max(sse / n, 1e-12)) if n else None
        if expect is not None:
            row_formula_max = max(row_formula_max, abs(expect - float(r[pk])))
    if r.get('dynamic_sse_rgb') not in ('', None) and math.isfinite(float(r['dynamic_sse_rgb'])):
        decomp_max = max(decomp_max, abs(float(r['full_sse_rgb']) - float(r['static_sse_rgb']) - float(r['dynamic_sse_rgb'])))
    else:
        decomp_max = max(decomp_max, abs(float(r['full_sse_rgb']) - float(r['static_sse_rgb'])))

# old table mutual consistency: reconstruct SSE from per-frame PSNR and count
old_consistency = {}
for label, rows in [('s0', old0), ('s1', old1)]:
    errs = []
    full_static = []
    for r in rows:
        nf = int(r['n_total_pixels'])
        sse_f = 3.0 * nf * 10.0 ** (-float(r['psnr_full']) / 10.0)
        ns = int(r['n_static_pixels'])
        sse_s = 3.0 * ns * 10.0 ** (-float(r['psnr_static']) / 10.0)
        nd = int(r['n_dynamic_pixels'])
        if nd and r['psnr_dynamic'] not in ('', None):
            sse_d = 3.0 * nd * 10.0 ** (-float(r['psnr_dynamic']) / 10.0)
            errs.append(abs(sse_f - sse_s - sse_d) / max(sse_f, 1e-9))
        else:
            full_static.append(abs(sse_f - sse_s) / max(sse_f, 1e-9))
    old_consistency[label] = dict(
        dynamic_rows=len(errs), dynamic_relerr_max=max(errs) if errs else None,
        nodyn_rows=len(full_static), nodyn_relerr_max=max(full_static) if full_static else None)

# paired deltas
d1_pairs = {}
for label, rows in [('s0', old0), ('s1', old1)]:
    oldmap = {int(r['uid']): r for r in rows}
    d1_pairs[label] = {}
    for dom in ('full', 'static', 'dynamic'):
        deltas = []
        better = worse = 0
        detail = []
        for r in new:
            uid = int(r['uid'])
            ov = oldmap[uid].get('psnr_' + dom)
            nv = r.get('psnr_' + dom)
            if ov in ('', None) or nv in ('', None):
                continue
            d = float(nv) - float(ov)
            deltas.append(d)
            detail.append((uid, d))
            if d > 1e-6:
                better += 1
            elif d < -1e-6:
                worse += 1
        d1_pairs[label][dom] = dict(
            n=len(deltas), mean=statistics.mean(deltas), median=med(deltas),
            p10=p10(deltas), min=min(deltas), max=max(deltas),
            improved=better, declined=worse,
            min_uid=min(detail, key=lambda x: x[1])[0],
            max_uid=max(detail, key=lambda x: x[1])[0])

# identity / pose overlap against Q4 train manifest
manifest = read_json(ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json')
train_by_uid = {}
for e in manifest['train']:
    train_by_uid.setdefault(int(e['uid']), []).append(e)
exact, same_uid_diff, absent = [], [], []
w2c_max = 0.0
for r in new:
    uid = int(r['uid'])
    kf = np.load(ROOT / 'output/s6/r3q0_ctl001/replay/keyframes' / ('%06d.npz' % uid), allow_pickle=True)
    cand = train_by_uid.get(uid, [])
    if any(e['image_md5'] == r['image_md5'] for e in cand):
        exact.append(uid)
        e = next(e for e in cand if e['image_md5'] == r['image_md5'])
        w2c = np.asarray(e['w2c'], dtype=float)
        w2c_max = max(w2c_max, float(np.abs(w2c - np.asarray(kf['pose'], dtype=float)).max()))
    elif cand:
        same_uid_diff.append(uid)
    else:
        absent.append(uid)

d1['row_formula_max_abs_db'] = row_formula_max
d1['domain_decomp_max_abs_sse'] = decomp_max
d1['old_consistency'] = old_consistency
d1['pairs'] = d1_pairs
d1['overlap'] = dict(exact=sorted(exact), same_uid_diff=sorted(same_uid_diff), absent=sorted(absent),
                     n_exact=len(exact), n_same_uid_diff=len(same_uid_diff), n_absent=len(absent),
                     exact_uid_w2c_max_abs_diff=w2c_max)
d1['pixel_counts'] = dict(
    static=sum(int(r['n_static_pixels']) for r in new),
    dynamic=sum(int(r['n_dynamic_pixels']) for r in new),
    unknown=sum(int(r['n_unknown_pixels']) for r in new),
    total=sum(int(r['n_total_pixels']) for r in new),
    dynamic_frames=sum(1 for r in new if int(r['n_dynamic_pixels']) > 0))
d1['identity'] = dict(
    md5_mismatch=sum(1 for r in new if r['image_md5'] != {int(x['uid']): x for x in old0}[int(r['uid'])]['image_md5']),
    ts_mismatch=sum(1 for r in new if abs(float(r['ts']) - float({int(x['uid']): x for x in old0}[int(r['uid'])]['ts'])) > 1e-6),
    old_iter_s0=[min(int(r['iteration']) for r in old0), max(int(r['iteration']) for r in old0)],
    old_iter_s1=[min(int(r['iteration']) for r in old1), max(int(r['iteration']) for r in old1)],
    old_mask_source=sorted({r['mask_source'] for r in old0}),
    old_masked_rows=[len(old0), len(old1)])
d1['summary_matches'] = dict(
    new_static_median=close(d1['static']['psnr_median'], summary['new_aggregate']['static']['psnr_median'], 1e-12),
    new_full_median=close(d1['full']['psnr_median'], summary['new_aggregate']['full']['psnr_median'], 1e-12),
    model_unchanged=bool(summary['model_unchanged']),
    summary_elapsed_sec=float(summary['elapsed_sec']))
out['d1'] = d1

# ---------------------------------------------------------------- D2
seq_ab = read_csv(D2AB / 'train_sequence.csv')
seq_c = read_csv(D2C / 'train_sequence.csv')
seq_hash = lambda rows: hashlib.sha256(','.join(r['train_index'] for r in rows).encode()).hexdigest()
seq_stats = dict(
    n=len(seq_ab), hash=seq_hash(seq_ab), c_hash=seq_hash(seq_c),
    same_file=open(D2AB / 'train_sequence.csv', 'rb').read() == open(D2C / 'train_sequence.csv', 'rb').read(),
    index_min=min(int(r['train_index']) for r in seq_ab),
    index_max=max(int(r['train_index']) for r in seq_ab),
    local_min=min(int(r['local_step']) for r in seq_ab),
    local_max=max(int(r['local_step']) for r in seq_ab),
    global_min=min(int(r['global_step']) for r in seq_ab),
    global_max=max(int(r['global_step']) for r in seq_ab),
    uid_set_size=len({int(r['uid']) for r in seq_ab}),
    run_summary_hash=read_json(D2AB / 'run_summary.json')['sequence_hash'],
    retry_summary_hash=read_json(D2C / 'run_summary.json')['sequence_hash'])

arms = {}
for arm, base in [('A', D2AB / 'A'), ('B', D2AB / 'B'), ('C', D2C / 'C')]:
    s = read_json(base / ('summary_%s.json' % arm))
    log = read_csv(base / ('train_log_%s.csv' % arm))
    per = read_csv(base / ('per_camera_%s.csv' % arm))
    topo = read_csv(base / ('topology_%s.csv' % arm)) if (base / ('topology_%s.csv' % arm)).is_file() else []
    tops = {k: sum(int(r[k]) for r in topo)
            for k in ('n_clone', 'n_split', 'n_split_parents', 'n_prune_opacity',
                      'n_prune_screen', 'n_prune_world', 'n_prune_union')} if topo else {}
    arithmetic_ok = True
    if topo:
        for r in topo:
            exp = int(r['n_before']) + int(r['n_clone']) + int(r['n_split']) - int(r['n_split_parents']) - int(r['n_prune_union'])
            arithmetic_ok = arithmetic_ok and exp == int(r['n_after'])
    arms[arm] = dict(
        summary=dict(status=s['status'], steps_attempted=s['steps_attempted'],
                     steps_completed=s['steps_completed'],
                     actual_gaussian_updates=s['actual_gaussian_updates'],
                     actual_exposure_updates=s['actual_exposure_updates'],
                     finite_loss_steps=s['finite_loss_steps'], finite_grad_steps=s['finite_grad_steps'],
                     topology_events=s['topology_events'], initial_gaussians=s['initial_gaussians'],
                     final_gaussians=s['final_gaussians'],
                     initial_digest=s['initial_digest']['combined_sha256'],
                     final_digest=s['final_digest']['combined_sha256']),
        log=dict(rows=len(log),
                 gaussian_updated=sum(1 for r in log if r['gaussian_updated'] == 'True'),
                 topology_event=sum(1 for r in log if r['topology_event'] == 'True'),
                 gaussian_updated_false_not_topology=sum(1 for r in log if r['gaussian_updated'] == 'False' and r['topology_event'] != 'True'),
                 topology_true_gaussian_updated=sum(1 for r in log if r['topology_event'] == 'True' and r['gaussian_updated'] == 'True'),
                 finite_loss=sum(1 for r in log if r['finite_loss'] == 'True'),
                 finite_grad=sum(1 for r in log if r['finite_grad'] == 'True'),
                 n_gaussians_first=int(log[0]['n_gaussians']),
                 n_gaussians_last=int(log[-1]['n_gaussians'])),
        per_camera=dict(n=len(per), attempts=sum(int(r['attempts']) for r in per),
                        gaussian_updates=sum(int(r['gaussian_updates']) for r in per),
                        exposure_updates=sum(int(r['exposure_updates']) for r in per),
                        attempts_min=min(int(r['attempts']) for r in per),
                        attempts_max=max(int(r['attempts']) for r in per),
                        attempts_mean=statistics.mean(int(r['attempts']) for r in per)),
        topology=dict(events=len(topo), sums=tops, arithmetic_ok=arithmetic_ok,
                      first_global=int(topo[0]['global_step']) if topo else None,
                      last_global=int(topo[-1]['global_step']) if topo else None,
                      size_threshold_on=sum(1 for r in topo if r['size_threshold'] not in ('', None)),
                      size_threshold_off=sum(1 for r in topo if r['size_threshold'] in ('', None))),
        digests=[(d['step'], d['changed_since_previous']) for d in s['digest_steps']],
        eval_summaries=[(e['step'], e['raw']['train']['psnr_mean'] if 'raw' in e else e['train']['psnr_mean'],
                         e['raw']['eval']['psnr_mean'] if 'raw' in e else e['eval']['psnr_mean'],
                         (e['corrected']['eval']['psnr_mean'] if 'corrected' in e else None))
                        for e in s['eval_summaries']])

# step0 Q4 reproduction from the per-image CSVs (independent of summary)
q4 = {(r['split'], int(r['uid'])): r for r in read_csv(Q4 / 'per_camera.csv')}
q4check = {}
for arm, base in [('A', D2AB / 'A'), ('B', D2AB / 'B'), ('C', D2C / 'C')]:
    rows = read_csv(base / ('eval_%s_step0000.csv' % arm))
    diffs = dict(psnr=0.0, ssim=0.0, sse=0.0, n=0, missing=0)
    for r in rows:
        key = (r['split'], int(r['uid']))
        q = q4.get(key)
        if q is None:
            diffs['missing'] += 1
            continue
        diffs['n'] += 1
        diffs['psnr'] = max(diffs['psnr'], abs(float(r['psnr_raw']) - float(q['psnr'])))
        diffs['ssim'] = max(diffs['ssim'], abs(float(r['ssim_raw']) - float(q['ssim'])))
        diffs['sse'] = max(diffs['sse'], abs(float(r['sse_raw']) - float(q['sse_rgb'])))
    q4check[arm] = diffs

# curves and step3000 deltas from the eval CSVs
curves = {}
for arm, base in [('A', D2AB / 'A'), ('B', D2AB / 'B'), ('C', D2C / 'C')]:
    bystep = {}
    for step in range(0, 3001, 500):
        rows = read_csv(base / ('eval_%s_step%04d.csv' % (arm, step)))
        tr = [float(r['psnr_raw']) for r in rows if r['split'] == 'train']
        ev = [float(r['psnr_raw']) for r in rows if r['split'] == 'eval']
        item = dict(train_mean=statistics.mean(tr), eval_mean=statistics.mean(ev))
        if arm == 'C':
            evc = [float(r['psnr_corrected']) for r in rows if r['split'] == 'eval']
            trc = [float(r['psnr_corrected']) for r in rows if r['split'] == 'train']
            item.update(eval_corrected=statistics.mean(evc), train_corrected=statistics.mean(trc))
        bystep[step] = item
    rows0 = read_csv(base / ('eval_%s_step0000.csv' % arm))
    rows3 = read_csv(base / ('eval_%s_step3000.csv' % arm))
    d0 = {(r['split'], int(r['uid'])): float(r['psnr_raw']) for r in rows0}
    d3 = {(r['split'], int(r['uid'])): float(r['psnr_raw']) for r in rows3}
    deltas = {}
    for split in ('eval', 'train'):
        ds = [d3[k] - d0[k] for k in d3 if k[0] == split]
        deltas[split] = dict(mean=statistics.mean(ds), improved=sum(1 for x in ds if x > 1e-6),
                             declined=sum(1 for x in ds if x < -1e-6), n=len(ds))
    curves[arm] = dict(steps=bystep, deltas=deltas)

# C exposure association + parameter file (CPU)
assoc = read_csv(D2C / 'C/eval_exposure_association.csv')
train_entry = {int(e['uid']): e for e in manifest['train']}
times = [float(e['source_time']) for e in manifest['train']]
assoc_check = dict(rows=len(assoc), weight_min=min(float(r['weight']) for r in assoc),
                   weight_max=max(float(r['weight']) for r in assoc),
                   left_only=sum(1 for r in assoc if r['left_index'] == r['right_index']),
                   interpolated=sum(1 for r in assoc if r['left_index'] != r['right_index']),
                   left_uid_eq_first=sum(1 for r in assoc if int(r['left_index']) == 0),
                   times_sorted=all(times[i] <= times[i + 1] for i in range(len(times) - 1)),
                   eval_before_first=sum(1 for r in assoc if float(r['t']) < times[0]),
                   eval_after_last=sum(1 for r in assoc if float(r['t']) > times[-1]),
                   left_right_adjacent=all(int(r['right_index']) == int(r['left_index']) + 1
                                           for r in assoc if r['left_index'] != r['right_index']))
exposure_file = None
try:
    os.environ.setdefault('CUDA_VISIBLE_DEVICES', '')
    import torch
    exp = torch.load(str(D2C / 'C/exposure_C.pt'), map_location='cpu', weights_only=False)
    mats = exp['matrices']; bias = exp['biases']
    anchor = int(exp['anchor_index'])
    eye = torch.eye(3)
    mi = [float(torch.linalg.norm(m - eye)) for m in mats]
    bb = [float(torch.linalg.norm(b)) for b in bias]
    exposure_file = dict(anchor_index=anchor, n=len(mats),
                         anchor_matrix_is_identity=bool(torch.equal(mats[anchor], eye)),
                         anchor_bias_is_zero=bool(torch.equal(bias[anchor], torch.zeros(3))),
                         matrix_shapes=sorted({tuple(m.shape) for m in mats}),
                         bias_shapes=sorted({tuple(b.shape) for b in bias}),
                         finite=bool(all(torch.isfinite(m).all() for m in mats) and all(torch.isfinite(b).all() for b in bias)),
                         m_minus_i_mean=statistics.mean(mi), m_minus_i_max=max(mi),
                         b_mean=statistics.mean(bb), b_max=max(bb))
    del exp, mats, bias, mi, bb
except Exception as exc:
    exposure_file = dict(error='%s: %s' % (type(exc).__name__, exc))

# training/eval image disjointness
fixed = read_json(ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json')
train_md5 = {e['image_md5'] for e in manifest['train']}
eval_md5 = {e['image_md5'] for e in fixed['cameras']}
leak = dict(train_n=len(train_md5), eval_n=len(eval_md5), intersection=len(train_md5 & eval_md5),
            eval_ordinals_in_train=len({int(e['uid']) for e in manifest['train']} &
                                       {int(e['ordinal']) for e in fixed['cameras']}))

# final checkpoints (CPU only; no arrays printed)
checkpoints = {}
try:
    import torch
    base_ckpt = ROOT / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth'
    _obj = torch.load(str(base_ckpt), map_location='cpu', weights_only=False)
    _ma, _it = _obj
    _steps = []
    for st in _ma[10].get('state', {}).values():
        if 'step' in st:
            v = st['step']; _steps.append(int(v.item()) if hasattr(v, 'item') else int(v))
    base_adam_step = max(_steps) if _steps else None
    del _obj, _ma, _steps
    for arm, base in [('A', D2AB / 'A'), ('B', D2AB / 'B'), ('C', D2C / 'C')]:
        path = base / ('final_%s.pth' % arm)
        obj = torch.load(str(path), map_location='cpu', weights_only=False)
        model_args, iteration = obj
        opt = model_args[10]
        steps = []
        for st in opt.get('state', {}).values():
            if 'step' in st:
                v = st['step']
                steps.append(int(v.item()) if hasattr(v, 'item') else int(v))
        checkpoints[arm] = dict(iteration=int(iteration), n_gaussians=int(model_args[1].shape[0]),
                                active_sh_degree=int(model_args[0]),
                                optimizer_state_entries=len(opt.get('state', {})),
                                optimizer_step_max=max(steps) if steps else None,
                                optimizer_step_min=min(steps) if steps else None,
                                adam_step_increment=(max(steps) - base_adam_step) if steps and base_adam_step is not None else None)
        checkpoints['base_adam_step'] = base_adam_step
        del obj, model_args, opt
except Exception as exc:
    checkpoints = dict(error='%s: %s' % (type(exc).__name__, exc))

out['d2'] = dict(sequence=seq_stats, arms=arms, q4_step0=q4check, curves=curves,
                 exposure_association=assoc_check, exposure_file=exposure_file,
                 eval_disjointness=leak, final_checkpoints=checkpoints)

# ---------------------------------------------------------------- D3
run = read_json(D3 / 'run_result.json')
r3man = read_json(D3M / 'tmr_r3/manifest.json')
events = [json.loads(l) for l in open(D3M / 'tmr_r3/events.jsonl')]
plan = read_json(Path(D3 / 'ctl_s0/release_plan.json'))
_rd = r3man.get('ready_monotonic_ns')
if _rd is None:
    _rd = (r3man.get('terminal') or {}).get('stop_gate', {}).get('summary', {}).get('ready_ns')
ready = int(_rd)
deadline = int(r3man['common_deadline_monotonic_ns'])
hard = int(r3man['hard_limit_monotonic_ns'])
train_exit = int(run['train_exit_monotonic_ns'])
wstart = ready + 5 * 10 ** 9
wend = min(deadline, train_exit)
wsec = (wend - wstart) / 1e9
comp = [e for e in events if e.get('event') == 'optimizer_completed']
inw = [e for e in comp if wstart <= int(e['completion_monotonic_ns']) < wend]
uniq = list(dict.fromkeys(e.get('step_index') for e in inw if e.get('step_index') is not None))
proxy = len(uniq) / wsec


def loop_stats(path):
    rows = read_csv(path)
    first, last = rows[0], rows[-1]
    dt = float(last['wall_time']) - float(first['wall_time'])
    dn = int(last['n_iters_total']) - int(first['n_iters_total'])
    return dict(first_iter=int(first['iteration']), last_iter=int(last['iteration']),
                first_n=int(first['n_iters_total']), last_n=int(last['n_iters_total']),
                dt=dt, dn=dn, iter_s=dn / dt if dt else None,
                first_wall=float(first['wall_time']), last_wall=float(last['wall_time']))


d3_loop = loop_stats(D3M / 'fps_log.csv')
s4_loop = loop_stats(S4 / 'model/fps_log.csv')


def window_steps(events_path, manifest, release_plan):
    ms = read_json(manifest)
    dl = int(ms['common_deadline_monotonic_ns'])
    rd = ms.get('ready_monotonic_ns')
    if rd is None:
        term = ms.get('terminal') or {}
        gate = term.get('stop_gate') or {}
        rd = gate.get('ready_ns') if isinstance(gate, dict) else None
    if rd is None:
        pl = read_json(release_plan)
        rd = dl - int(round(float(pl['deadline_offset_sec']) * 1e9))
    start = int(rd) + 5 * 10 ** 9
    ev = [json.loads(l) for l in open(events_path)]
    rows = [e for e in ev if e.get('event') == 'optimizer_completed'
            and start <= int(e['completion_monotonic_ns']) < dl]
    return int(rows[0]['iteration']), int(rows[-1]['iteration'])


def stage_means(loss_path, lo, hi):
    rows = [r for r in read_csv(loss_path)
            if lo <= int(r['iteration']) <= hi and r.get('skipped') == '0']
    stages = ['iter_total_sec', 'data_wait_sec', 'render_loss_sec', 'backward_sec',
              'densify_merge_sec', 'optimizer_step_sec', 'dynamic_prune_sec']
    return {s: statistics.mean(float(r[s]) for r in rows) for s in stages}, len(rows)


d3lo, d3hi = window_steps(D3M / 'tmr_r3/events.jsonl', D3M / 'tmr_r3/manifest.json', D3 / 'ctl_s0/release_plan.json')
s4lo, s4hi = window_steps(S4 / 'model/tmr_r3/events.jsonl', S4 / 'model/tmr_r3/manifest.json', S4 / 'release_plan.json')
d3st, d3n = stage_means(D3M / 'loss_log.csv', d3lo, d3hi)
s4st, s4n = stage_means(S4 / 'model/loss_log.csv', s4lo, s4hi)
stage = {s: dict(d3=d3st[s], s4=s4st[s], delta=d3st[s] - s4st[s]) for s in d3st}

life = read_csv(D3M / 'frame_lifecycle_events.csv')
life_ev = {}
for name in ('entry', 'selected', 'optimized', 'exit', 'holdout', 'in_window_at_end'):
    vals = [float(r['header_ts']) for r in life if r['event'] == name]
    life_ev[name] = dict(n=len(vals), max_source=(max(vals) - ORIGIN) if vals else None)
life_final = read_csv(D3M / 'frame_lifecycle.csv')
ident = [json.loads(l) for l in open(D3M / 'frame_identity_probe.jsonl')]
ident_frame = [r for r in ident if r.get('event') == 'frame']
ident_drop = [r for r in ident if r.get('event') == 'drop']
pls = [json.loads(l) for l in open(D3 / 'ctl_s0/pair_live.jsonl')]
plsum = next(r for r in pls if r.get('schema') == 'tmr-pair-live-summary-v1')
plpairs = [r for r in pls if r.get('schema') == 'tmr-pair-live-pair-v1']

loss_rows = read_csv(D3M / 'loss_log.csv')
loss_vals = [float(r['loss']) for r in loss_rows if r.get('loss') not in ('', None)]
skipped = sum(1 for r in loss_rows if r.get('skipped') == '1')
gpu = read_csv(D3 / 'gpu_monitor.csv')

d3cfg = read_json(D3M / 'slam_cfg.json')
s4cfg = read_json(S4 / 'model/slam_cfg.json')
keys = ['lockfree_dedup', 'use_exact_vectorized_dedup', 'use_vectorized_dedup',
        'provider_new_frame_priority_n', 'window_size', 'opacity_reset_value',
        'size_prune_from_iter', 'densification_interval', 'densify_from_iter',
        'densify_until_iter', 'densify_grad_threshold', 'opacity_cull', 'percent_dense']
cfgdiff = {k: dict(d3=d3cfg.get(k), s4=s4cfg.get(k)) for k in keys}

term = r3man.get('terminal') or {}
gate = term.get('stop_gate') or {}
terminal_ckpt = D3 / 'ctl_s0/terminal_checkpoint/terminal_002063.pth'
ckpt_d3 = None
try:
    import torch
    obj = torch.load(str(terminal_ckpt), map_location='cpu', weights_only=False)
    model_args, iteration = obj
    ckpt_d3 = dict(iteration=int(iteration), n_gaussians=int(model_args[1].shape[0]),
                   active_sh_degree=int(model_args[0]))
    del obj, model_args
except Exception as exc:
    ckpt_d3 = dict(error='%s: %s' % (type(exc).__name__, exc))

out['d3'] = dict(
    run=dict(status=run.get('status'), publisher_rc=run.get('publisher_rc'), train_rc=run.get('train_rc'),
             handshake=run.get('handshake')),
    window=dict(ready=ready, deadline=deadline, hard=hard, train_exit=train_exit,
                start=wstart, end=wend, seconds=wsec),
    counts=dict(optimizer_completed_total=len(comp), in_window=len(inw), unique_step=len(uniq),
                proxy_iter_s=proxy, proxy_formula='%d/%.6f' % (len(uniq), wsec)),
    loop=dict(d3=d3_loop, s4=s4_loop,
              loop_vs_loop_delta=(d3_loop['iter_s'] - s4_loop['iter_s']),
              loop_vs_loop_ratio=(d3_loop['iter_s'] / s4_loop['iter_s']),
              loop_vs_loop_pct=(100.0 * (d3_loop['iter_s'] - s4_loop['iter_s']) / s4_loop['iter_s'])),
    stage=dict(d3_window=[d3lo, d3hi], s4_window=[s4lo, s4hi], d3_n=d3n, s4_n=s4n, means=stage),
    loss=dict(rows=len(loss_rows), finite=sum(1 for v in loss_vals if math.isfinite(v)),
              nonfinite=sum(1 for v in loss_vals if not math.isfinite(v)), skipped=skipped,
              min=min(loss_vals), max=max(loss_vals)),
    lifecycle=life_ev,
    lifecycle_final=dict(n=len(life_final), train=sum(1 for r in life_final if r['split'] == 'train'),
                         test=sum(1 for r in life_final if r['split'] == 'test'),
                         total_updates=sum(int(r['n_updates']) for r in life_final)),
    identity=dict(frames=len(ident_frame), drops=len(ident_drop),
                  frame_max_source=max(float(r['header_ts']) for r in ident_frame) - ORIGIN,
                  drop_max_source=max(float(r['header_ts']) for r in ident_drop) - ORIGIN),
    pair_live=dict(received_rgb=plsum.get('received_rgb'), received_odom=plsum.get('received_odom'),
                   pairs=len(plpairs), accepted=plsum.get('decision_accepted'),
                   rejected=plsum.get('decision_rejected'), flushed=plsum.get('decision_flushed'),
                   pair_max_source=max(float(r['rgb']['header_time_sec']) for r in plpairs) - ORIGIN,
                   pair_min_source=min(float(r['rgb']['header_time_sec']) for r in plpairs) - ORIGIN),
    gpu=dict(samples=len(gpu),
             mem_max=max(float(r['memory_used_mb']) for r in gpu),
             mem_mean=statistics.mean(float(r['memory_used_mb']) for r in gpu),
             util_max=max(float(r['utilization_gpu']) for r in gpu),
             util_mean=statistics.mean(float(r['utilization_gpu']) for r in gpu)),
    config_diff=cfgdiff,
    terminal=dict(stop_gate=gate, valid=gate.get('valid'), active_at_cutoff=gate.get('active_at_cutoff'),
                  completion_after_d=gate.get('completion_after_d'), completion_after_c=gate.get('completion_after_c')),
    checkpoint=ckpt_d3)

# ---------------------------------------------------------------- hashes / attempts
def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

# SHA256SUMS.txt is two columns without a header
sum_lines = [ln.split() for ln in (D / 'SHA256SUMS.txt').read_text().splitlines() if ln.strip()]
ok = 0
bad = []
for want, rel in sum_lines:
    p = ROOT / rel
    if not p.exists():
        bad.append(rel)
    elif sha(p) != want:
        bad.append(rel)
    else:
        ok += 1

out['hashes'] = dict(sha_entries=len(sum_lines), sha_ok=ok, sha_bad=bad[:10],
                     task_diff=sha(D / 'task.diff'), task_patch=sha(D / 'task.patch'),
                     report=sha(ROOT / 'docs/stage6/gs_quality_speed_d_report.md'),
                     scripts={n: sha(ROOT / 'scripts' / n) for n in
                              ('gs_q6d_d1_acceptance.py', 'gs_q6d_d2_offline_arms.py', 'gs_q6d_d3_speed.py')})
out['attempts'] = dict(
    d1=(D1 / 'exit_code.txt').read_text().strip(),
    d2_ab=read_json(D2AB / 'run_summary.json')['errors'],
    d2_c=read_json(D2C / 'run_summary.json')['errors'],
    d3=read_json(D3 / 'run_result.json')['status'])

OUT.write_text(json.dumps(out, indent=2, sort_keys=True) + '\n')
print('wrote', OUT)
print(json.dumps({k: out[k] for k in ('hashes', 'attempts')}, indent=1)[:2000])
print('d1', json.dumps({k: out['d1'][k] for k in ('full', 'static', 'dynamic')}, indent=1)[:1800])
print('d1 pairs', json.dumps(out['d1']['pairs'], indent=1)[:1500])
print('d2 seq', json.dumps(out['d2']['sequence'], indent=1))
print('d2 q4', json.dumps(out['d2']['q4_step0'], indent=1))
print('d2 curves', json.dumps(out['d2']['curves'], indent=1)[:2000])
print('d2 ckpt', json.dumps(out['d2']['final_checkpoints'], indent=1))
print('d3 window', json.dumps(out['d3']['window'], indent=1))
print('d3 counts', json.dumps(out['d3']['counts'], indent=1))
print('d3 loop', json.dumps(out['d3']['loop'], indent=1))
print('d3 stage', json.dumps(out['d3']['stage'], indent=1)[:2500])
print('d3 water', json.dumps({k: out['d3'][k] for k in ('lifecycle', 'lifecycle_final', 'identity', 'pair_live', 'gpu', 'terminal', 'checkpoint')}, indent=1)[:4000])
