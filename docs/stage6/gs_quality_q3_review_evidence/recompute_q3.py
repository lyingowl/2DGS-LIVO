"""GS-Q3 独立 CPU 复算（Haiku Reviewer，2026-10-31）。只读既有产物，不加载 GPU，不渲染。"""
import csv
import hashlib
import json
import math
import statistics as st
from collections import Counter
from pathlib import Path

R = Path(__file__).resolve().parents[3]
ATT = R / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0'
OUT = Path(__file__).resolve().parent / 'recompute_q3.json'


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pearson(a, b):
    ma, mb = st.mean(a), st.mean(b)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    return cov / math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))


out = {}
rows = list(csv.DictReader(open(R / 'output/s6/gs_service_s4/main/fixed40_rgb_watermark_subset/per_image.csv')))
psnr = [float(r['psnr']) for r in rows]
ssim = [float(r['ssim']) for r in rows]
prog = [float(r['rgb_progress_sec']) for r in rows]
sse = sum(float(r['sse_rgb']) for r in rows)
ne = sum(int(r['n_elements']) for r in rows)
out['n'] = len(rows)
out['splits'] = sorted({r['split'] for r in rows})
out['psnr'] = {'mean': st.mean(psnr), 'median': st.median(psnr), 'min': min(psnr), 'max': max(psnr),
               'pooled': -10 * math.log10(sse / ne)}
out['ssim'] = {'mean': st.mean(ssim), 'median': st.median(ssim), 'min': min(ssim), 'max': max(ssim)}
out['max_abs_psnr_minus_neg10log10_mse'] = max(abs(float(r['psnr']) + 10 * math.log10(float(r['mse_rgb']))) for r in rows)
out['max_abs_mse_minus_sse_over_n'] = max(abs(float(r['mse_rgb']) - float(r['sse_rgb']) / float(r['n_elements'])) for r in rows)
order = sorted(rows, key=lambda r: float(r['psnr']))
out['worst5_by_psnr'] = [int(r['ordinal']) for r in order[:5]]
out['best2_by_psnr'] = [int(r['ordinal']) for r in order[-2:]]
out['pearson_progress_psnr'] = pearson(prog, psnr)
out['pearson_psnr_ssim'] = pearson(psnr, ssim)
by_prog = sorted(rows, key=lambda r: float(r['rgb_progress_sec']))
out['first10_by_progress_mean_psnr'] = st.mean(float(r['psnr']) for r in by_prog[:10])
out['last4_by_progress_mean_psnr'] = st.mean(float(r['psnr']) for r in by_prog[-4:])

ll = list(csv.DictReader(open(ATT / 'model/loss_log.csv')))
out['loss_log'] = {'rows': len(ll), 'iter_first': int(ll[0]['iteration']), 'iter_last': int(ll[-1]['iteration'])}
for c in ['train_psnr', 'static_pixel_ratio', 'robust_mask_ratio', 'dynamic_mask_ratio',
          'depth_dynamic_mask_ratio', 'residual_mean', 'visible_ratio', 'sse_rgb']:
    v = [fl(r[c]) for r in ll if fl(r[c]) is not None]
    out['loss_log'][c] = {'n': len(v), 'mean': st.mean(v), 'min': min(v), 'max': max(v)}
for c in ['mask_id', 'valid', 'skipped', 'convergence_status', 'aux_depth_policy']:
    out['loss_log'][c] = dict(Counter(r[c] for r in ll))
for lo, hi in [(0, 800), (800, 1600), (1600, 2400)]:
    v = [fl(r['train_psnr']) for r in ll if lo <= int(r['iteration']) < hi and fl(r['train_psnr']) is not None]
    out['loss_log'][f'train_psnr_iter_{lo}_{hi}_mean'] = st.mean(v) if v else None

probe = [json.loads(l) for l in open(ATT / 'model/frame_identity_probe.jsonl')]
ev = [p for p in probe if p.get('event') in ('drop', 'frame')]
man = json.load(open(R / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'))['cameras']
admit = {}
for c in man:
    best = min(ev, key=lambda p: abs(p['header_ts'] - c['header_time_sec']))
    admit[int(c['ordinal'])] = 'admitted_test' if best['event'] == 'frame' else 'dropped_low_motion:' + str(best.get('reason'))
psnr_by_ord = {int(r['ordinal']): float(r['psnr']) for r in rows}
ssim_by_ord = {int(r['ordinal']): float(r['ssim']) for r in rows}
groups = {}
for g in sorted(set(admit.values())):
    ks = [k for k, v in admit.items() if v == g]
    groups[g] = {'n': len(ks), 'ordinals': ks, 'psnr_mean': st.mean(psnr_by_ord[k] for k in ks),
                 'ssim_mean': st.mean(ssim_by_ord[k] for k in ks)}
out['admission_groups_in_S4_online_probe'] = groups
out['worst5_admission'] = {o: admit[o] for o in out['worst5_by_psnr']}
out['online_test_rows_n_updates_sum'] = None
fl_rows = list(csv.DictReader(open(ATT / 'model/frame_lifecycle.csv')))
test_rows = [r for r in fl_rows if r['split'] == 'test']
out['online_test_rows_n_updates_sum'] = sum(int(r['n_updates'] or 0) for r in test_rows)
out['online_test_rows'] = len(test_rows)
out['online_train_views_in_loss_log_all_train'] = all(
    r['split'] == 'train' for r in fl_rows if r['frame_uid'] in {x['view_uid'] for x in csv.DictReader(open(ATT / 'model/loss_log.csv'))})

cfg = json.load(open(ATT / 'slam_cfg.json'))
out['slam_cfg_flags'] = {k: cfg.get(k) for k in [
    'dynamic_mask_from_depth', 'dynamic_mask_from_residual', 'exclude_dynamic_from_rgb_loss',
    'use_exact_vectorized_dedup', 'lockfree_dedup', 'publish_dynamic_voxels', 'prune_dynamic_gaussians',
    'window_size', 'opacity_reset_value', 'opacity_reset_interval', 'size_prune_from_iter',
    'aux_depth_unknown_policy', 'provider_new_frame_priority_n', 'depth_ratio', 'lambda_normal', 'lambda_dist']}
out['sha256'] = {
    'terminal_002359.pth': sha256(ATT / 'terminal_checkpoint/terminal_002359.pth'),
    'slam_cfg.json': sha256(ATT / 'slam_cfg.json'),
    'fixed40_eval_manifest.json': sha256(R / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'),
    'per_image.csv': sha256(R / 'output/s6/gs_service_s4/main/fixed40_rgb_watermark_subset/per_image.csv'),
    'gs_service_s4_report.md': sha256(R / 'docs/stage6/gs_service_s4_report.md'),
}
out['expected_sha256'] = {
    'terminal_002359.pth': '0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521',
    'slam_cfg.json': '9135d2aad6909892f9ec1186756c65091dc32015789c3b1d6de212e8a27776e2',
    'fixed40_eval_manifest.json': 'eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1',
    'per_image.csv': '5bd1a6ce90d5edc13fdce3e75511d9e66a428520bac55c6016440b911e0d8658',
    'gs_service_s4_report.md': 'cd99a48bfaae1367b18367ac93b5b0683ebba212560e2e6e078696007283aa79',
}
out['hash_match'] = {k: out['sha256'][k] == out['expected_sha256'][k] for k in out['sha256']}

with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print(json.dumps(out['hash_match']), out['psnr'], out['ssim'])
