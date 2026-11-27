#!/usr/bin/env python3
"""OXF-HOLE: read-only CPU attribution of near-black predictions (G7).

Fixes terminal_004450.pth, the 128 frozen PNG predictions, virtual320 camera
intrinsics, reviewed Sim3 gauge transform, SH degree 3, and black background.
Runs a CPU forward mirror of the frozen diff-surfel-rasterization kernel to
obtain both RGB and cumulative opacity A = 1 - prod(1 - alpha_i) as well as
exact effective-footprint coverage (alpha_i >= 1/255 after projection & depth
culling, NOT bounding-box overlap).

No GPU/CUDA, no ROS, no network, no core edits, no parameter/background tuning.
Outputs derived files only under ``output/cross_dataset/oxford_spires/diagnostics/oxf_hole/``.
"""
import argparse
import csv
import importlib.util
import json
import math
import os
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
OX = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires')
RUN = os.path.join(OX, 'runs', '20261113T_oxford_user_entry_global8')
ATTEMPT = os.path.join(RUN, 'attempts', '20261117T_oxf_entry_compensation1')
CKPT = os.path.join(ATTEMPT, 'terminal_checkpoint', 'terminal_004450.pth')
PREP = os.path.join(ATTEMPT, 'eval_prep')
EVAL = os.path.join(ATTEMPT, 'eval_o2')
MANIFEST = os.path.join(PREP, 'manifest_official_cam0_128.json')
ADMITTED = os.path.join(PREP, 'admitted_train.json')
REFERENCES = os.path.join(PREP, 'references.json')
RENDERS = os.path.join(EVAL, 'renders')
ADMITTED_DEPTH = os.path.join(EVAL, 'admitted_depth')
DEFAULT_OUT = os.path.join(OX, 'diagnostics', 'oxf_hole')

if HERE not in sys.path:
    sys.path.insert(0, HERE)

from cpu_rasterizer import load_checkpoint_cpu, render_cpu  # noqa: E402

NEAR_BLACK_MAX = 8.0 / 255.0
ALPHA_HIGH_THRESH = 0.5
GATE1_IOU_THRESH = 0.80
GATE1_MIN_PASS_FRAMES = 120
GATE2_ALPHA_IOU_THRESH = 0.90
VIRTUAL_W = 320
VIRTUAL_H = 240
VIRTUAL_FX = 160.0
VIRTUAL_FY = 160.0
VIRTUAL_CX = 159.5
VIRTUAL_CY = 119.5
BG_COLOR = (0.0, 0.0, 0.0)
DIST_STRATA_LABELS = ('<2', '[2,5)', '[5,10)', '>=10')


