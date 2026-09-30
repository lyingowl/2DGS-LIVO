"""[E-S6-R2 Task-O4c, plan.md §12.7.6] Read-only P-group performance/quality and
M-group mechanism comparison for the screenspace-buffer reuse ablation (V1).

Inputs (per run):
* ``docs/stage6/s6_<run>_raw_results/s6_run_meta.json`` (T1/window)
* ``fps_log.csv`` / ``loss_log.csv`` / ``gpu_mem.csv`` / ``gpu_util.csv``
* ``screenspace_buffer_stats.json`` (V1 audit: realloc_count etc.)
* ``[TIMING_DETAIL]`` + ``s6_<run>_prep_calls.csv`` for the M group.

Outputs: FPS/throughput/tail deltas per paired run, quality guard
(points/held-out PSNR/SSIM/intake), memory/OOM, realloc audit, and the M2
mechanism check (``prep_zeros_alloc_ms`` tail-set median drop >= 50%).

Descriptive only: no pass/fail thresholds beyond the frozen M2 50% convention;
M3 is registered without a pass line.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_o4c.py \
      --out output/s6/s6_o4c_analysis.json
"""
import argparse
import csv
import json
import re
import statistics as st
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'scripts'))
from s6_analyze_render_breakdown import provider_intake_stats  # noqa: E402
from s6_analyze_prep_calls import analyze as analyze_prep_calls  # noqa: E402

P_PAIRS = [('rb_diag016', 'rb_diag017', 'V1'), ('rb_diag018', 'rb_diag019', 'V1'),
           ('rb_diag022', 'rb_diag023', 'V2')]
M_PAIRS = [('rb_diag020', 'rb_diag021', 'V1'), ('rb_diag024', 'rb_diag025', 'V2')]
CHECKPOINTS = (300, 600, 900, 1200)


def pct(values, q):
    if not values:
        return None
    s = sorted(values)
    return s[max(0, min(len(s) - 1, int(round(q * (len(s) - 1)))))]


def run_stats(run_id):
    raw = REPO / 'docs/stage6' / f's6_{run_id}_raw_results'
    model = REPO / 'output/s6' / run_id
    meta = json.load(open(raw / 's6_run_meta.json'))
    t1 = meta['T1_epoch']
    t2 = t1 + 60.0
    fps_rows = list(csv.DictReader(open(raw / 'fps_log.csv')))
    fps = [float(r['fps']) for r in fps_rows
           if t1 <= float(r['wall_time']) <= t2]
    loss_rows = list(csv.DictReader(open(model / 'loss_log.csv')))
    it = sorted(float(r['iter_total_sec']) * 1000 for r in loss_rows
                if r.get('iter_total_sec'))
    last = int(loss_rows[-1]['iteration'])
    wall = meta['end_epoch'] - t1
    out = {
        'fps_median': st.median(fps), 'fps_p10': pct(fps, 0.10),
        'wall_sec': wall, 'completed_iterations': last,
        'throughput_per_sec': last / wall,
        'iter_total_median_ms': st.median(it), 'iter_total_p90_ms': pct(it, 0.90),
        'iter_total_p99_ms': pct(it, 0.99), 'iter_total_max_ms': max(it),
        'points': {str(cp): int(min(loss_rows, key=lambda r: abs(int(r['iteration']) - cp))['points'])
                   for cp in CHECKPOINTS if last >= cp},
    }
    log = (raw / 'train_stdout.log').read_text(errors='ignore')
    held = re.search(r'\[ITER 1000\] Evaluating test: L1 ([\d.]+)\s+PSNR ([\d.]+)\s+'
                     r'SSIM ([\d.]+)\s+LPIPS ([\d.]+)', log)
    out['heldout_iter1000'] = ([float(x) for x in held.groups()] if held else None)
    out['intake'] = provider_intake_stats(raw / 'train_stdout.log', t1, t2)
    peaks = []
    for f in ('gpu_mem.csv', 'gpu_util.csv'):
        p = raw / f
        if p.exists():
            for r in csv.DictReader(open(p)):
                for k, v in r.items():
                    if 'memory.used' in k.lower():
                        m = re.search(r'(\d+)', str(v))
                        if m:
                            peaks.append(int(m.group(1)))
    out['gpu_peak_mib'] = max(peaks) if peaks else None
    out['oom'] = 'out of memory' in log.lower()
    ss = raw / 'screenspace_buffer_stats.json'
    out['screenspace_buffer'] = json.load(open(ss)) if ss.exists() else None
    return out


