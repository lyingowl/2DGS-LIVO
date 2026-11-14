#!/usr/bin/env python3
"""GS-Q4 independent CPU recompute (OpenCode DeepSeek reviewer, 2026-11-01).

Read-only.  It does not start GPU/CUDA kernels, a renderer, training, ROS or a
bag playback.  It re-derives the GS-Q4 aggregates from the existing per-camera
table, the S4 flow ledger, the frozen checkpoint (CPU load only) and the saved
subset PNGs, then compares them with the Coder report / summary artifacts.
"""
import bisect
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.stats import rankdata, spearmanr

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent / 'recompute_q4.json'
Q4 = ROOT / 'output/s6/gs_quality_q4'
ATTEMPT = Q4 / 'attempts/attempt_20261101T012021Z'
S4 = ROOT / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z'
RUN = S4 / 'ctl_s0'
CKPT = RUN / 'terminal_checkpoint/terminal_002359.pth'
Q3_TABLE = ROOT / 'output/s6/gs_quality_q3/quality_table.csv'
MANIFEST = Q4 / 'inputs/camera_manifest.json'
EXPECTED_SHA = '0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521'
PROGRESS_BINS = ((0.0, 35.0), (35.0, 70.0), (70.0, 105.0), (105.0, 140.0))


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load_csv(path):
    with open(path, newline='') as stream:
        return list(csv.DictReader(stream))


def fl(value):
    return float(value) if value not in (None, '') else None


def q(values, p):
    return float(np.percentile(np.asarray(values, dtype=np.float64), p))


def describe(values):
    v = np.asarray(values, dtype=np.float64)
    return dict(n=int(v.size), mean=float(v.mean()), median=float(np.median(v)),
                min=float(v.min()), max=float(v.max()),
                p10=float(np.percentile(v, 10)), p25=float(np.percentile(v, 25)),
                p75=float(np.percentile(v, 75)), p90=float(np.percentile(v, 90)),
                std=float(v.std(ddof=0)))


def pooled_psnr(rows):
    sse = sum(float(r['sse_rgb']) for r in rows)
    n = sum(int(r['n_elements']) for r in rows)
    return float(-10.0 * math.log10(max(sse / n, 1e-12)))


def agg(rows):
    if not rows:
        return dict(n=0)
    return dict(
        n=len(rows),
        psnr_mean=float(np.mean([float(r['psnr']) for r in rows])),
        psnr_median=float(np.median([float(r['psnr']) for r in rows])),
        psnr_pooled=pooled_psnr(rows),
        psnr_min=float(np.min([float(r['psnr']) for r in rows])),
        psnr_max=float(np.max([float(r['psnr']) for r in rows])),
        ssim_mean=float(np.mean([float(r['ssim']) for r in rows])),
        alpha_mean=float(np.mean([float(r['alpha_mean']) for r in rows])),
        alpha_p10_mean=float(np.mean([float(r['alpha_p10']) for r in rows])),
        alpha_p50_mean=float(np.mean([float(r['alpha_p50']) for r in rows])),
        alpha_p90_mean=float(np.mean([float(r['alpha_p90']) for r in rows])),
        alpha_lt_0_5_frac_mean=float(np.mean([float(r['alpha_lt_0_5_frac']) for r in rows])),
        alpha_lt_0_5_frac_max=float(np.max([float(r['alpha_lt_0_5_frac']) for r in rows])),
        alpha_p10_min=float(np.min([float(r['alpha_p10']) for r in rows])),
        radii_positive_mean=float(np.mean([float(r['radii_positive']) for r in rows])),
        radii_positive_min=int(np.min([int(r['radii_positive']) for r in rows])),
        radii_positive_max=int(np.max([int(r['radii_positive']) for r in rows])),
        rgb_std_mean=float(np.mean([float(r['rgb_std']) for r in rows])),
        rgb_std_min=float(np.min([float(r['rgb_std']) for r in rows])),
        rgb_std_max=float(np.max([float(r['rgb_std']) for r in rows])),
    )


def by_progress(rows):
    out = {}
    for lo, hi in PROGRESS_BINS:
        bucket = [r for r in rows if (lo <= float(r['source_progress_sec']) < hi)
                  or (hi == 140.0 and float(r['source_progress_sec']) == 140.0)]
        out['%g_%g' % (lo, hi)] = agg(bucket)
    return out