# ── Pure helpers (unit-tested) ──────────────────────────────────────────────
def load_eval_helpers():
    path = os.path.join(ROOT, 'cross_dataset', 'oxford_spires', 'oxford_eval_run.py')
    spec = importlib.util.spec_from_file_location('_oxf_eval_run', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def camera_center(w2c):
    m = np.asarray(w2c, dtype=np.float64)
    return -m[:3, :3].T @ m[:3, 3]


def apply_sim3(points, ref):
    s = float(ref['scale'])
    R = np.asarray(ref['R'], dtype=np.float64)
    t = np.asarray(ref['t'], dtype=np.float64)
    return s * (np.asarray(points, dtype=np.float64) @ R.T) + t


def distance_stratum(d):
    d = float(d)
    if d < 2.0:
        return '<2'
    if d < 5.0:
        return '[2,5)'
    if d < 10.0:
        return '[5,10)'
    return '>=10'


def compute_mask_iou(mask_a, mask_b):
    a = np.asarray(mask_a, dtype=bool)
    b = np.asarray(mask_b, dtype=bool)
    inter = int(np.sum(a & b))
    union = int(np.sum(a | b))
    if union == 0:
        return {'intersection': 0, 'union': 0, 'iou': None, 'empty_union': True}
    return {
        'intersection': inter,
        'union': union,
        'iou': float(inter / union),
        'empty_union': False,
    }


def classify_near_black_pixels(nb_png_mask, cpu_n_eff, cpu_alpha):
    """Mutually exclusive partition of frozen PNG near-black pixels into a/b/c.

    a: no effective projection (cpu_n_eff == 0)
    b: effective projection and A < 0.5
    c: effective projection and A >= 0.5
    """
    nb = np.asarray(nb_png_mask, dtype=bool)
    eff = np.asarray(cpu_n_eff) > 0
    alpha = np.asarray(cpu_alpha, dtype=np.float32)
    mask_a = nb & (~eff)
    mask_b = nb & eff & (alpha < ALPHA_HIGH_THRESH)
    mask_c = nb & eff & (alpha >= ALPHA_HIGH_THRESH)
    return mask_a, mask_b, mask_c


def classify_shares(a_px, b_px, c_px):
    total = int(a_px + b_px + c_px)
    if total == 0:
        return {'n_nb': 0, 'verdict': 'NA'}
    ab_frac = (a_px + b_px) / total
    c_frac = c_px / total
    if ab_frac >= 0.70:
        verdict = 'coverage-dominated'
    elif c_frac >= 0.50:
        verdict = 'colour-dominated'
    else:
        verdict = 'mixed'
    return {
        'n_nb': total,
        'a_px': int(a_px),
        'b_px': int(b_px),
        'c_px': int(c_px),
        'ab_px': int(a_px + b_px),
        'a_frac': float(a_px / total),
        'b_frac': float(b_px / total),
        'c_frac': float(c_px / total),
        'ab_frac': float(ab_frac),
        'verdict': verdict,
    }


def compute_mechanism_verdict(gate1_pass, gate2_pass, all_a, all_b, all_c,
                              sens_a, sens_b, sens_c):
    if not (gate1_pass and gate2_pass):
        return {
            'verdict': 'not_measured',
            'status': 'blocked',
            'attributable': False,
            'primary_rule_verdict': 'not_measured',
            'sensitivity_rule_verdict': 'not_measured',
            'stable_across_sensitivity': None,
        }
    primary = classify_shares(all_a, all_b, all_c)
    sens = classify_shares(sens_a, sens_b, sens_c)
    stable = (primary['verdict'] == sens['verdict'])
    if not stable:
        final_verdict = 'mixed/不稳定'
    else:
        final_verdict = primary['verdict']
    return {
        'verdict': final_verdict,
        'status': 'measured',
        'attributable': True,
        'primary_rule_verdict': primary['verdict'],
        'sensitivity_rule_verdict': sens['verdict'],
        'stable_across_sensitivity': bool(stable),
    }


def summarize_group(rows):
    if not rows:
        return 'NA'
    n_frames = len(rows)
    total_px = n_frames * VIRTUAL_W * VIRTUAL_H
    a_px = sum(r['a_no_eff_px'] for r in rows)
    b_px = sum(r['b_low_alpha_px'] for r in rows)
    c_px = sum(r['c_high_alpha_px'] for r in rows)
    nb_px = sum(r['nb_png_px'] for r in rows)
    assert nb_px == a_px + b_px + c_px
    sse_a = float(sum(r['sse_a'] for r in rows))
    sse_b = float(sum(r['sse_b'] for r in rows))
    sse_c = float(sum(r['sse_c'] for r in rows))
    nb_sse = float(sum(r['nb_sse_png'] for r in rows))
    total_sse = float(sum(r['total_sse_png'] for r in rows))

    out = {
        'n_frames': int(n_frames),
        'total_pixels': int(total_px),
        'nb_png_pixels': int(nb_px),
        'nb_area_frac': float(nb_px / total_px),
        'sse_total_png': total_sse,
        'sse_nb_png': nb_sse,
        'nb_share_of_total_sse': (nb_sse / total_sse) if total_sse > 0 else None,
    }
    if nb_px == 0:
        out.update({
            'pixel_breakdown': 'NA',
            'sse_breakdown': 'NA',
        })
        return out

    pb = classify_shares(a_px, b_px, c_px)
    out['pixel_breakdown'] = pb
    out['sse_breakdown'] = {
        'sse_a': sse_a,
        'sse_b': sse_b,
        'sse_c': sse_c,
        'sse_ab': sse_a + sse_b,
        'share_of_nb_sse_a': (sse_a / nb_sse) if nb_sse > 0 else None,
        'share_of_nb_sse_b': (sse_b / nb_sse) if nb_sse > 0 else None,
        'share_of_nb_sse_c': (sse_c / nb_sse) if nb_sse > 0 else None,
        'share_of_nb_sse_ab': ((sse_a + sse_b) / nb_sse) if nb_sse > 0 else None,
        'share_of_total_sse_a': (sse_a / total_sse) if total_sse > 0 else None,
        'share_of_total_sse_b': (sse_b / total_sse) if total_sse > 0 else None,
        'share_of_total_sse_c': (sse_c / total_sse) if total_sse > 0 else None,
        'share_of_total_sse_ab': ((sse_a + sse_b) / total_sse) if total_sse > 0 else None,
    }
    return out


def _save_example_panel(path, png_hwc, cpu_hwc, cpu_alpha, mask_a, mask_b, mask_c):
    """Save a compact 4-panel horizontal diagnostic strip (1280x240)."""
    p_u8 = np.clip(np.round(png_hwc * 255.0), 0, 255).astype(np.uint8)
    c_u8 = np.clip(np.round(cpu_hwc * 255.0), 0, 255).astype(np.uint8)
    a_gray = np.clip(np.round(cpu_alpha * 255.0), 0, 255).astype(np.uint8)
    a_rgb = np.stack([a_gray, a_gray, a_gray], axis=2)

    cls_rgb = np.full_like(p_u8, 32)
    cls_rgb[mask_a] = [220, 50, 50]     # red: a (no effective proj)
    cls_rgb[mask_b] = [240, 200, 40]    # yellow: b (proj, A < 0.5)
    cls_rgb[mask_c] = [60, 140, 240]    # blue: c (proj, A >= 0.5)

    strip = np.concatenate([p_u8, c_u8, a_rgb, cls_rgb], axis=1)
    Image.fromarray(strip).save(path, optimize=True)


# ── Main workflow ───────────────────────────────────────────────────────────
def run_admitted_crosscheck(gaussians, admitted_entries):
    picks = [0, len(admitted_entries) // 2, len(admitted_entries) - 1]
    rows = []
    timings = []
    for idx in picks:
        e = admitted_entries[idx]
        uid = e['uid']
        npz_path = os.path.join(ADMITTED_DEPTH, f'kf_{uid}.npz')
        if not os.path.exists(npz_path):
            raise FileNotFoundError(f'Missing admitted depth/alpha reference: {npz_path}')
        ref_alpha = np.load(npz_path)['alpha'].astype(np.float32)

        t0 = time.perf_counter()
        res = render_cpu(
            gaussians, e['w2c'], e['width'], e['height'],
            e['fx'], e['fy'], e['cx'], e['cy'], bg_color=BG_COLOR)
        timings.append(time.perf_counter() - t0)

        cpu_alpha = res['alpha']
        m_cpu = cpu_alpha >= ALPHA_HIGH_THRESH
        m_ref = ref_alpha >= ALPHA_HIGH_THRESH
        iou_rec = compute_mask_iou(m_cpu, m_ref)
        diff = np.abs(cpu_alpha - ref_alpha)
        passed = (not iou_rec['empty_union']) and (iou_rec['iou'] >= GATE2_ALPHA_IOU_THRESH)
        rows.append({
            'admitted_idx': int(idx),
            'uid': uid,
            'source_uid': e.get('source_uid', ''),
            'source_time': float(e['source_time']),
            'ref_alpha_ge05_px': int(np.sum(m_ref)),
            'cpu_alpha_ge05_px': int(np.sum(m_cpu)),
            'intersection': iou_rec['intersection'],
            'union': iou_rec['union'],
            'iou': iou_rec['iou'],
            'gate2_pass': bool(passed),
            'alpha_mean_abs_diff': float(np.mean(diff)),
            'alpha_max_abs_diff': float(np.max(diff)),
            'render_sec': float(timings[-1]),
        })
    return rows, timings


def run_test_frames(gaussians, entries, min_dist_m, eval_mod, max_frames=0):
    selected = entries[:max_frames] if max_frames > 0 else entries
    gate1_rows = []
    frame_rows = []
    cpu_sse_totals = {'a': 0.0, 'b': 0.0, 'c': 0.0, 'nb': 0.0, 'total': 0.0}
    timings = []
    cached_examples = {}

    for idx, e in enumerate(selected):
        uid = e['uid']
        split = e['split']
        png_path = os.path.join(RENDERS, f'{split}_{uid}.png')
        if not os.path.exists(png_path):
            raise FileNotFoundError(f'Missing frozen PNG render: {png_path}')

        with Image.open(png_path) as im:
            png_u8 = np.asarray(im.convert('RGB'), dtype=np.uint8)
        png_hwc = png_u8.astype(np.float64) / 255.0

        gt_chw, valid = eval_mod._resample_official_to_virtual(e)
        if not bool(valid.all()):
            raise RuntimeError(f'Invalid virtual domain mask for {uid}')
        gt_hwc = gt_chw.numpy().astype(np.float64).transpose(1, 2, 0)

        w2c_online = eval_mod._pose_w2c(
            np.asarray(e['c2w_official_cv'], dtype=np.float64),
            eval_mod_refs_cache['refs'],
        )
        t0 = time.perf_counter()
        res = render_cpu(
            gaussians, w2c_online, VIRTUAL_W, VIRTUAL_H,
            VIRTUAL_FX, VIRTUAL_FY, VIRTUAL_CX, VIRTUAL_CY,
            bg_color=BG_COLOR,
        )
        dt = time.perf_counter() - t0
        timings.append(dt)

        cpu_hwc = res['rgb'].transpose(1, 2, 0).astype(np.float64)
        cpu_alpha = res['alpha']
        cpu_n_eff = res['n_eff']
        cpu_n_tile = res['n_tile']

        nb_png = np.max(png_hwc, axis=2) < NEAR_BLACK_MAX
        nb_cpu = np.max(cpu_hwc, axis=2) < NEAR_BLACK_MAX
        cpu_q = np.clip(np.round(cpu_hwc * 255.0), 0, 255) / 255.0
        nb_cpu_q = np.max(cpu_q, axis=2) < NEAR_BLACK_MAX

        iou_rec = compute_mask_iou(nb_cpu, nb_png)
        iou_q_rec = compute_mask_iou(nb_cpu_q, nb_png)
        g1_pass = (not iou_rec['empty_union']) and (iou_rec['iou'] >= GATE1_IOU_THRESH)

        rgb_diff = np.abs(cpu_hwc - png_hwc)
        gate1_rows.append({
            'uid': uid,
            'split': split,
            'source_time': float(e['source_time']),
            'min_dist_m': float(min_dist_m[idx]),
            'png_nb_pixels': int(np.sum(nb_png)),
            'cpu_nb_pixels': int(np.sum(nb_cpu)),
            'intersection': iou_rec['intersection'],
            'union': iou_rec['union'],
            'iou': '' if iou_rec['iou'] is None else float(iou_rec['iou']),
            'empty_union': bool(iou_rec['empty_union']),
            'gate1_pass': bool(g1_pass),
            'cpu_quant_iou': '' if iou_q_rec['iou'] is None else float(iou_q_rec['iou']),
            'rgb_mean_abs_diff': float(np.mean(rgb_diff)),
            'rgb_max_abs_diff': float(np.max(rgb_diff)),
            'render_sec': float(dt),
        })

        mask_a, mask_b, mask_c = classify_near_black_pixels(nb_png, cpu_n_eff, cpu_alpha)
        a_px = int(np.sum(mask_a))
        b_px = int(np.sum(mask_b))
        c_px = int(np.sum(mask_c))
        nb_px = int(np.sum(nb_png))
        aabb_only_in_a = int(np.sum(mask_a & (cpu_n_tile > 0)))

        sq_png = np.sum((png_hwc - gt_hwc) ** 2, axis=2)
        sq_cpu = np.sum((cpu_hwc - gt_hwc) ** 2, axis=2)
        total_sse_png = float(np.sum(sq_png))
        nb_sse_png = float(np.sum(sq_png[nb_png]))
        sse_a = float(np.sum(sq_png[mask_a]))
        sse_b = float(np.sum(sq_png[mask_b]))
        sse_c = float(np.sum(sq_png[mask_c]))

        cpu_sse_totals['a'] += float(np.sum(sq_cpu[mask_a]))
        cpu_sse_totals['b'] += float(np.sum(sq_cpu[mask_b]))
        cpu_sse_totals['c'] += float(np.sum(sq_cpu[mask_c]))
        cpu_sse_totals['nb'] += float(np.sum(sq_cpu[nb_png]))
        cpu_sse_totals['total'] += float(np.sum(sq_cpu))

        frame_rows.append({
            'uid': uid,
            'split': split,
            'source_time': float(e['source_time']),
            'min_dist_m': float(min_dist_m[idx]),
            'dist_stratum': distance_stratum(min_dist_m[idx]),
            'gate1_pass': bool(g1_pass),
            'empty_union': bool(iou_rec['empty_union']),
            'nb_png_px': nb_px,
            'a_no_eff_px': a_px,
            'b_low_alpha_px': b_px,
            'c_high_alpha_px': c_px,
            'a_frac': (a_px / nb_px) if nb_px > 0 else '',
            'b_frac': (b_px / nb_px) if nb_px > 0 else '',
            'c_frac': (c_px / nb_px) if nb_px > 0 else '',
            'ab_frac': ((a_px + b_px) / nb_px) if nb_px > 0 else '',
            'total_sse_png': total_sse_png,
            'nb_sse_png': nb_sse_png,
            'sse_a': sse_a,
            'sse_b': sse_b,
            'sse_c': sse_c,
            'cpu_aabb_only_in_a_px': aabb_only_in_a,
        })

        # Keep lightweight masks/images for selected example strips without storing all 128 in RAM
        cached_examples[uid] = {
            'idx': idx, 'uid': uid, 'split': split,
            'nb_px': nb_px, 'a_px': a_px, 'b_px': b_px, 'c_px': c_px,
            'iou': iou_rec['iou'], 'empty_union': iou_rec['empty_union'],
            'g1_pass': g1_pass,
        }
        # Only retain raw arrays temporarily for candidate selection (max 4 kept)
        if len(cached_examples) <= 6 or not g1_pass or nb_px > 10000:
            cached_examples[uid]['arrays'] = (
                png_hwc, cpu_hwc, cpu_alpha, mask_a, mask_b, mask_c)
            # Prune non-interesting array caches to stay tiny in memory
            if len(cached_examples) > 16:
                for k in list(cached_examples.keys()):
                    if k != uid and cached_examples[k].get('g1_pass') and cached_examples[k]['nb_px'] <= 10000:
                        cached_examples[k].pop('arrays', None)

    return gate1_rows, frame_rows, cpu_sse_totals, timings, cached_examples


eval_mod_refs_cache = {}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=DEFAULT_OUT)
    ap.add_argument('--sample-only', action='store_true',
                    help='Run only the frozen sample cost/gate check (3 admitted + 5 test frames).')
    ap.add_argument('--budget-sec', type=float, default=2400.0,
                    help='Total CPU wall budget in seconds; aborts to partial if exceeded.')
    args = ap.parse_args(argv)

    t_start = time.perf_counter()
    os.makedirs(args.out, exist_ok=True)

    eval_mod = load_eval_helpers()
    manifest = json.load(open(MANIFEST))
    entries = manifest['entries']
    admitted = json.load(open(ADMITTED))['entries']
    refs = json.load(open(REFERENCES))
    eval_mod_refs_cache['refs'] = refs

    if refs.get('dry_run_not_actual_admitted'):
        raise SystemExit('Refusing dry-run reference fit')
    if refs.get('gates', {}).get('status') != 'ready':
        raise SystemExit('Reference gates not ready')

    # Nearest admitted training camera distance per test frame (online metric gauge)
    grad_centers = np.array([camera_center(a['w2c']) for a in admitted], dtype=np.float64)
    test_centers = np.array([camera_center(e['w2c_official_cv']) for e in entries], dtype=np.float64)
    test_online = apply_sim3(test_centers, refs['official_to_online'])
    dists = np.linalg.norm(test_online[:, None, :] - grad_centers[None, :, :], axis=2)
    min_dist_m = dists.min(axis=1)

    t_ckpt0 = time.perf_counter()
    gaussians = load_checkpoint_cpu(CKPT)
    ckpt_load_sec = time.perf_counter() - t_ckpt0

    # Step 1: Frozen sample cost & Gate 2 cross-check (3 admitted + 5 test)
    admitted_rows, adm_timings = run_admitted_crosscheck(gaussians, admitted)
    gate2_admitted_pass = all(r['gate2_pass'] for r in admitted_rows) and (len(admitted_rows) == 3)

    if args.sample_only:
        sample_g1, sample_fr, _, test_timings, _ = run_test_frames(
            gaussians, entries, min_dist_m, eval_mod, max_frames=5)
        mean_sec = float(np.mean(adm_timings + test_timings))
        est_full_sec = ckpt_load_sec + mean_sec * (len(admitted_rows) + len(entries))
        payload = {
            'schema': 'oxf-hole-sample-cost-v1',
            'checkpoint_load_sec': float(ckpt_load_sec),
            'n_gaussians': gaussians['n_gaussians'],
            'mean_frame_sec': mean_sec,
            'estimated_full_128_sec': float(est_full_sec),
            'budget_sec': float(args.budget_sec),
            'fits_budget': bool(est_full_sec <= args.budget_sec),
            'gate2_admitted_pass': bool(gate2_admitted_pass),
            'admitted_sample': admitted_rows,
            'test_sample_gate1': sample_g1,
        }
        with open(os.path.join(args.out, 'sample_cost.json'), 'w') as fh:
            json.dump(payload, fh, indent=2)
        print(json.dumps(payload, indent=2))
        return 0

    # Sample-first cost check on first 5 test frames before full 128
    sample_indices = [0, 1, 2, 23, 24]
    sample_entries = [entries[i] for i in sample_indices]
    sample_dists = [min_dist_m[i] for i in sample_indices]
    _, _, _, sample_timings, _ = run_test_frames(
        gaussians, sample_entries, sample_dists, eval_mod)
    mean_sec = float(np.mean(adm_timings + sample_timings))
    est_remaining_sec = mean_sec * len(entries)
    elapsed_so_far = time.perf_counter() - t_start
    if (elapsed_so_far + est_remaining_sec) > args.budget_sec:
        partial_payload = {
            'schema': 'oxf-hole-summary-v1',
            'status': 'partial_budget_exceeded',
            'verdict': {'verdict': 'not_measured', 'status': 'partial'},
            'estimated_remaining_sec': float(est_remaining_sec),
            'budget_sec': float(args.budget_sec),
        }
        with open(os.path.join(args.out, 'hole_summary.json'), 'w') as fh:
            json.dump(partial_payload, fh, indent=2)
        print('[OXF-HOLE] Budget check failed; wrote partial summary.')
        return 1

    # Step 2: Full 128 test frames
    gate1_rows, frame_rows, cpu_sse_totals, test_timings, cached_examples = run_test_frames(
        gaussians, entries, min_dist_m, eval_mod)

    # Gate 1 evaluation: empty union listed separately and NOT counted as passing
    n_empty_union = sum(1 for r in gate1_rows if r['empty_union'])
    empty_union_uids = [r['uid'] for r in gate1_rows if r['empty_union']]
    n_gate1_pass = sum(1 for r in gate1_rows if r['gate1_pass'])
    failed_gate1_uids = [r['uid'] for r in gate1_rows if (not r['gate1_pass']) and (not r['empty_union'])]
    gate1_pass = (n_gate1_pass >= GATE1_MIN_PASS_FRAMES)

    non_empty_ious = [r['iou'] for r in gate1_rows if not r['empty_union']]
    quant_non_empty_ious = [r['cpu_quant_iou'] for r in gate1_rows if r['cpu_quant_iou'] != '']

    # Analytic unit test execution check (explicit path load to avoid site-packages 'tests' collision)
    ut_path = os.path.join(HERE, 'tests', 'test_oxf_hole.py')
    ut_spec = importlib.util.spec_from_file_location('_oxf_hole_unit_tests', ut_path)
    unit_tests = importlib.util.module_from_spec(ut_spec)
    ut_spec.loader.exec_module(unit_tests)
    analytic_ok = (unit_tests.main() == 0)
    gate2_pass = bool(analytic_ok and gate2_admitted_pass)

    # Aggregates
    all_summary = summarize_group(frame_rows)
    passing_rows = [r for r in frame_rows if r['gate1_pass']]
    passing_summary = summarize_group(passing_rows)
    in_summary = summarize_group([r for r in frame_rows if r['split'] == 'in'])
    out_summary = summarize_group([r for r in frame_rows if r['split'] == 'out'])

    strata_summary = {}
    for label in DIST_STRATA_LABELS:
        strata_summary[label] = summarize_group(
            [r for r in frame_rows if r['dist_stratum'] == label])

    all_pb = all_summary['pixel_breakdown']
    sens_pb = passing_summary['pixel_breakdown'] if isinstance(passing_summary, dict) else None
    if isinstance(sens_pb, dict):
        sens_a, sens_b, sens_c = sens_pb['a_px'], sens_pb['b_px'], sens_pb['c_px']
    else:
        sens_a = sens_b = sens_c = 0

    verdict_info = compute_mechanism_verdict(
        gate1_pass, gate2_pass,
        all_pb['a_px'], all_pb['b_px'], all_pb['c_px'],
        sens_a, sens_b, sens_c,
    )

    # Write CSVs
    with open(os.path.join(args.out, 'correspondence_gate1_per_frame.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(gate1_rows[0]))
        w.writeheader()
        w.writerows(gate1_rows)

    with open(os.path.join(args.out, 'correspondence_gate2_admitted.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(admitted_rows[0]))
        w.writeheader()
        w.writerows(admitted_rows)

    with open(os.path.join(args.out, 'per_frame_counts.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(frame_rows[0]))
        w.writeheader()
        w.writerows(frame_rows)

    # Save limited examples (up to 4 strips)
    ex_dir = os.path.join(args.out, 'examples')
    os.makedirs(ex_dir, exist_ok=True)
    candidates = [v for v in cached_examples.values() if 'arrays' in v]
    picked = []
    # Pick: 1) in-split with nb_px > 0, 2) out-split with largest nb_px, 3) worst/failed non-empty if any, 4) smallest non-empty
    in_cands = [c for c in candidates if c['split'] == 'in' and c['nb_px'] > 0]
    out_cands = [c for c in candidates if c['split'] == 'out' and c['nb_px'] > 0]
    fail_cands = [c for c in candidates if (not c['g1_pass']) and (not c['empty_union'])]
    if in_cands:
        picked.append(('in_representative', max(in_cands, key=lambda x: x['nb_px'])))
    if out_cands:
        picked.append(('out_largest_hole', max(out_cands, key=lambda x: x['nb_px'])))
    if fail_cands:
        picked.append(('gate1_fail', min(fail_cands, key=lambda x: x['iou'])))
    elif out_cands:
        picked.append(('out_lowest_iou', min(out_cands, key=lambda x: x['iou'])))

    ex_manifest = []
    seen_uids = set()
    for tag, item in picked[:4]:
        if item['uid'] in seen_uids:
            continue
        seen_uids.add(item['uid'])
        fname = f"{tag}_{item['split']}_{item['uid'].replace(':', '_')}.png"
        fpath = os.path.join(ex_dir, fname)
        _save_example_panel(fpath, *item['arrays'])
        ex_manifest.append({
            'tag': tag,
            'file': f'examples/{fname}',
            'uid': item['uid'],
            'split': item['split'],
            'nb_px': item['nb_px'],
            'a_px': item['a_px'],
            'b_px': item['b_px'],
            'c_px': item['c_px'],
            'gate1_iou': item['iou'],
            'gate1_pass': item['g1_pass'],
            'legend': 'left->right: [frozen PNG | CPU RGB | CPU Alpha | Class (red=a no_proj, yellow=b A<0.5, blue=c A>=0.5)]',
        })
    with open(os.path.join(ex_dir, 'manifest.json'), 'w') as fh:
        json.dump(ex_manifest, fh, indent=2)

    # Config JSON
    cfg_payload = {
        'schema': 'oxf-hole-config-v1',
        'checkpoint': CKPT,
        'checkpoint_iteration': gaussians['iteration'],
        'n_gaussians': gaussians['n_gaussians'],
        'active_sh_degree': gaussians['active_sh_degree'],
        'bg_color': list(BG_COLOR),
        'virtual_camera': {
            'width': VIRTUAL_W, 'height': VIRTUAL_H,
            'fx': VIRTUAL_FX, 'fy': VIRTUAL_FY,
            'cx': VIRTUAL_CX, 'cy': VIRTUAL_CY,
        },
        'thresholds': {
            'near_black_max_rgb': NEAR_BLACK_MAX,
            'alpha_high_thresh': ALPHA_HIGH_THRESH,
            'gate1_iou_min': GATE1_IOU_THRESH,
            'gate1_min_passing_frames': GATE1_MIN_PASS_FRAMES,
            'gate2_alpha_iou_min': GATE2_ALPHA_IOU_THRESH,
            'coverage_dominated_ab_min': 0.70,
            'colour_dominated_c_min': 0.50,
        },
        'inputs': {
            'manifest': MANIFEST,
            'admitted_train': ADMITTED,
            'references': REFERENCES,
            'renders': RENDERS,
            'admitted_depth': ADMITTED_DEPTH,
        },
        'budget_sec': float(args.budget_sec),
    }
    with open(os.path.join(args.out, 'config.json'), 'w') as fh:
        json.dump(cfg_payload, fh, indent=2)

    total_wall_sec = time.perf_counter() - t_start
    summary = {
        'schema': 'oxf-hole-summary-v1',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'wall_sec': float(total_wall_sec),
        'sample_cost_estimate': {
            'checkpoint_load_sec': float(ckpt_load_sec),
            'mean_sample_frame_sec': float(mean_sec),
            'estimated_128_sec': float(est_remaining_sec),
            'actual_128_render_sec': float(sum(test_timings)),
            'actual_mean_test_frame_sec': float(np.mean(test_timings)),
        },
        'gates': {
            'gate1_rgb_near_black': {
                'n_frames': len(gate1_rows),
                'n_passing': int(n_gate1_pass),
                'min_required': GATE1_MIN_PASS_FRAMES,
                'n_empty_union_excluded': int(n_empty_union),
                'empty_union_uids': empty_union_uids,
                'n_non_empty_failed': len(failed_gate1_uids),
                'non_empty_failed_uids': failed_gate1_uids,
                'non_empty_iou_min': float(min(non_empty_ious)) if non_empty_ious else None,
                'non_empty_iou_median': float(np.median(non_empty_ious)) if non_empty_ious else None,
                'non_empty_iou_mean': float(np.mean(non_empty_ious)) if non_empty_ious else None,
                'quantized_cpu_non_empty_iou_min': float(min(quant_non_empty_ious)) if quant_non_empty_ious else None,
                'rgb_mean_abs_diff_max': float(max(r['rgb_mean_abs_diff'] for r in gate1_rows)),
                'passes': bool(gate1_pass),
            },
            'gate2_analytic_and_admitted_alpha': {
                'analytic_unit_tests_pass': bool(analytic_ok),
                'admitted_cameras_tested': len(admitted_rows),
                'admitted_min_iou': float(min(r['iou'] for r in admitted_rows)),
                'admitted_max_abs_diff': float(max(r['alpha_max_abs_diff'] for r in admitted_rows)),
                'admitted_all_pass': bool(gate2_admitted_pass),
                'passes': bool(gate2_pass),
            },
            'all_gates_pass': bool(gate1_pass and gate2_pass),
        },
        'verdict': verdict_info,
        'primary_all128': all_summary,
        'sensitivity_gate1_passing_only': passing_summary,
        'splits': {
            'in23': in_summary,
            'out105': out_summary,
        },
        'distance_strata': strata_summary,
        'sse_cpu_crosscheck': {
            'sse_total_cpu': float(cpu_sse_totals['total']),
            'sse_nb_cpu': float(cpu_sse_totals['nb']),
            'sse_a_cpu': float(cpu_sse_totals['a']),
            'sse_b_cpu': float(cpu_sse_totals['b']),
            'sse_c_cpu': float(cpu_sse_totals['c']),
            'share_of_nb_sse_a_cpu': float(cpu_sse_totals['a'] / cpu_sse_totals['nb']) if cpu_sse_totals['nb'] > 0 else None,
            'share_of_nb_sse_b_cpu': float(cpu_sse_totals['b'] / cpu_sse_totals['nb']) if cpu_sse_totals['nb'] > 0 else None,
            'share_of_nb_sse_c_cpu': float(cpu_sse_totals['c'] / cpu_sse_totals['nb']) if cpu_sse_totals['nb'] > 0 else None,
        },
        'aabb_overlap_in_class_a_pixels': int(sum(r['cpu_aabb_only_in_a_px'] for r in frame_rows)),
        'not_a_quality_improvement': True,
    }
    with open(os.path.join(args.out, 'hole_summary.json'), 'w') as fh:
        json.dump(summary, fh, indent=2)

    print(json.dumps({
        'wall_sec': summary['wall_sec'],
        'gates': summary['gates'],
        'verdict': summary['verdict'],
        'primary_all128': summary['primary_all128'],
    }, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
