#!/usr/bin/env python3
"""OXF-DOMAIN: read-only CPU diagnostics for the frozen Oxford OXF-ENTRY run.

Separates the processed-domain score (official NVS GT) from the raw-virtual
domain, checks the saved training input against the raw source, and relates the
87 admitted gradient cameras to the 128 fixed-prediction test cameras.

No GPU, no ROS, no network, no model/pose/ROI/original-metric edits.  Outputs
only derived tables under ``output/.../diagnostics/oxf_domain/``.

    python cross_dataset/oxford_spires/oxf_domain/oxf_domain_diagnostics.py
"""
import argparse
import csv
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
OX = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires')
RUN = os.path.join(OX, 'runs', '20261113T_oxford_user_entry_global8')
ATTEMPT = os.path.join(RUN, 'attempts', '20261117T_oxf_entry_compensation1')
EVAL = os.path.join(ATTEMPT, 'eval_o2')
PREP = os.path.join(ATTEMPT, 'eval_prep')
MANIFEST = os.path.join(PREP, 'manifest_official_cam0_128.json')
ADMITTED = os.path.join(PREP, 'admitted_train.json')
REFERENCES = os.path.join(PREP, 'references.json')
PER_IMAGE = os.path.join(EVAL, 'per_image.csv')
RENDERS = os.path.join(EVAL, 'renders')
REPLAY = os.path.join(RUN, 'replay')
OUT = os.path.join(OX, 'diagnostics', 'oxf_domain')
RAW = os.path.join(OUT, 'raw_virtual')

NEAR_BLACK_MAX = 8.0 / 255.0
N_PIXELS = 320 * 240
JOINT_DIST_M = 10.0
JOINT_ANGLE_DEG = 30.0
DIST_BINS = (2.0, 5.0, 10.0)
ANGLE_BINS = (15.0, 30.0, 60.0)


# ── pure helpers (fixture-testable) ────────────────────────────────────────
def psnr_db(pred, gt):
    pred = np.asarray(pred, dtype=np.float64)
    gt = np.asarray(gt, dtype=np.float64)
    mse = float(np.mean((pred - gt) ** 2))
    if mse <= 0.0:
        return float('inf')
    return float(10.0 * math.log10(1.0 / mse))


def render_psnr(sse, n_elements):
    """Original metric definition used by per_image.csv (sse over all elements)."""
    mse = float(sse) / float(n_elements)
    return 10.0 * math.log10(1.0 / mse)


def domain_verdict(deltas):
    """Prereg thresholds: median >=3 dB and majority positive -> supported."""
    if not deltas:
        return {'median_delta_db': None, 'positive_fraction': None,
                'verdict': 'no_pairs'}
    arr = np.asarray(deltas, dtype=np.float64)
    median = float(np.median(arr))
    majority = float(np.mean(arr > 0.0))
    if median >= 3.0 and majority > 0.5:
        verdict = 'supported'
    elif median < 1.0:
        verdict = 'weak'
    else:
        verdict = 'undetermined'
    return {'median_delta_db': median, 'positive_fraction': majority,
            'n_pairs': int(arr.size), 'verdict': verdict}


def jacobian_joint_min(dist_row, angle_row, joint_mask):
    """Per-column joint coverage: same gradient camera j must satisfy both."""
    covered = []
    for k in range(dist_row.shape[0]):
        ok = np.where(joint_mask[:, k])[0]
        covered.append(int(ok[0]) if ok.size else None)
    return covered


def angle_between_axes(a, b):
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    return float(np.degrees(np.arccos(np.clip(float(a @ b), -1.0, 1.0))))


def bin_counts(values, edges):
    values = np.asarray(values, dtype=np.float64)
    out = []
    lo = 0.0
    for edge in edges:
        out.append({'range': '[%g,%g)' % (lo, edge),
                    'n': int(np.sum((values >= lo) & (values < edge)))})
        lo = edge
    out.append({'range': '[%g,inf)' % edges[-1],
                'n': int(np.sum(values >= edges[-1]))})
    return out