def delta(base, opt, key):
    b, o = base.get(key), opt.get(key)
    if b is None or o is None:
        return None
    return o - b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='output/s6/s6_o4c_analysis.json')
    args = ap.parse_args()

    result = {'p_pairs': [], 'm_pairs': []}
    for base_id, opt_id, variant in P_PAIRS:
        b = run_stats(base_id)
        o = run_stats(opt_id)
        pair = {
            'variant': variant,
            'baseline': base_id, 'ablation': opt_id,
            'baseline_stats': b, 'ablation_stats': o,
            'delta': {
                'fps_median': delta(b, o, 'fps_median'),
                'fps_p10': delta(b, o, 'fps_p10'),
                'wall_sec': delta(b, o, 'wall_sec'),
                'completed_iterations': delta(b, o, 'completed_iterations'),
                'throughput_per_sec': delta(b, o, 'throughput_per_sec'),
                'iter_total_median_ms': delta(b, o, 'iter_total_median_ms'),
                'iter_total_p90_ms': delta(b, o, 'iter_total_p90_ms'),
                'iter_total_p99_ms': delta(b, o, 'iter_total_p99_ms'),
                'gpu_peak_mib': delta(b, o, 'gpu_peak_mib'),
            },
        }
        if b['heldout_iter1000'] and o['heldout_iter1000']:
            pair['quality'] = {
                'psnr_delta_db': o['heldout_iter1000'][1] - b['heldout_iter1000'][1],
                'ssim_delta': o['heldout_iter1000'][2] - b['heldout_iter1000'][2],
                'lpips_delta': o['heldout_iter1000'][3] - b['heldout_iter1000'][3],
                'psnr_within_1db': abs(o['heldout_iter1000'][1]
                                       - b['heldout_iter1000'][1]) <= 1.0,
            }
        result['p_pairs'].append(pair)

    for base_m, opt_m, variant in M_PAIRS:
        mb = analyze_prep_calls(base_m)
        mo = analyze_prep_calls(opt_m)

        def tail_med(res, key):
            return (res.get('determination_a', {}).get('tail_medians_ms', {}) or {}).get(key)

        b_zero = tail_med(mb, 'prep_zeros_alloc_ms')
        o_zero = tail_med(mo, 'prep_zeros_alloc_ms')
        drop = ((b_zero - o_zero) / b_zero) if (b_zero and o_zero is not None) else None
        result['m_pairs'].append({
            'variant': variant, 'baseline': base_m, 'ablation': opt_m,
            'baseline_tail_medians_ms': (mb.get('determination_a', {}) or {}).get('tail_medians_ms'),
            'ablation_tail_medians_ms': (mo.get('determination_a', {}) or {}).get('tail_medians_ms'),
            'prep_zeros_tail_drop_fraction': drop,
            'm2_pass': bool(drop is not None and drop >= 0.50),
            'baseline_p90_share': (mb.get('determination_b', {}) or {}).get('p90_shares'),
            'ablation_p90_share': (mo.get('determination_b', {}) or {}).get('p90_shares'),
            'baseline_gap_nonneg': mb.get('gap_nonneg_fraction'),
            'ablation_gap_nonneg': mo.get('gap_nonneg_fraction'),
            'baseline_o4_recheck': mb.get('o4_dominance_recheck'),
            'ablation_o4_recheck': mo.get('o4_dominance_recheck'),
        })

    out_path = REPO / args.out if not Path(args.out).is_absolute() else Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(result, f, indent=2, sort_keys=True)

    for pair in result['p_pairs']:
        b = pair['baseline_stats']
        o = pair['ablation_stats']
        d = pair['delta']
        print(f"P[{pair.get('variant')}] {pair['baseline']} vs {pair['ablation']}: "
              f"FPS {b['fps_median']:.2f} -> {o['fps_median']:.2f} ({d['fps_median']:+.2f}), "
              f"throughput {b['throughput_per_sec']:.2f} -> {o['throughput_per_sec']:.2f} "
              f"({d['throughput_per_sec']:+.2f}/s), wall {d['wall_sec']:+.1f}s, "
              f"iter_total_med {b['iter_total_median_ms']:.1f} -> {o['iter_total_median_ms']:.1f}")
        if pair.get('quality'):
            q = pair['quality']
            print(f"   held-out PSNR delta {q['psnr_delta_db']:+.3f} dB "
                  f"(within 1 dB: {q['psnr_within_1db']}), SSIM {q['ssim_delta']:+.4f}, "
                  f"LPIPS {q['lpips_delta']:+.4f}")
        if o.get('screenspace_buffer'):
            print(f"   V1 buffer stats: {o['screenspace_buffer']}")
    for m in result['m_pairs']:
        bm = m['baseline_tail_medians_ms'] or {}
        om = m['ablation_tail_medians_ms'] or {}
        print(f"M[{m['variant']}] {m['baseline']} vs {m['ablation']}: prep_zeros tail median "
              f"{bm.get('prep_zeros_alloc_ms')} -> {om.get('prep_zeros_alloc_ms')} ms, drop="
              f"{(m['prep_zeros_tail_drop_fraction'] or 0):.1%} M2_pass={m['m2_pass']}")
    print(f"wrote {out_path}")


if __name__ == '__main__':
    main()
