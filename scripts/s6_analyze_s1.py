"""[E-S6-R3 Task-S1, plan.md §12.8.7] Read-only P-group and M-group
performance/quality comparison for the use_masked_adam single-factor ablation.

Inputs (per run):
* ``docs/stage6/s6_<run>_raw_results/s6_run_meta.json`` (T1/window)
* ``fps_log.csv`` / ``loss_log.csv`` / ``gpu_mem.csv`` / ``gpu_util.csv``
* ``train_stdout.log`` for iter1000 held-out PSNR/SSIM
* ``masked_adam_stats.json`` (only for masked arms; baseline runs: null)

Outputs: FPS/throughput/tail deltas per paired run, quality guard (PSNR/SSIM),
memory, masked_adam audit (fallback_full_tensor_steps), and M-group mechanism
check (optimizer_host_ms median/p90 delta, backward event delta).

Reuses statistical functions from s6_analyze_o4c.py: run_stats, pct, delta.
Customizations: read masked_adam_stats.json, M-group extracts optimizer_host_ms
and backward event timing from loss_log.csv (replicating logic from
s6_analyze_o4c.py's analyze_prep_calls pattern).

CLI usage:
  python scripts/s6_analyze_s1.py \\
      --p-baselines rb_diag026 rb_diag028 \\
      --p-masked rb_diag027 rb_diag029 \\
      --m-baseline rb_diag030 \\
      --m-masked rb_diag031 \\
      --out docs/stage6/s6_s1_summary.json

Usage (with custom roots):
  --raw-root docs/stage6 (default)
  --output-root output/s6 (default)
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


def pct(values, q):
    """Return the q-th percentile (0.0-1.0) from a sorted list."""
    if not values:
        return None
    s = sorted(values)
    return s[max(0, min(len(s) - 1, int(round(q * (len(s) - 1)))))]


def run_stats(run_id, raw_root, output_root, t1_override=None):
    """Extract performance and quality metrics for a single run.

    Returns a dict with keys: wall_sec, completed_iterations, throughput_per_sec,
    fps_median, fps_p10, iter_total_median_ms, iter_total_p90_ms, iter_total_p99_ms,
    iter_total_max_ms, gpu_peak_mib, heldout_iter1000, masked_adam_stats, intake, error.
    On error, error field is a string message; other fields may be None.
    """
    raw = Path(raw_root) / f's6_{run_id}_raw_results'
    model = Path(output_root) / run_id

    if not raw.exists() or not model.exists():
        return {'error': f'missing directories: raw={raw.exists()}, model={model.exists()}'}

    try:
        meta = json.load(open(raw / 's6_run_meta.json'))
        t1 = t1_override if t1_override is not None else meta['T1_epoch']
        t2 = t1 + 60.0
    except Exception as e:
        return {'error': f'failed to read meta: {e}'}

    out = {
        'error': None,
        'wall_sec': None,
        'completed_iterations': None,
        'throughput_per_sec': None,
        'fps_median': None,
        'fps_p10': None,
        'iter_total_median_ms': None,
        'iter_total_p90_ms': None,
        'iter_total_p99_ms': None,
        'iter_total_max_ms': None,
        'gpu_peak_mib': None,
        'heldout_iter1000': None,
        'intake': None,
        'masked_adam_stats': None,
    }

    # FPS in steady-state window
    try:
        fps_rows = list(csv.DictReader(open(raw / 'fps_log.csv')))
        fps = [float(r['fps']) for r in fps_rows
               if t1 <= float(r['wall_time']) <= t2]
        out['fps_median'] = st.median(fps) if fps else None
        out['fps_p10'] = pct(fps, 0.10) if fps else None
        pts_all = [int(float(r['points'])) for r in fps_rows if r.get('points') not in (None, '')]
        pts = [p for p in pts_all if p > 0]
        out['points_nonzero_rows'] = len(pts)
        out['points_zero_rows_excluded'] = len(pts_all) - len(pts)
        out['points_median'] = st.median(pts) if pts else None
        out['points_last_nonzero'] = pts[-1] if pts else None
    except Exception as e:
        out['error'] = f'fps_log: {e}'

    # Loss log: iter_total and completed iterations
    try:
        loss_rows = list(csv.DictReader(open(model / 'loss_log.csv')))
        it = sorted(float(r['iter_total_sec']) * 1000 for r in loss_rows
                    if r.get('iter_total_sec'))
        if it:
            out['iter_total_median_ms'] = st.median(it)
            out['iter_total_p90_ms'] = pct(it, 0.90)
            out['iter_total_p99_ms'] = pct(it, 0.99)
            out['iter_total_max_ms'] = max(it)
        last = int(loss_rows[-1]['iteration'])
        out['completed_iterations'] = last
        if meta.get('end_epoch') is not None:
            wall = meta['end_epoch'] - t1
            out['wall_sec'] = wall
            if wall > 0:
                out['throughput_per_sec'] = last / wall
    except Exception as e:
        out['error'] = f'loss_log: {e}'

    # Held-out PSNR/SSIM at iter1000
    try:
        log = (raw / 'train_stdout.log').read_text(errors='ignore')
        held = re.search(r'\[ITER 1000\] Evaluating test: L1 ([\d.]+)\s+PSNR ([\d.]+)\s+'
                         r'SSIM ([\d.]+)\s+LPIPS ([\d.]+)', log)
        if held:
            out['heldout_iter1000'] = [float(x) for x in held.groups()]
    except Exception:
        pass

    # GPU peak memory
    try:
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
    except Exception:
        pass

    # Intake stats (point ingest, queue, extend)
    try:
        from s6_analyze_render_breakdown import provider_intake_stats  # noqa: E402
        out['intake'] = provider_intake_stats(raw / 'train_stdout.log', t1, t2)
    except Exception:
        pass

    # masked_adam_stats.json (only for masked runs)
    try:
        ma_path = model / 'masked_adam_stats.json'
        if ma_path.exists():
            out['masked_adam_stats'] = json.load(open(ma_path))
    except Exception:
        pass

    return out


def delta(base, opt, key):
    """Compute opt - base for a given key. Returns None if either is None."""
    b, o = base.get(key), opt.get(key)
    if b is None or o is None:
        return None
    return o - b


def extract_timing_detail(run_id, output_root, raw_root="docs/stage6", t1_override=None):
    """optimizer_host and backward_gpu_event medians from [TIMING_DETAIL] lines.

    Returns optimizer_host_ms_median/p90, backward_event_median_ms, n_detail_lines, error.
    Parsing is delegated to s6_analyze_timing_detail.parse_detail (O3 口径).
    """
    from s6_analyze_timing_detail import parse_detail  # noqa: E402
    model = Path(output_root) / run_id
    out = {
        'optimizer_host_ms_median': None,
        'optimizer_host_ms_p90': None,
        'backward_event_median_ms': None,
        'n_detail_lines': 0,
        'error': None,
    }

    log = Path(raw_root) / f's6_{run_id}_raw_results' / 'train_stdout.log'
    if not log.exists():
        log = model / 'train_stdout.log'
    if not log.exists():
        out['error'] = f'train_stdout.log not found for {run_id}'
        return out

    # Both values exist only in the [TIMING_DETAIL] stdout lines (not in loss_log.csv).
    rows = parse_detail(log)
    out['n_detail_lines'] = len(rows)
    if not rows:
        out['error'] = f'no [TIMING_DETAIL] lines in {log} (run without --timing-detail?)'
        return out
    opt_host_ms = [r['optimizer_host'] for r in rows]
    backward_ms = [r['backward_gpu_event'] for r in rows]

    if opt_host_ms:
        out['optimizer_host_ms_median'] = st.median(opt_host_ms)
        out['optimizer_host_ms_p90'] = pct(opt_host_ms, 0.90)
    if backward_ms:
        out['backward_event_median_ms'] = st.median(backward_ms)

    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--p-baselines', nargs='+', default=[], help='P-group baseline run IDs')
    ap.add_argument('--p-masked', nargs='+', default=[], help='P-group masked run IDs')
    ap.add_argument('--m-baseline', nargs='+', default=[], help='M-group baseline run IDs')
    ap.add_argument('--m-masked', nargs='+', default=[], help='M-group masked run IDs')
    ap.add_argument('--raw-root', default='docs/stage6', help='Raw results directory root')
    ap.add_argument('--output-root', default='output/s6', help='Model output directory root')
    ap.add_argument('--out', default='docs/stage6/s6_s1_summary.json', help='Output JSON path')
    args = ap.parse_args()

    result = {
        'p_pairs': [],
        'm_pairs': [],
        'notes': [],
    }

    # P-group: pair baselines with masked ablations (B-A-B-A order)
    p_base_list = args.p_baselines
    p_mask_list = args.p_masked
    if len(p_base_list) != len(p_mask_list):
        result['notes'].append('P-group baseline and masked lists have different lengths')
    for i, (base_id, mask_id) in enumerate(zip(p_base_list, p_mask_list)):
        b = run_stats(base_id, args.raw_root, args.output_root)
        o = run_stats(mask_id, args.raw_root, args.output_root)

        # Determine if either run is missing
        b_missing = b.get('error') is not None
        o_missing = o.get('error') is not None

        pair = {
            'pair_index': i,
            'baseline_run': base_id,
            'baseline_missing': b_missing,
            'baseline_error': b.get('error'),
            'masked_run': mask_id,
            'masked_missing': o_missing,
            'masked_error': o.get('error'),
            'baseline_stats': b if not b_missing else None,
            'masked_stats': o if not o_missing else None,
            'delta': None,
            'quality': None,
        }

        if not b_missing and not o_missing:
            pair['delta'] = {
                'fps_median': delta(b, o, 'fps_median'),
                'fps_p10': delta(b, o, 'fps_p10'),
                'wall_sec': delta(b, o, 'wall_sec'),
                'completed_iterations': delta(b, o, 'completed_iterations'),
                'throughput_per_sec': delta(b, o, 'throughput_per_sec'),
                'iter_total_median_ms': delta(b, o, 'iter_total_median_ms'),
                'iter_total_p90_ms': delta(b, o, 'iter_total_p90_ms'),
                'iter_total_p99_ms': delta(b, o, 'iter_total_p99_ms'),
                'gpu_peak_mib': delta(b, o, 'gpu_peak_mib'),
            }

            # Quality guard: held-out PSNR at iter1000
            if b.get('heldout_iter1000') and o.get('heldout_iter1000'):
                pair['quality'] = {
                    'psnr_delta_db': o['heldout_iter1000'][1] - b['heldout_iter1000'][1],
                    'ssim_delta': o['heldout_iter1000'][2] - b['heldout_iter1000'][2],
                    'lpips_delta': o['heldout_iter1000'][3] - b['heldout_iter1000'][3],
                    'psnr_within_1db': abs(o['heldout_iter1000'][1]
                                           - b['heldout_iter1000'][1]) <= 1.0,
                }
            pair['baseline_stats']['masked_adam_stats'] = None
            if o.get('masked_adam_stats'):
                pair['masked_stats']['masked_adam_stats'] = o['masked_adam_stats']

        result['p_pairs'].append(pair)

    # M-group: extract timing detail for mechanism check
    for base_id in args.m_baseline:
        for mask_id in args.m_masked:
            b = run_stats(base_id, args.raw_root, args.output_root)
            o = run_stats(mask_id, args.raw_root, args.output_root)

            b_timing = extract_timing_detail(base_id, args.output_root, args.raw_root)
            o_timing = extract_timing_detail(mask_id, args.output_root, args.raw_root)

            pair = {
                'baseline_run': base_id,
                'masked_run': mask_id,
                'baseline_missing': b.get('error') is not None,
                'masked_missing': o.get('error') is not None,
                'baseline_stats': b if b.get('error') is None else None,
                'masked_stats': o if o.get('error') is None else None,
                'baseline_timing': b_timing if b_timing.get('error') is None else None,
                'masked_timing': o_timing if o_timing.get('error') is None else None,
                'timing_delta': None,
                'masked_adam_audit': None,
            }

            if b_timing.get('error') is None and o_timing.get('error') is None:
                pair['timing_delta'] = {
                    'optimizer_host_ms_median': delta(b_timing, o_timing,
                                                      'optimizer_host_ms_median'),
                    'optimizer_host_ms_p90': delta(b_timing, o_timing,
                                                   'optimizer_host_ms_p90'),
                    'backward_event_median_ms': delta(b_timing, o_timing,
                                                      'backward_event_median_ms'),
                }

            if o.get('error') is None and o.get('masked_adam_stats'):
                stats = o['masked_adam_stats']
                pair['masked_adam_audit'] = {
                    'fallback_full_tensor_steps': stats.get('fallback_full_tensor_steps'),
                    'empty_mask_steps': stats.get('empty_mask_steps'),
                    'masked_steps': stats.get('masked_steps'),
                    'm2_pass': (stats.get('fallback_full_tensor_steps') == 0
                                if 'fallback_full_tensor_steps' in stats else None),
                }

            result['m_pairs'].append(pair)

    # Write JSON
    out_path = REPO / args.out if not Path(args.out).is_absolute() else Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(result, f, indent=2, sort_keys=True)

    # Print human-readable summary to stdout
    print('\n=== P-GROUP SUMMARY (PERFORMANCE & QUALITY) ===')
    p_psnr_deltas = []
    for pair in result['p_pairs']:
        idx = pair.get('pair_index', '?')
        base_id = pair['baseline_run']
        mask_id = pair['masked_run']
        b_miss = pair['baseline_missing']
        o_miss = pair['masked_missing']

        if b_miss or o_miss:
            print(f"Pair {idx}: {base_id} vs {mask_id}")
            if b_miss:
                print(f"  BASELINE MISSING: {pair['baseline_error']}")
            if o_miss:
                print(f"  MASKED MISSING: {pair['masked_error']}")
            continue

        b = pair['baseline_stats']
        o = pair['masked_stats']
        d = pair['delta']

        print(f"Pair {idx}: {base_id} (baseline) vs {mask_id} (masked)")
        print(f"  Wall clock: {b['wall_sec']:.1f}s -> {o['wall_sec']:.1f}s "
              f"({d['wall_sec']:+.1f}s)")
        print(f"  Completed iterations: {b['completed_iterations']} -> "
              f"{o['completed_iterations']} ({d['completed_iterations']:+d})")
        print(f"  Throughput: {b['throughput_per_sec']:.2f} it/s -> "
              f"{o['throughput_per_sec']:.2f} it/s ({d['throughput_per_sec']:+.2f} it/s)")
        print(f"  FPS (steady-state T1..T1+60s):")
        if b['fps_median'] and o['fps_median']:
            print(f"    Median: {b['fps_median']:.2f} -> {o['fps_median']:.2f} "
                  f"({d['fps_median']:+.2f})")
            print(f"    P10: {b['fps_p10']:.2f} -> {o['fps_p10']:.2f} ({d['fps_p10']:+.2f})")
        print(f"  iter_total (ms):")
        if b['iter_total_median_ms']:
            print(f"    Median: {b['iter_total_median_ms']:.1f} -> "
                  f"{o['iter_total_median_ms']:.1f} ({d['iter_total_median_ms']:+.1f})")
        if b['iter_total_p90_ms']:
            print(f"    P90: {b['iter_total_p90_ms']:.1f} -> {o['iter_total_p90_ms']:.1f} "
                  f"({d['iter_total_p90_ms']:+.1f})")
        if b['iter_total_p99_ms']:
            print(f"    P99: {b['iter_total_p99_ms']:.1f} -> {o['iter_total_p99_ms']:.1f} "
                  f"({d['iter_total_p99_ms']:+.1f})")

        if pair.get('quality'):
            q = pair['quality']
            print(f"  Quality (held-out iter1000):")
            print(f"    PSNR delta: {q['psnr_delta_db']:+.3f} dB "
                  f"(within 1 dB: {q['psnr_within_1db']})")
            print(f"    SSIM delta: {q['ssim_delta']:+.4f}")
            print(f"    LPIPS delta: {q['lpips_delta']:+.4f}")
            p_psnr_deltas.append(q['psnr_delta_db'])

        if o.get('masked_adam_stats'):
            s = o['masked_adam_stats']
            print(f"  MaskedAdam audit (masked arm):")
            print(f"    fallback_full_tensor_steps: {s.get('fallback_full_tensor_steps', 'N/A')}")
            print(f"    empty_mask_steps: {s.get('empty_mask_steps', 'N/A')}")
            print(f"    masked_steps: {s.get('masked_steps', 'N/A')}")
        print()

    if p_psnr_deltas:
        avg_psnr_delta = st.mean(p_psnr_deltas)
        print(f"P-GROUP PSNR AVERAGE DELTA: {avg_psnr_delta:+.3f} dB "
              f"(pass if <= 1.0 dB: {abs(avg_psnr_delta) <= 1.0})")
        print()

    print('=== M-GROUP SUMMARY (MECHANISM) ===')
    for pair in result['m_pairs']:
        base_id = pair['baseline_run']
        mask_id = pair['masked_run']
        b_miss = pair['baseline_missing']
        o_miss = pair['masked_missing']

        if b_miss or o_miss:
            print(f"{base_id} (baseline) vs {mask_id} (masked)")
            if b_miss:
                print(f"  BASELINE MISSING: {pair['baseline_stats']['error'] if pair['baseline_stats'] else 'unknown'}")
            if o_miss:
                print(f"  MASKED MISSING: {pair['masked_stats']['error'] if pair['masked_stats'] else 'unknown'}")
            continue

        print(f"{base_id} (baseline) vs {mask_id} (masked)")

        # Timing detail
        b_tim = pair.get('baseline_timing') or {}
        o_tim = pair.get('masked_timing') or {}
        if b_tim and o_tim and not b_tim.get('error') and not o_tim.get('error'):
            print(f"  optimizer_host_ms median: {b_tim.get('optimizer_host_ms_median', 'N/A')} "
                  f"-> {o_tim.get('optimizer_host_ms_median', 'N/A')} ms")
            print(f"  optimizer_host_ms p90: {b_tim.get('optimizer_host_ms_p90', 'N/A')} "
                  f"-> {o_tim.get('optimizer_host_ms_p90', 'N/A')} ms")
            if pair.get('timing_delta'):
                d = pair['timing_delta']
                if d.get('optimizer_host_ms_median') is not None:
                    print(f"    -> delta median: {d['optimizer_host_ms_median']:+.2f} ms")
                if d.get('optimizer_host_ms_p90') is not None:
                    print(f"    -> delta p90: {d['optimizer_host_ms_p90']:+.2f} ms")
            if o_tim.get('backward_event_median_ms'):
                print(f"  backward event median: {b_tim.get('backward_event_median_ms', 'N/A')} "
                      f"-> {o_tim.get('backward_event_median_ms', 'N/A')} ms")
                if pair.get('timing_delta') and pair['timing_delta'].get('backward_event_median_ms') is not None:
                    print(f"    -> delta: {pair['timing_delta']['backward_event_median_ms']:+.2f} ms")
        else:
            if b_tim.get('error'):
                print(f"  baseline timing error: {b_tim.get('error')}")
            if o_tim.get('error'):
                print(f"  masked timing error: {o_tim.get('error')}")

        # MaskedAdam audit
        if pair.get('masked_adam_audit'):
            audit = pair['masked_adam_audit']
            print(f"  MaskedAdam audit:")
            print(f"    fallback_full_tensor_steps: {audit.get('fallback_full_tensor_steps', 'N/A')}")
            print(f"    M2_pass (fallback==0): {audit.get('m2_pass', 'N/A')}")
        print()

    if result['notes']:
        print('=== NOTES ===')
        for note in result['notes']:
            print(f"  {note}")
        print()

    print(f"Wrote {out_path}")


if __name__ == '__main__':
    main()