def spearman(x, y):
    from scipy.stats import spearmanr
    res = spearmanr(np.asarray(x, dtype=np.float64),
                    np.asarray(y, dtype=np.float64))
    return {'rho': float(res.statistic), 'p': float(res.pvalue),
            'n': int(len(x))}


# ── loaders ────────────────────────────────────────────────────────────────
def load_eval_helpers():
    path = os.path.join(ROOT, 'cross_dataset', 'oxford_spires',
                        'oxford_eval_run.py')
    spec = importlib.util.spec_from_file_location('_oxf_eval_run', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_png(path):
    from PIL import Image
    img = np.asarray(Image.open(path).convert('RGB'), dtype=np.float64) / 255.0
    return img  # HWC


def camera_center(w2c):
    m = np.asarray(w2c, dtype=np.float64)
    R, t = m[:3, :3], m[:3, 3]
    return -R.T @ t


def optical_axis(w2c):
    m = np.asarray(w2c, dtype=np.float64)
    return m[:3, :3].T @ np.array([0.0, 0.0, 1.0])


def transform_axis(axis, ref):
    """Rotate an optical axis with the reviewed Sim3 *rotation only*.

    Directions are compared in the online/metric gauge; the Sim3 scale and
    translation act on centres, not on unit axes.  ``official_to_online`` maps
    official -> online, so the row-vector form is ``axis @ R.T``.
    """
    R = np.asarray(ref['R'], dtype=np.float64)
    a = np.asarray(axis, dtype=np.float64)
    return R @ a


def rotation_angle_deg(R):
    R = np.asarray(R, dtype=np.float64)
    c = (np.trace(R) - 1.0) / 2.0
    return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))


def apply_sim3(points, ref):
    s = float(ref['scale'])
    R = np.asarray(ref['R'], dtype=np.float64)
    t = np.asarray(ref['t'], dtype=np.float64)
    return s * (np.asarray(points) @ R.T) + t


def load_per_image():
    rows = {}
    with open(PER_IMAGE) as fh:
        for row in csv.DictReader(fh):
            rows[row['uid']] = row
    return rows


def load_train_picks():
    path = os.path.join(OUT, 'train_uid_picks.json')
    if os.path.exists(path):
        return json.load(open(path))
    return []


def replay_images_by_uid():
    rows = [json.loads(l) for l in open(os.path.join(REPLAY, 'manifest.jsonl'))]
    out = {}
    for row in rows:
        if row.get('type') != 'keyframe':
            continue
        with np.load(os.path.join(REPLAY, row['path'])) as d:
            out[str(d['oxford_source_uid'])] = {
                'image': d['image'],
                'header_ts': float(d['header_ts']),
            }
    return out


def raw_virtual(uid):
    path = os.path.join(RAW, uid.replace(':', '_') + '.npz')
    if not os.path.exists(path):
        return None
    with np.load(path) as d:
        # The bag reader stores the OpenCV BGR decode; the training input and
        # the saved PNGs are RGB.  This is a colour-order convention fix, not
        # an interpolation change.
        return d['virtual'][:, :, ::-1], float(d['header_stamp'])


