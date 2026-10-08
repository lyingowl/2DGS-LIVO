"""T-S6-R3-Q1 B-3: long-window ON/OFF control for the prequential scheduler.

Compares two same-spec run raw-result directories (one with
``--prequential_eval``, one without) and reports, inside the pre-registered
window ``[T1, T1 + measure_sec]``:
  * camera ingestion scheduling: kept / flushed / low-motion drops
    (frame_identity_probe.jsonl);
  * main-loop throughput: fps median, iter_ms median (fps_log.csv);
  * complete wall time (s6_run_meta.json);
  * prequential work: n_evaluated, eval_ms stats (prequential_eval.csv);
  * the O4b budget verdicts (dFPS < 0.5 Hz, dIter_ms < 2 ms, dWall < 5 s).

Usage:
  python3 scripts/s6_analyze_prequential_overhead_control.py \
      --on  docs/stage6/s6_r3q1_live_run001_raw_results \
      --off docs/stage6/s6_r3q1_live_ctl001_raw_results \
      --out docs/stage6/s6_r3q1_live_pair_overhead.json
"""

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path


def load_meta(raw):
    return json.loads((Path(raw) / 's6_run_meta.json').read_text())


def load_probe(raw, t1, t2):
    path = Path(raw) / 'frame_identity_probe.jsonl'
    full = {'kept': 0, 'flush': 0, 'drops': {}}
    win = {'kept': 0, 'flush': 0, 'drops': {}}
    if not path.exists():
        return full, win, False
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            ev = rec.get('event')
            if ev == 'frame':
                full['kept'] += 1
                if t1 <= float(rec.get('ingest_wall', 0.0)) <= t2:
                    win['kept'] += 1
            elif ev == 'flush':
                full['flush'] += int(rec.get('count', 0))
                if t1 <= float(rec.get('ingest_wall', 0.0)) <= t2:
                    win['flush'] += int(rec.get('count', 0))
            elif ev == 'drop':
                r = str(rec.get('reason', 'unknown'))
                full['drops'][r] = full['drops'].get(r, 0) + 1
                if t1 <= float(rec.get('ingest_wall', 0.0)) <= t2:
                    win['drops'][r] = win['drops'].get(r, 0) + 1
    return full, win, True


def load_fps(raw, t1, t2):
    path = Path(raw) / 'fps_log.csv'
    fps_vals, iter_ms_vals = [], []
    if not path.exists():
        return None
    with open(path, newline='') as f:
        for row in csv.DictReader(f):
            try:
                wall = float(row['wall_time'])
            except (KeyError, ValueError):
                continue
            if not (t1 <= wall <= t2):
                continue
            try:
                fps_vals.append(float(row['fps']))
                iter_ms_vals.append(float(row['iter_ms_mean']))
            except (KeyError, ValueError):
                pass
    return {
        'n_samples': len(fps_vals),
        'fps_median': statistics.median(fps_vals) if fps_vals else None,
        'iter_ms_median': statistics.median(iter_ms_vals) if iter_ms_vals else None,
    }


def load_loss_iter_ms(raw, t1, t2):
    path = Path(raw) / 'loss_log.csv'
    if not path.exists():
        return None
    vals = []
    with open(path, newline='') as f:
        for row in csv.DictReader(f):
            try:
                vals.append(float(row['iter_total_sec']) * 1000.0)
            except (KeyError, ValueError):
                pass
    return {'n': len(vals), 'iter_ms_median': statistics.median(vals) if vals else None}


def load_prequential(raw):
    path = Path(raw) / 'prequential_eval.csv'
    if not path.exists():
        return None
    rows = list(csv.DictReader(open(path)))
    evs = sorted(float(r['eval_ms']) for r in rows if r.get('eval_ms'))
    psnrs = [float(r['psnr_full']) for r in rows if r.get('psnr_full')]
    return {
        'n_evaluated': len(rows),
        'n_selected': sum(1 for r in rows if r.get('selected') == '1'),
        'eval_ms_median': statistics.median(evs) if evs else None,
        'eval_ms_p90': (evs[min(len(evs) - 1, int(0.9 * len(evs)))] if evs else None),
        'eval_ms_sum': sum(evs) if evs else 0.0,
        'psnr_full_median': statistics.median(psnrs) if psnrs else None,
    }


def summarize(raw):
    meta = load_meta(raw)
    t1 = float(meta['T1_epoch'])
    t2 = t1 + float(meta.get('measure_sec') or 0.0)
    full, win, has_probe = load_probe(raw, t1, t2)
    fps = load_fps(raw, t1, t2)
    loss = load_loss_iter_ms(raw, t1, t2)
    preq = load_prequential(raw)
    wall = float(meta['end_epoch']) - float(meta['T0_epoch'])
    return {
        'dir': str(raw),
        'run_id': meta.get('run_id'),
        'prequential_eval': bool(meta.get('prequential_eval')),
        'T1_epoch': t1,
        'window_sec': float(meta.get('measure_sec') or 0.0),
        'wall_sec_T0_to_end': wall,
        'has_frame_identity_probe': has_probe,
        'ingest_full': full,
        'ingest_window': win,
        'fps_window': fps,
        'loss_log_iter_ms': loss,
        'prequential': preq,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--on', required=True)
    ap.add_argument('--off', required=True)
    ap.add_argument('--out', default='')
    args = ap.parse_args(argv)
    on = summarize(args.on)
    off = summarize(args.off)
    def dv(field_a, field_b):
        if field_a is None or field_b is None:
            return None
        return field_a - field_b
    deltas = {
        'd_fps_median': dv(on['fps_window']['fps_median'] if on['fps_window'] else None,
                           off['fps_window']['fps_median'] if off['fps_window'] else None),
        'd_iter_ms_median': dv(
            on['fps_window']['iter_ms_median'] if on['fps_window'] else None,
            off['fps_window']['iter_ms_median'] if off['fps_window'] else None),
        'd_wall_sec': dv(on['wall_sec_T0_to_end'], off['wall_sec_T0_to_end']),
        'd_kept_window': dv(on['ingest_window']['kept'], off['ingest_window']['kept']),
        'd_flush_window': dv(on['ingest_window']['flush'], off['ingest_window']['flush']),
    }
    budgets = {
        'd_fps_lt_0.5': (deltas['d_fps_median'] is not None
                         and abs(deltas['d_fps_median']) < 0.5),
        'd_iter_ms_lt_2': (deltas['d_iter_ms_median'] is not None
                           and abs(deltas['d_iter_ms_median']) < 2.0),
        'd_wall_lt_5': (deltas['d_wall_sec'] is not None
                        and abs(deltas['d_wall_sec']) < 5.0),
    }
    report = {
        'purpose': 'T-S6-R3-Q1 B-3 long-window ON/OFF control',
        'on': on,
        'off': off,
        'deltas_on_minus_off': deltas,
        'budget_O4b': budgets,
        'all_budgets_pass': all(budgets.values()),
        'notes': [
            'kept/flush/drops come from frame_identity_probe.jsonl; the window '
            'uses probe ingest_wall vs [T1, T1+measure_sec].',
            'fps/iter_ms are medians of fps_log.csv rows inside the same window.', 
        ],
    }
    text = json.dumps(report, indent=2, sort_keys=True)
    print(text)
    if args.out:
        Path(args.out).write_text(text + '\n')
        print(f'wrote {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