def main():
    out = {}
    out['schema'] = 'gs-q4-review-recompute-v1'
    out['inputs'] = {
        'checkpoint': {'path': str(CKPT), 'sha256': sha256(CKPT)},
        'per_camera': {'path': str(ATTEMPT / 'per_camera.csv'),
                       'sha256': sha256(ATTEMPT / 'per_camera.csv')},
        'summary': {'path': str(ATTEMPT / 'summary.json'),
                    'sha256': sha256(ATTEMPT / 'summary.json')},
        'analysis_summary': {'path': str(Q4 / 'analysis/analysis_summary.json'),
                             'sha256': sha256(Q4 / 'analysis/analysis_summary.json')},
        'events': {'path': str(RUN / 'r4/events.jsonl'),
                   'sha256': sha256(RUN / 'r4/events.jsonl')},
        'lifecycle': {'path': str(RUN / 'model/frame_lifecycle.csv'),
                      'sha256': sha256(RUN / 'model/frame_lifecycle.csv')},
        'camera_manifest': {'path': str(MANIFEST), 'sha256': sha256(MANIFEST)},
        'q3_table': {'path': str(Q3_TABLE), 'sha256': sha256(Q3_TABLE)},
        'task_diff': {'path': str(Q4 / 'task.diff'), 'sha256': sha256(Q4 / 'task.diff')},
    }
    out['checkpoint_sha_matches_expected'] = (
        out['inputs']['checkpoint']['sha256'] == EXPECTED_SHA)

    # ------------------------------------------------------------------ render
    rows = load_csv(ATTEMPT / 'per_camera.csv')
    assert len(rows) == 434, len(rows)
    eval_rows = [r for r in rows if r['split'] == 'eval']
    train_rows = [r for r in rows if r['split'] == 'train']
    summary = json.loads((ATTEMPT / 'summary.json').read_text())
    out['render'] = {
        'rows': len(rows),
        'eval': agg(eval_rows),
        'train': agg(train_rows),
        'eval_by_progress': by_progress(eval_rows),
        'train_by_progress': by_progress(train_rows),
        'summary_eval': summary['eval'],
        'summary_train': summary['train'],
        'all_errors_empty': all(r['error'] == '' for r in rows),
        'unique_train_uid': len({int(r['uid']) for r in train_rows}),
        'unique_eval_ordinal': len({int(r['ordinal']) for r in eval_rows}),
        'unique_train_image_md5': len({r['image_md5'] for r in train_rows}),
        'unique_eval_image_md5': len({r['image_md5'] for r in eval_rows}),
        'n_gaussians_values': sorted({int(r['n_gaussians']) for r in rows}),
        'checkpoint_iteration_values': sorted({int(r['checkpoint_iteration']) for r in rows}),
    }
    # exact agreement with summary.json
    for key in ('psnr_mean', 'psnr_median', 'psnr_pooled', 'psnr_min', 'psnr_max',
                'ssim_mean', 'alpha_mean', 'alpha_lt_0_5_frac_mean',
                'radii_positive_mean', 'rgb_std_mean'):
        out['render']['match_%s' % key] = (
            abs(out['render']['eval'][key] - summary['eval'][key]) < 1e-12
            and abs(out['render']['train'][key] - summary['train'][key]) < 1e-12)
    # by-progress match
    bp = {'eval': by_progress(eval_rows), 'train': by_progress(train_rows)}
    out['render']['by_progress_matches_summary'] = all(
        abs(bp[split][bucket][key] - summary['%s_by_progress' % split][bucket][key]) < 1e-12
        for split in ('eval', 'train') for bucket in bp[split]
        for key in ('n', 'psnr_mean', 'psnr_pooled', 'psnr_median', 'ssim_mean',
                    'alpha_mean', 'alpha_lt_0_5_frac_mean', 'radii_positive_mean',
                    'rgb_std_mean'))

    # progress definition consistency: header/source time vs bag-progress field
    manifest = json.loads(MANIFEST.read_text())
    origin = float(manifest['bag']['origin_sec'])
    out['progress_definition'] = {
        'bag_origin_sec': origin,
        'eval_max_abs_source_time_minus_origin_minus_progress': float(max(
            abs(float(e['source_time']) - origin - float(e['source_progress_sec']))
            for e in manifest['eval'])),
        'train_max_abs_source_time_minus_origin_minus_progress': float(max(
            abs(float(e['source_time']) - origin - float(e['source_progress_sec']))
            for e in manifest['train'])),
    }

    # --------------------------------------------------------------- Q3 check
    q3 = {int(r['ordinal']): r for r in load_csv(Q3_TABLE)}
    deltas = []
    for r in eval_rows:
        o = int(r['ordinal'])
        deltas.append((o, float(r['psnr']) - float(q3[o]['psnr']),
                       r['image_md5'] == q3[o]['image_md5']))
    q3_other = {'ssim': [], 'mse_rgb': [], 'sse_rgb': []}
    for r in eval_rows:
        o = int(r['ordinal'])
        for key in q3_other:
            q3_other[key].append(abs(float(r[key]) - float(q3[o][key])))
    out['q3_crosscheck'] = {
        'n': len(deltas),
        'identity_matches': sum(1 for _, _, m in deltas if m),
        'max_abs_psnr_delta': float(max(abs(d) for _, d, _ in deltas)),
        'max_abs_ssim_delta': float(max(q3_other['ssim'])),
        'max_abs_mse_delta': float(max(q3_other['mse_rgb'])),
        'max_abs_sse_delta': float(max(q3_other['sse_rgb'])),
        'all_within_1e_4': all(abs(d) <= 1e-4 for _, d, _ in deltas),
        'exact_zero': all(d == 0.0 for _, d, _ in deltas)
        and all(max(v) == 0.0 for v in q3_other.values()),
    }

    # --------------------------------------------------------------- identity
    eval_md5 = {r['image_md5'] for r in eval_rows}
    train_md5 = {r['image_md5'] for r in train_rows}
    lifecycle = load_csv(RUN / 'model/frame_lifecycle.csv')
    life_train = {int(r['frame_uid']): r for r in lifecycle if r['split'] == 'train'}
    man_train = {int(e['uid']): e for e in manifest['train']}
    out['identity'] = {
        'manifest_eval': len(manifest['eval']),
        'manifest_train': len(manifest['train']),
        'manifest_missing': len(manifest.get('missing', [])),
        'lifecycle_train_rows': len(life_train),
        'train_uid_set_equals_lifecycle': set(man_train) == set(life_train),
        'train_md5_set_equals_lifecycle': (
            {e['image_md5'] for e in manifest['train']}
            == {r['image_md5'] for r in life_train.values()}),
        'eval_train_md5_intersection': sorted(eval_md5 & train_md5),
        'eval_online_admission_counts': dict(Counter(
            e.get('online_admission') for e in manifest['eval'])),
        'eval_admitted_are_lifecycle_test': sum(
            1 for e in manifest['eval']
            if e.get('online_admission') == 'admitted_test'
            and e['image_md5'] in {x['image_md5'] for x in lifecycle if x['split'] == 'test'}),
        'manifest_train_uid_equals_per_camera': (
            set(man_train) == {int(r['uid']) for r in train_rows}),
        'manifest_train_md5_equals_per_camera': (
            {e['image_md5'] for e in manifest['train']}
            == {r['image_md5'] for r in train_rows}),
    }

    # verify image bytes / md5 for all train + eval entries (CPU only)
    def md5_uint8(arr):
        return hashlib.md5(np.ascontiguousarray(np.asarray(arr, dtype=np.uint8)).tobytes()).hexdigest()

    bad_images = []
    for entry in manifest['eval'] + manifest['train']:
        with Image.open(entry['image_path']) as im:
            arr = np.asarray(im.convert('RGB'), dtype=np.uint8)
        if md5_uint8(arr) != entry['image_md5']:
            bad_images.append(dict(uid=entry.get('uid'), split=entry['split']))
    out['identity']['image_md5_mismatches'] = bad_images

    # SE(3) sanity and the actual scope of the R3-NPZ pose cross-check.
    pose_entries = manifest['eval'] + manifest['train']
    ortho_err = []
    dets = []
    finite = True
    for entry in pose_entries:
        w2c = np.asarray(entry['w2c'], dtype=np.float64)
        finite = finite and bool(np.isfinite(w2c).all())
        rot = w2c[:3, :3]
        ortho_err.append(float(np.max(np.abs(rot.T @ rot - np.eye(3)))))
        dets.append(float(np.linalg.det(rot)))
    r3_dir = RUN / 'model/tmr_r3/cameras'
    r3_files = sorted(r3_dir.glob('*.npz'))
    md5_to_entry = {e['image_md5']: e for e in pose_entries}
    r3_matched = []
    r3_bad_r = []
    r3_bad_t = []
    for path in r3_files:
        z = np.load(path, allow_pickle=True)
        meta = json.loads(str(z['meta']))
        entry = md5_to_entry.get(meta.get('image_md5'))
        if entry is None:
            continue
        w2c = np.asarray(entry['w2c'], dtype=np.float64)
        r3_matched.append(dict(r3_uid=int(meta['uid']), manifest_uid=int(entry.get('uid')),
                               split=entry['split']))
        if not np.allclose(w2c[:3, :3], np.asarray(z['R'], dtype=np.float64).T, atol=1e-5):
            r3_bad_r.append(int(meta['uid']))
        if not np.allclose(w2c[:3, 3], np.asarray(z['T'], dtype=np.float64), atol=1e-5):
            r3_bad_t.append(int(meta['uid']))
    out['identity']['pose'] = {
        'n': len(pose_entries),
        'all_finite': finite,
        'max_orthonormality_error': float(max(ortho_err)),
        'det_min': float(min(dets)),
        'det_max': float(max(dets)),
        'r3_npz_files': len(r3_files),
        'r3_npz_matched_by_image_md5': len(r3_matched),
        'r3_npz_matched_splits': dict(Counter(x['split'] for x in r3_matched)),
        'r3_npz_RT_mismatches': {'R': r3_bad_r, 'T': r3_bad_t},
        'scope_note': ('R3 NPZ covers only the online test-camera package; it matches '
                       '12 fixed-40 eval images by image_md5. The 394 train poses come '
                       'from the run pair_live.jsonl and have no R3 NPZ counterpart.'),
    }

    # ----------------------------------------------------------------- ledger
    events = [json.loads(line) for line in open(RUN / 'r4/events.jsonl') if line.strip()]
    accept = {e['occurrence_id']: e for e in events if e.get('stage') == 'accept_train'}
    occ_to_uid = {oid: int(e['frame_uid']) for oid, e in accept.items()}
    selected = [e for e in events if e.get('stage') == 'selected']
    completed = [e for e in events if e.get('stage') == 'optimizer_completed']
    criteria = [e for e in completed if e.get('completion_evidence') == 'cuda_event_synchronize'
                and e.get('finite_loss') is True and e.get('effective_gradient') is True]
    token_first = {}
    token_dups = 0
    for e in criteria:
        token = e.get('step_token')
        if token is None:
            continue
        if token in token_first:
            token_dups += 1
        else:
            token_first[token] = e
    valid = list(token_first.values())
    sel_by_uid = Counter()
    for e in selected:
        uid = occ_to_uid.get(e.get('occurrence_id'))
        if uid is not None:
            sel_by_uid[uid] += 1
    val_by_uid = Counter()
    participants_per_completion = Counter()
    for e in valid:
        parts = e.get('participant_occurrence_ids') or []
        participants_per_completion[len(parts)] += 1
        for oid in parts:
            uid = occ_to_uid.get(oid)
            if uid is not None:
                val_by_uid[uid] += 1
    completed_sel = {sid for e in valid for sid in (e.get('selection_event_ids') or [])}
    by_occ = defaultdict(list)
    for e in events:
        if e.get('occurrence_id'):
            by_occ[e['occurrence_id']].append(e)
    uncompleted = []
    for e in selected:
        if e['event_id'] in completed_sel:
            continue
        oid = e.get('occurrence_id')
        later = [x for x in by_occ.get(oid, [])
                 if int(x['monotonic_ns']) >= int(e['monotonic_ns'])]
        skips = [x for x in later if x.get('stage') == 'skip'
                 and x.get('iteration') == e.get('iteration')]
        if skips:
            klass = 'skipped'
        elif any(x.get('stage') == 'optimizer_completed'
                 and int(x['monotonic_ns']) > int(e['monotonic_ns']) for x in later):
            klass = 'unassociated_other_completion'
        else:
            klass = 'terminal_incomplete'
        uncompleted.append(dict(event_id=int(e['event_id']), uid=occ_to_uid.get(oid),
                                iteration=e.get('iteration'), klass=klass))
    reported = json.loads((Q4 / 'analysis/budget_global.json').read_text())
    out['ledger'] = {
        'accept_train_events': len(accept),
        'accept_unique_uids': len(set(occ_to_uid.values())),
        'accept_uids_equal_lifecycle': set(occ_to_uid.values()) == set(life_train),
        'selected_events': len(selected),
        'selected_unique_occurrences': len({e.get('occurrence_id') for e in selected}),
        'selected_uids': len(sel_by_uid),
        'selected_not_in_accept': len({e.get('occurrence_id') for e in selected} - set(accept)),
        'optimizer_completed_events': len(completed),
        'valid_all_criteria': len(criteria),
        'valid_unique_step_token': len(valid),
        'duplicate_step_tokens': token_dups,
        'participants_per_completion': dict(participants_per_completion),
        'valid_sum_over_participants': sum(val_by_uid.values()),
        'valid_uids': len(val_by_uid),
        'valid_not_in_accept': len({oid for e in valid
                                    for oid in (e.get('participant_occurrence_ids') or [])} - set(accept)),
        'frames_zero_selected': len(set(occ_to_uid.values()) - set(sel_by_uid)),
        'frames_zero_valid': len(set(occ_to_uid.values()) - set(val_by_uid)),
        'selected_not_completed': len([e for e in selected if e['event_id'] not in completed_sel]),
        'uncompleted': uncompleted,
        'uncompleted_by_class': dict(Counter(u['klass'] for u in uncompleted)),
        'selected_dist': describe([sel_by_uid.get(uid, 0) for uid in occ_to_uid.values()]),
        'valid_dist': describe([val_by_uid.get(uid, 0) for uid in occ_to_uid.values()]),
        'reported_matches': {
            'selected': reported['selected_events'] == len(selected),
            'valid': reported['valid_completions_unique_step_token'] == len(valid),
            'completed': reported['optimizer_completed_events'] == len(completed),
            'uncompleted': reported['uncompleted_selected'] == len(uncompleted),
        },
    }

    # per-uid budget table cross-check
    budget_rows = load_csv(Q4 / 'analysis/budget_per_train.csv')
    budget_mismatch = []
    for r in budget_rows:
        uid = int(r['uid'])
        if int(r['selected_count']) != sel_by_uid.get(uid, 0) or \
                int(r['valid_completed_count']) != val_by_uid.get(uid, 0):
            budget_mismatch.append(uid)
    out['ledger']['budget_table_mismatches'] = budget_mismatch
    out['ledger']['budget_table_rows'] = len(budget_rows)

    # ------------------------------------------------------------ neighborhood
    train_sorted = sorted(manifest['train'], key=lambda e: (e['source_time'], e['uid']))
    times = [e['source_time'] for e in train_sorted]
    neigh = []
    for entry in manifest['eval']:
        t = entry['source_time']
        lo = bisect.bisect_left(times, t - 2.0)
        hi = bisect.bisect_right(times, t + 2.0)
        nbrs = train_sorted[lo:hi]
        neigh.append(dict(
            ordinal=int(entry['ordinal']),
            n=len(nbrs),
            selected=sum(sel_by_uid.get(int(x['uid']), 0) for x in nbrs),
            valid=sum(val_by_uid.get(int(x['uid']), 0) for x in nbrs),
            uids=[int(x['uid']) for x in nbrs],
        ))
    reported_neigh = {int(r['ordinal']): r for r in load_csv(Q4 / 'analysis/eval_neighborhood.csv')}
    out['neighborhood'] = {
        'n_min': min(x['n'] for x in neigh),
        'n_max': max(x['n'] for x in neigh),
        'selected_min': min(x['selected'] for x in neigh),
        'selected_max': max(x['selected'] for x in neigh),
        'valid_min': min(x['valid'] for x in neigh),
        'valid_max': max(x['valid'] for x in neigh),
        'sum_over_40_windows_valid': sum(x['valid'] for x in neigh),
        'global_valid_updates': sum(val_by_uid.values()),
        'windows_overlap_check_sum_not_global': (
            sum(x['valid'] for x in neigh) != sum(val_by_uid.values())),
        'csv_mismatches': [x['ordinal'] for x in neigh
                           if int(reported_neigh[x['ordinal']]['neighbor_train_count']) != x['n']
                           or int(reported_neigh[x['ordinal']]['neighbor_selected_sum']) != x['selected']
                           or int(reported_neigh[x['ordinal']]['neighbor_valid_sum']) != x['valid']],
        'worst5': [x for x in neigh if x['ordinal'] in (32, 18, 6, 21, 33)],
    }

    # --------------------------------------------------------------- scatter
    sc_train = load_csv(Q4 / 'analysis/scatter_train.csv')
    sc_eval = load_csv(Q4 / 'analysis/scatter_eval.csv')
    x_train = np.array([int(r['valid_completed_count']) for r in sc_train], dtype=float)
    y_train = np.array([float(r['psnr']) for r in sc_train], dtype=float)
    x_eval = np.array([int(r['neighbor_valid_sum']) for r in sc_eval], dtype=float)
    y_eval = np.array([float(r['psnr']) for r in sc_eval], dtype=float)

    def corr(x, y):
        return dict(
            n=int(len(x)),
            pearson=float(np.corrcoef(x, y)[0, 1]),
            spearman_scipy=float(spearmanr(x, y).correlation),
            x_distinct=int(len(set(x.tolist()))),
            y_distinct=int(len(set(y.tolist()))),
            x_ties=int(len(x) - len(set(x.tolist()))),
            y_ties=int(len(y) - len(set(y.tolist()))),
        )

    def partial_pearson(x, y, z):
        design = np.column_stack([np.ones(len(z)), z])
        rx = x - design @ np.linalg.lstsq(design, x, rcond=None)[0]
        ry = y - design @ np.linalg.lstsq(design, y, rcond=None)[0]
        return float(np.corrcoef(rx, ry)[0, 1])

    def ranks(a):
        # average ranks, tie-aware
        return rankdata(a, method='average')

    def bins(x, y, z):
        out_bins = {}
        for lo, hi in ((0.0, 35.0), (35.0, 70.0), (70.0, 105.0), (105.0, 141.0)):
            mask = (z >= lo) & (z < hi)
            if mask.sum() > 3:
                out_bins['%g_%g' % (lo, hi)] = dict(
                    n=int(mask.sum()),
                    pearson=float(np.corrcoef(x[mask], y[mask])[0, 1]),
                    spearman=float(spearmanr(x[mask], y[mask]).correlation),
                    x_min=float(x[mask].min()), x_max=float(x[mask].max()))
        return out_bins

    z_train = np.array([float(r['source_progress_sec']) for r in sc_train])
    z_eval = np.array([float(r['source_progress_sec']) for r in sc_eval])
    out['scatter'] = {
        'train': corr(x_train, y_train),
        'eval': corr(x_eval, y_eval),
        'confounding_descriptive': {
            'train_partial_pearson_given_progress': partial_pearson(x_train, y_train, z_train),
            'eval_partial_pearson_given_progress': partial_pearson(x_eval, y_eval, z_eval),
            'train_partial_spearman_given_progress': partial_pearson(
                ranks(x_train), ranks(y_train), ranks(z_train)),
            'eval_partial_spearman_given_progress': partial_pearson(
                ranks(x_eval), ranks(y_eval), ranks(z_eval)),
            'train_corr_x_progress': float(np.corrcoef(x_train, z_train)[0, 1]),
            'eval_corr_x_progress': float(np.corrcoef(x_eval, z_eval)[0, 1]),
            'train_within_bins': bins(x_train, y_train, z_train),
            'eval_within_bins': bins(x_eval, y_eval, z_eval),
            'note': ('partial correlation only removes a linear source-progress term; '
                     'view content, visibility and map coverage remain confounded.'),
        },
        'train_csv_equals_budget_table': (
            [r['uid'] for r in sc_train] == [r['uid'] for r in budget_rows]
            and all(a['valid_completed_count'] == b['valid_completed_count']
                    and a['psnr'] == b['psnr'] for a, b in zip(sc_train, budget_rows))),
        'eval_csv_equals_neighborhood': (
            [r['ordinal'] for r in sc_eval] == [r['ordinal'] for r in reported_neigh.values()]
            and all(a['neighbor_valid_sum'] == b['neighbor_valid_sum']
                    and a['psnr'] == b['psnr'] for a, b in zip(sc_eval, reported_neigh.values()))),
        'reported_analysis_correlations': json.loads(
            (Q4 / 'analysis/analysis_summary.json').read_text())['correlations'],
    }

    # ------------------------------------------------------------- checkpoint
    import torch
    payload = torch.load(str(CKPT), map_location='cpu', weights_only=False)
    fields = payload[0]
    iteration = int(payload[1])
    scale = fields[4].detach().cpu().numpy().astype(np.float64)
    opacity = torch.sigmoid(fields[6].detach().cpu()).numpy().astype(np.float64).ravel()
    radii = fields[7].detach().cpu().numpy().astype(np.float64).ravel()
    xyz = fields[1].detach().cpu().numpy().astype(np.float64)
    exp_scale = np.exp(scale)
    mean_axis = exp_scale.mean(axis=1)
    max_axis = exp_scale.max(axis=1)
    any_axis = (exp_scale > 2.0).any(axis=1)
    stats = json.loads((Q4 / 'analysis/checkpoint_stats.json').read_text())
    cfg = json.loads((RUN / 'slam_cfg.json').read_text())
    out['checkpoint'] = {
        'iteration': iteration,
        'n_gaussians': int(xyz.shape[0]),
        'field_count': len(fields),
        'field_order': ('active_sh_degree, xyz, features_dc, features_rest, scaling, '
                        'rotation, opacity, max_radii2D, xyz_gradient_accum, denom, '
                        'optimizer, spatial_lr_scale, stats'),
        's4_cfg': {k: cfg.get(k) for k in (
            'iterations', 'opacity_reset_interval', 'opacity_reset_value',
            'densify_from_iter', 'densification_interval', 'window_size',
            'depth_ratio')},
        'scaling_shape': list(scale.shape),
        'opacity_shape': list(fields[6].shape),
        'max_radii2D_shape': list(fields[7].shape),
        'scaling_is_log_scale': True,
        'exp_scale_axis0': describe(exp_scale[:, 0]),
        'exp_scale_axis1': describe(exp_scale[:, 1]),
        'scale_area': describe(exp_scale[:, 0] * exp_scale[:, 1]),
        'frac_mean_axis_gt_0_5m': float((mean_axis > 0.5).mean()),
        'frac_mean_axis_gt_2m': float((mean_axis > 2.0).mean()),
        'frac_max_axis_gt_2m': float((max_axis > 2.0).mean()),
        'frac_any_axis_gt_2m': float(any_axis.mean()),
        'opacity': describe(opacity),
        'frac_opacity_lt_0_5': float((opacity < 0.5).mean()),
        'frac_opacity_eq_0_1': float(np.isclose(opacity, 0.1, atol=1e-6).mean()),
        'joint_scale_opacity': {
            'spearman_mean_axis_vs_opacity': float(spearmanr(mean_axis, opacity).correlation),
            'large_gt_0_5m': {
                'n': int((mean_axis > 0.5).sum()),
                'opacity_median': float(np.median(opacity[mean_axis > 0.5])),
                'opacity_lt_0_5_frac': float((opacity[mean_axis > 0.5] < 0.5).mean()),
            },
            'large_gt_2m': {
                'n': int((mean_axis > 2.0).sum()),
                'opacity_median': float(np.median(opacity[mean_axis > 2.0])),
                'opacity_lt_0_5_frac': float((opacity[mean_axis > 2.0] < 0.5).mean()),
            },
            'small_le_0_5m': {
                'n': int((mean_axis <= 0.5).sum()),
                'opacity_median': float(np.median(opacity[mean_axis <= 0.5])),
                'opacity_lt_0_5_frac': float((opacity[mean_axis <= 0.5] < 0.5).mean()),
            },
            'frac_all_gt_2m_and_opacity_lt_0_5': float(
                ((mean_axis > 2.0) & (opacity < 0.5)).mean()),
        },
        'scale_area_gt_10m2_frac': float((exp_scale[:, 0] * exp_scale[:, 1] > 10.0).mean()),
        'scale_area_gt_100m2_frac': float((exp_scale[:, 0] * exp_scale[:, 1] > 100.0).mean()),
        'max_radii2D_px': describe(radii),
        'frac_max_radii2D_gt_240': float((radii > 240).mean()),
        'frac_max_radii2D_gt_1000': float((radii > 1000).mean()),
        'xyz_extent_m': [float(v) for v in (xyz.max(axis=0) - xyz.min(axis=0))],
        'reported_matches_tol_1e_6': {
            'scale_axis_x_median': abs(stats['scale_axis_x']['median'] - float(np.median(exp_scale[:, 0]))) < 1e-6,
            'scale_axis_x_max': abs(stats['scale_axis_x']['max'] - float(exp_scale[:, 0].max())) < 1e-5,
            'opacity_p90': abs(stats['opacity']['p90'] - float(np.percentile(opacity, 90))) < 1e-6,
            'frac_scale_gt_2m': abs(stats['frac_scale_gt_2m'] - float((mean_axis > 2.0).mean())) < 1e-6,
            'opacity_median': abs(stats['opacity']['median'] - float(np.median(opacity))) < 1e-6,
            'max_radii2D_max': abs(stats['max_radii2D_px']['max'] - float(radii.max())) < 1e-6,
        },
        'float32_vs_float64_note': ('Coder table computed exp/median on float32 tensors; '
                                    'this recompute uses float64, so the last digits differ '
                                    'by <1e-6 relative to the reported values.'),
    }

    # ------------------------------------------------------------ subset PNGs
    subset_dir = ATTEMPT / 'subset'
    pngs = sorted(subset_dir.glob('*.png'))
    pairs = json.loads((subset_dir / 'subset_pairs.json').read_text())
    # alpha / normal panels: 14 px banner at top, panel size 320x254
    alpha_normals = []
    for tag in sorted({p.name.split('_alpha.png')[0] for p in pngs if p.name.endswith('_alpha.png')}):
        alpha_im = Image.open(subset_dir / (tag + '_alpha.png')).convert('L')
        alpha_arr = np.asarray(alpha_im, dtype=np.uint8)[14:, :]
        normal_im = Image.open(subset_dir / (tag + '_normal.png')).convert('RGB')
        normal_arr = np.asarray(normal_im, dtype=np.uint8)[14:, :, :]
        # encoded normal: (n+1)/2*255 ; decode back to [-1,1]
        n = normal_arr.astype(np.float64) / 255.0 * 2.0 - 1.0
        valid = alpha_arr > 127  # alpha >= 0.5
        norm = np.linalg.norm(n, axis=2)
        alpha_normals.append(dict(
            tag=tag,
            alpha_min_uint8=int(alpha_arr.min()),
            alpha_mean=float(alpha_arr.mean() / 255.0),
            alpha_below_0_5_frac=float((alpha_arr < 128).mean()),
            normal_valid_pixels=int(valid.sum()),
            normal_invalid_pixels=int((~valid).sum()),
            normal_norm_valid_mean=float(norm[valid].mean()),
            normal_norm_valid_p99=float(np.percentile(norm[valid], 99)),
            normal_norm_gt_1_01_frac=float((norm[valid] > 1.01).mean()),
            normal_exact_gray_frac=float(np.all(normal_arr == 128, axis=2).mean()),
            normal_invalid_exact_gray_frac=(
                float(np.all(normal_arr[~valid] == 128, axis=2).mean()) if (~valid).any() else None),
        ))
    out['subset'] = {
        'png_count': len(pngs),
        'alpha_count': len([p for p in pngs if p.name.endswith('_alpha.png')]),
        'normal_count': len([p for p in pngs if p.name.endswith('_normal.png')]),
        'montage_count': len([p for p in pngs if p.name.endswith('_montage.png')]),
        'train_uid_count': len({p.name.split('_')[1] for p in pngs if p.name.startswith('train_')}),
        'eval_ordinal_count': len({p.name.split('_')[1] for p in pngs if p.name.startswith('eval_')}),
        'pairs': pairs,
        'alpha_normal_panels': alpha_normals,
    }

    # --------------------------------------------------------------- attempts
    attempt_dirs = sorted(p.name for p in (Q4 / 'attempts').iterdir() if p.is_dir())
    out['attempts'] = {
        'dirs': attempt_dirs,
        'count': len(attempt_dirs),
        'exit_code': (ATTEMPT / 'exit_code.txt').read_text().strip(),
        'stderr_bytes': (ATTEMPT / 'stderr.log').stat().st_size,
        'elapsed_sec': summary['elapsed_sec'],
        'started_utc': (ATTEMPT / 'started_utc.txt').read_text().strip(),
        'finished_utc': (ATTEMPT / 'finished_utc.txt').read_text().strip(),
        'per_camera_rows': len(rows),
        'counts': summary['counts'],
        'extraction_log': json.loads((Q4 / 'inputs/extraction_log.json').read_text()),
    }

    OUT.write_text(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False) + '\n')
    print(json.dumps({k: out[k] for k in
                      ('checkpoint_sha_matches_expected', 'render', 'q3_crosscheck',
                       'identity', 'ledger', 'neighborhood', 'scatter', 'attempts')},
                     indent=2, sort_keys=True, ensure_ascii=False)[:12000])


if __name__ == '__main__':
    main()