# ── main analysis ──────────────────────────────────────────────────────────
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=OUT)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)

    eval_mod = load_eval_helpers()
    manifest = json.load(open(MANIFEST))
    entries = manifest['entries']
    by_uid = {e['uid']: e for e in entries}
    per_image = load_per_image()
    refs = json.load(open(REFERENCES))
    admitted = json.load(open(ADMITTED))['entries']
    picks = load_train_picks()
    replay = replay_images_by_uid()

    # 1) exact UID coverage of the raw source (no neighbour substitution).
    coverage = []
    for e in entries:
        raw = raw_virtual(e['uid'])
        coverage.append({
            'uid': e['uid'], 'split': e['split'],
            'source_time': e['source_time'],
            'raw_present': raw is not None,
            'render_present': os.path.exists(
                os.path.join(RENDERS, '%s_%s.png' % (e['split'], e['uid']))),
        })
    n_raw = sum(1 for c in coverage if c['raw_present'])
    missing = [c['uid'] for c in coverage if not c['raw_present']]
    with open(os.path.join(args.out, 'uid_coverage.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(coverage[0]))
        w.writeheader()
        w.writerows(coverage)

    # 2) three real training UIDs: raw virtual input vs saved training input.
    input_checks = []
    for pick in picks:
        uid = pick['uid']
        raw = raw_virtual(uid)
        saved = replay.get(uid)
        rec = {'role': pick['role'], 'uid': uid,
               'source_ts': pick['source_ts'],
               'raw_present': raw is not None,
               'saved_present': saved is not None}
        if raw is not None and saved is not None:
            a = np.asarray(raw[0], dtype=np.int16)
            b = np.asarray(saved['image'], dtype=np.int16)
            diff = np.abs(a - b)
            rec.update({
                'shape_equal': list(a.shape) == list(b.shape),
                'uint8_maxdiff': int(diff.max()),
                'normalized_meanabs': float(diff.mean() / 255.0),
                'maxdiff_limit': 2,
                'meanabs_limit': 0.25 / 255.0,
                'passes': bool(diff.max() <= 2 and
                               (diff.mean() / 255.0) <= 0.25 / 255.0),
            })
        input_checks.append(rec)

    # 2b) hand over images/diffs when the input gate fails (no tuning).
    from PIL import Image
    diff_dir = os.path.join(args.out, 'raw_input_diffs')
    os.makedirs(diff_dir, exist_ok=True)
    for rec in input_checks:
        if not (rec.get('raw_present') and rec.get('saved_present')):
            continue
        uid = rec['uid']
        raw = raw_virtual(uid)[0]
        saved = replay[uid]['image']
        diff = np.abs(raw.astype(np.int16) - saved.astype(np.int16))
        stack = np.concatenate([raw, saved, np.clip(diff * 4, 0, 255).astype(np.uint8)],
                               axis=1)
        Image.fromarray(stack).save(os.path.join(
            diff_dir, '%s_%s.png' % (rec['role'], uid.replace(':', '_'))))

    # 3) CPU recomputation of the processed-domain metric from the saved PNG.
    recomputed = []
    for e in entries:
        uid = e['uid']
        row = per_image[uid]
        gt, valid = eval_mod._resample_official_to_virtual(e)
        png_path = os.path.join(RENDERS, '%s_%s.png' % (e['split'], uid))
        pred = load_png(png_path)
        pred_t = pred.transpose(2, 0, 1)
        psnr = psnr_db(pred_t, gt.numpy())
        ssim = float(eval_mod._strict_ssim(
            __import__('torch').from_numpy(pred_t).float(),
            gt.float()))
        gt_hwc = gt.numpy().transpose(1, 2, 0)
        sq = (pred - gt_hwc) ** 2
        full_sse = float(np.sum(sq))
        nb_pred = np.max(pred, axis=2) < NEAR_BLACK_MAX
        nb_gt = np.max(gt_hwc, axis=2) < NEAR_BLACK_MAX
        sse_black_pred = float(np.sum(sq[nb_pred]))
        sse_black_gt = float(np.sum(sq[nb_gt]))
        recomputed.append({
            'uid': uid, 'split': e['split'],
            'psnr_cpu': psnr,
            'psnr_original': float(row['psnr_db']),
            'psnr_absdiff': abs(psnr - float(row['psnr_db'])),
            'ssim_cpu': ssim,
            'ssim_original': float(row['strict_ssim_full_window']),
            'sse_cpu': full_sse, 'sse_original': float(row['sse_rgb']),
            'n_elements': int(row['n_elements']),
            'near_black_pixels_render': int(nb_pred.sum()),
            'near_black_fraction_render': float(nb_pred.mean()),
            'near_black_sse_share_render': (sse_black_pred / full_sse)
            if full_sse > 0 else None,
            'near_black_pixels_official': int(nb_gt.sum()),
            'near_black_fraction_official': float(nb_gt.mean()),
            'near_black_sse_share_official': (sse_black_gt / full_sse)
            if full_sse > 0 else None,
            'raw_present': raw_virtual(uid) is not None,
        })
    max_psnr_diff = max(r['psnr_absdiff'] for r in recomputed)
    over_tol = [r['uid'] for r in recomputed if r['psnr_absdiff'] > 0.01]
    worst = max(recomputed, key=lambda r: r['psnr_absdiff'])

    # 4) paired raw-virtual vs processed GT for the same saved PNG.
    paired = []
    for e in entries:
        uid = e['uid']
        raw = raw_virtual(uid)
        if raw is None:
            continue
        rec = next(r for r in recomputed if r['uid'] == uid)
        png = load_png(os.path.join(RENDERS, '%s_%s.png' % (e['split'], uid)))
        raw_img = np.asarray(raw[0], dtype=np.float64) / 255.0
        psnr_raw = psnr_db(png, raw_img)
        paired.append({
            'uid': uid, 'split': e['split'],
            'psnr_processed': rec['psnr_cpu'],
            'psnr_raw': psnr_raw,
            'delta_db': psnr_raw - rec['psnr_cpu'],
            'diagnostic_only': 1,
            'verdict': 'not_measured',
        })
    raw_ok = all(c.get('passes') for c in input_checks) and bool(input_checks)
    proc_ok = bool(max_psnr_diff <= 0.01)
    diag = domain_verdict([r['delta_db'] for r in paired])
    if raw_ok and proc_ok:
        verdict = dict(diag)
        verdict.update(status='measured', attributable=True,
                       gates={'raw_input': True, 'processed_correspondence': True})
    else:
        # A failed correspondence gate can never produce a weak/supported
        # verdict; keep the numbers only as failed-gate diagnostics.
        verdict = {
            'verdict': 'not_measured',
            'status': 'blocked',
            'attributable': False,
            'gates': {'raw_input': bool(raw_ok),
                      'processed_correspondence': bool(proc_ok)},
            'blocked_gates': [name for name, ok in
                              (('raw_input', raw_ok),
                               ('processed_correspondence', proc_ok)) if not ok],
            'diagnostic_median_delta_db': diag['median_delta_db'],
            'diagnostic_positive_fraction': diag['positive_fraction'],
            'diagnostic_n_pairs': diag['n_pairs'],
            'blocked_reason': 'at least one correspondence gate failed; the '
                              'paired delta is failed-gate diagnostic history '
                              'and no domain conclusion is drawn',
        }

    # 5) geometry: 87 admitted gradient cameras vs 128 fixed test cameras.
    grad_centers = np.array([camera_center(a['w2c']) for a in admitted])
    grad_axes = np.array([optical_axis(a['w2c']) for a in admitted])
    grad_ts = np.array([a['source_time'] for a in admitted])
    test_centers = np.array([camera_center(e['w2c_official_cv']) for e in entries])
    test_axes_official = np.array([optical_axis(e['w2c_official_cv'])
                                   for e in entries])
    test_online = apply_sim3(test_centers, refs['official_to_online'])
    # Directions must live in the same (online) gauge as the gradient axes.
    test_axes = np.array([transform_axis(a, refs['official_to_online'])
                          for a in test_axes_official])
    axis_rotation_deg = rotation_angle_deg(refs['official_to_online']['R'])

    dist = np.linalg.norm(test_online[:, None, :] - grad_centers[None, :, :],
                          axis=2).T          # (87, 128)
    angle = np.array([[angle_between_axes(ga, ta) for ta in test_axes]
                      for ga in grad_axes])   # (87, 128)
    joint = (dist <= JOINT_DIST_M) & (angle <= JOINT_ANGLE_DEG)
    min_dist = dist.min(axis=0)
    argmin_dist = dist.argmin(axis=0)
    min_angle = angle.min(axis=0)
    nearest_cam_angle = angle[argmin_dist, np.arange(angle.shape[1])]
    joint_cover = joint.any(axis=0)

    cutoff_last_ts = None
    cutoff_source = None
    ledger_path = os.path.join(ATTEMPT, 'phase_ledger.json')
    first_replay_ts = min(v['header_ts'] for v in replay.values())
    if os.path.exists(ledger_path):
        ledger = json.load(open(ledger_path))
        watermark = (ledger.get('results', {}).get('checkpoint', {})
                     .get('source_watermark_sec'))
        if watermark is not None:
            cutoff_last_ts = float(first_replay_ts) + float(watermark)
            cutoff_source = {
                'ledger': ledger_path,
                'source_watermark_sec': float(watermark),
                'first_replay_ts': float(first_replay_ts),
                'definition': 'first replay keyframe source ts + frozen '
                              'checkpoint source watermark (this card only)',
            }
    # Missing evidence stays unknown; it is never counted as "after".
    last_grad_ts = float(grad_ts.max()) if grad_ts.size else None

    geo_rows = []
    for k, e in enumerate(entries):
        psnr = float(per_image[e['uid']]['psnr_db'])
        geo_rows.append({
            'uid': e['uid'], 'split': e['split'],
            'source_time': e['source_time'],
            'psnr_db': psnr,
            'min_dist_m': float(min_dist[k]),
            'nearest_grad_index': int(argmin_dist[k]),
            'nearest_grad_source_time': float(grad_ts[argmin_dist[k]]),
            'min_angle_deg': float(min_angle[k]),
            'nearest_camera_angle_deg': float(nearest_cam_angle[k]),
            'joint_10m_30deg': bool(joint_cover[k]),
                'within_cutoff': ('' if cutoff_last_ts is None
                              else int(e['source_time'] <= cutoff_last_ts)),
            'within_last_gradient': (None if last_grad_ts is None
                                     else bool(e['source_time'] <= last_grad_ts)),
        })

    # The prereg's "in15/8" and "13/10" are the 23 in-split test frames split
    # by source time: before / after the consumed cutoff and the last gradient.
    in_rows = [r for r in geo_rows if r['split'] == 'in']
    out_rows = [r for r in geo_rows if r['split'] == 'out']
    cutoff_in = sum(1 for r in in_rows if r['within_cutoff'] == 1)
    cutoff_in_after = sum(1 for r in in_rows if r['within_cutoff'] == 0)
    cutoff_in_unknown = sum(1 for r in in_rows if r['within_cutoff'] == '')
    grad_in = sum(1 for r in in_rows if r['within_last_gradient'] == 1)
    grad_in_after = sum(1 for r in in_rows if r['within_last_gradient'] == 0)
    cutoff_out = sum(1 for r in out_rows if r['within_cutoff'] == 1)
    grad_out = sum(1 for r in out_rows if r['within_last_gradient'] == 1)

    psnrs = [r['psnr_db'] for r in geo_rows]
    geo_summary = {
        'n_gradient': int(grad_centers.shape[0]),
        'n_test': len(geo_rows),
        'gauge': {
            'official_to_online_scale': refs['official_to_online']['scale'],
            'official_to_online_fit_median_m': refs['official_to_online']['median_m'],
            'online_to_tls_scale': refs['online_to_tls']['scale'],
            'note': 'online gauge is metric (online->TLS scale 1.0); '
                    'official official-NVS centres are mapped once with the '
                    'reviewed train-only Sim3, never the reverse.',
        },
        'axis_gauge': {
            'sim3_rotation_deg': axis_rotation_deg,
            'official_axes_used_without_rotation': False,
            'naive_min_angle_median_deg': float(np.median(
                [min(angle_between_axes(ga, ta) for ga in grad_axes)
                 for ta in test_axes_official])),
            'corrected_min_angle_median_deg': float(np.median(min_angle)),
            'note': 'axes rotated with official_to_online R only (no scale, '
                    'no translation); centres use the full Sim3',
        },
        'spearman_psnr_vs_min_dist': spearman(psnrs, min_dist),
        'spearman_psnr_vs_min_angle': spearman(psnrs, min_angle),
        'distance_bins': bin_counts(min_dist, DIST_BINS),
        'angle_bins': bin_counts(min_angle, ANGLE_BINS),
        'joint_coverage_n': int(joint_cover.sum()),
        'joint_coverage_frac': float(joint_cover.mean()),
        'cutoff_last_ts': cutoff_last_ts,
        'last_gradient_ts': last_grad_ts,
        'cutoff_evidence': cutoff_source,
        'cutoff_unknown_frames': int(cutoff_in_unknown + sum(
            1 for r in out_rows if r['within_cutoff'] == '')),
        'in23_cutoff_before_after': {'before': int(cutoff_in),
                                     'after': int(cutoff_in_after),
                                     'unknown': int(cutoff_in_unknown)},
        'in23_last_gradient_before_after': {'before': int(grad_in),
                                            'after': int(grad_in_after),
                                            'unknown': 0},
        'out105_within_cutoff': int(cutoff_out),
        'out105_within_last_gradient': int(grad_out),
        'psnr_stats': {
            'all_median': float(np.median(psnrs)),
            'in_median': float(np.median([r['psnr_db'] for r in geo_rows
                                          if r['split'] == 'in'])),
            'out_median': float(np.median([r['psnr_db'] for r in geo_rows
                                           if r['split'] == 'out'])),
        },
    }
    with open(os.path.join(args.out, 'geometry_per_frame.csv'), 'w',
              newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(geo_rows[0]))
        w.writeheader()
        w.writerows(geo_rows)
    with open(os.path.join(args.out, 'paired_domain.csv'), 'w', newline='') as fh:
        cols = ['uid', 'split', 'psnr_processed', 'psnr_raw', 'delta_db',
                'diagnostic_only', 'verdict']
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(paired)
    with open(os.path.join(args.out, 'recompute_per_frame.csv'), 'w',
              newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(recomputed[0]))
        w.writeheader()
        w.writerows(recomputed)

    summary = {
        'schema': 'oxf-domain-cpu-diagnostics-v1',
        'inputs': {
            'manifest': MANIFEST, 'per_image': PER_IMAGE,
            'renders': RENDERS, 'references': REFERENCES,
            'admitted_train': ADMITTED, 'raw_virtual': RAW,
            'raw_uids_requested': len(coverage),
        },
        'uid_coverage': {'n_test': len(entries), 'raw_present': int(n_raw),
                         'missing': missing,
                         'missing_reason': 'exact source UID not found in the '
                                           'frozen bag scan (no neighbour '
                                           'substitution)'},
        'train_input_checks': input_checks,
        'processed_metric_recompute': {
            'n': len(recomputed),
            'max_abs_psnr_diff_db': float(max_psnr_diff),
            'worst_uid': worst['uid'],
            'n_over_tolerance': len(over_tol),
            'over_tolerance_uids': over_tol,
            'tolerance_db': 0.01,
            'passes': bool(max_psnr_diff <= 0.01),
            'note': 'saved PNG is 8-bit; the original score is float.  The '
                    'quantised recomputation is a correspondence check only '
                    'and never replaces the frozen metric.',
            'ssim_max_abs_diff': float(max(abs(r['ssim_cpu'] - r['ssim_original'])
                                          for r in recomputed)),
            'near_black_maxrgb_threshold': NEAR_BLACK_MAX,
            'near_black_share_definition': 'mean of per-frame share of the '
                                           'PNG-recomputed (quantised '
                                           'prediction) SSE, not the exact '
                                           'original float full-SSE share',
            'near_black_pixels_total_render': int(sum(
                r['near_black_pixels_render'] for r in recomputed)),
            'near_black_fraction_mean_render': float(np.mean(
                [r['near_black_fraction_render'] for r in recomputed])),
            'near_black_sse_share_mean_render': float(np.mean(
                [r['near_black_sse_share_render'] for r in recomputed
                 if r['near_black_sse_share_render'] is not None])),
            'near_black_pixels_total_official': int(sum(
                r['near_black_pixels_official'] for r in recomputed)),
            'near_black_fraction_mean_official': float(np.mean(
                [r['near_black_fraction_official'] for r in recomputed])),
            'near_black_sse_share_mean_official': float(np.mean(
                [r['near_black_sse_share_official'] for r in recomputed
                 if r['near_black_sse_share_official'] is not None])),
            'near_black_denominator_px': N_PIXELS,
        },
        'raw_vs_processed': verdict,
        'geometry': geo_summary,
        'not_a_quality_improvement': True,
    }
    with open(os.path.join(args.out, 'domain_summary.json'), 'w') as fh:
        json.dump(summary, fh, indent=1)
    print(json.dumps(summary, indent=1)[:4000])
    return 0


if __name__ == '__main__':
    sys.exit(main())
