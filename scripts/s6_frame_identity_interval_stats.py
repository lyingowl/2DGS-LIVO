"""T-S6-R3-Q0 W-3: report the actual probe statistics interval per run.

The Q0 report described the kept/drop counters as a 120 s measurement window,
but the probe JSONL covers the full run (T0 -> SIGINT, ~145 s).  This script
reports, for each run, the full-JSONL counters and the subset whose
``ingest_wall`` falls inside the pre-registered window
``[T1, T1 + measure_sec]`` from ``s6_run_meta.json``.

Run:
  python scripts/s6_frame_identity_interval_stats.py \
    --probe docs/stage6/s6_r3q0_run001_raw_results/frame_identity_probe.jsonl \
    --meta docs/stage6/s6_r3q0_run001_raw_results/s6_run_meta.json \
    ... --out docs/stage6/s6_r3q0_frame_identity/probe_interval_stats.json
"""

import argparse
import json
import sys


def load_events(path):
    frames, drops, flushes = [], 0, 0
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get('event') == 'frame':
                frames.append(rec)
            elif rec.get('event') == 'drop':
                drops += 1
            elif rec.get('event') == 'flush':
                flushes += int(rec.get('count', 0))
    return frames, drops, flushes


def summarize(probe_path, meta_path, label):
    frames, drops, flushes = load_events(probe_path)
    with open(meta_path) as f:
        meta = json.load(f)
    t1 = float(meta['T1_epoch'])
    end = float(meta.get('end_epoch') or t1)
    measure = float(meta.get('measure_sec') or 0.0)
    t2 = t1 + measure
    in_win = [fr for fr in frames if t1 <= float(fr['ingest_wall']) <= t2]
    full_span = (max(float(fr['ingest_wall']) for fr in frames)
                 - min(float(fr['ingest_wall']) for fr in frames)) if frames else 0.0
    win_span = (max(float(fr['ingest_wall']) for fr in in_win)
                - min(float(fr['ingest_wall']) for fr in in_win)) if in_win else 0.0
    return {
        'label': label,
        'probe': probe_path,
        'meta': meta_path,
        'T1_epoch': t1,
        'window_sec': measure,
        'end_epoch': end,
        'full_jsonl': {
            'n_frames': len(frames),
            'n_drops': drops,
            'n_flushed_frames': flushes,
            'span_sec': round(full_span, 3),
            'first_ingest_wall': min((float(fr['ingest_wall']) for fr in frames),
                                     default=None),
            'last_ingest_wall': max((float(fr['ingest_wall']) for fr in frames),
                                    default=None),
        },
        'measured_window': {
            'n_frames': len(in_win),
            'span_sec': round(win_span, 3),
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--probe', action='append', required=True)
    ap.add_argument('--meta', action='append', required=True)
    ap.add_argument('--labels', nargs='*', default=None)
    ap.add_argument('--out', default='')
    args = ap.parse_args(argv)
    if len(args.probe) != len(args.meta):
        ap.error('--probe and --meta counts must match')
    labels = args.labels or [f'run{i + 1}' for i in range(len(args.probe))]
    if len(labels) != len(args.probe):
        ap.error('--labels count must match')
    out = {label: summarize(p, m, label)
           for label, p, m in zip(labels, args.probe, args.meta)}
    text = json.dumps(out, indent=2, sort_keys=True)
    print(text)
    if args.out:
        with open(args.out, 'w') as f:
            f.write(text + '\n')
        print(f'wrote {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
