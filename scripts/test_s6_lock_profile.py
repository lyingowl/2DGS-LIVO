"""[E-S6-R2 O2a/O2b] Unit checks for the lock-hold accounting and its analyzer.

Covers:
  1. ``LockHoldProfile.log_line()`` format is parseable by the analyzer regex
     (including the O2b optional tail: extend_copy_ms/extend_dedup_ms/recheck_n);
  2. ``[LOCK_PROFILE]`` parsing + window-delta/conservation math on synthetic
     cumulative samples (old O2a format without the tail still parses);
  3. per-iteration gap-closure pairing (§BG constraint 1).

Runs without CUDA/ROS beyond importing train_slam (the import needs rospy on
PYTHONPATH; see AGENTS.md for the ROS-sourced invocation).

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/test_s6_lock_profile.py
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'scripts'))

from s6_analyze_render_breakdown import (  # noqa: E402
    LOCK_PROFILE, LOCK_PROFILE_FIELDS, LOCK_PROFILE_EXT_FIELDS,
    lock_profile_window, parse_lock_profile, gap_closure_per_iteration)
import train_slam as ts  # noqa: E402


def check_class_line_roundtrip():
    lp = ts.LockHoldProfile()
    lp.record_train_hold(12.5)
    lp.record_ingest_wait(3.0)
    lp.record_ingest_hold(40.0)
    lp.record_extend(30.0, copy_dedup_ms=22.0, commit_ms=8.0, committed=True,
                     copy_ms=5.0, dedup_ms=17.0, recheck_n=1)
    lp.record_extend(5.0, copy_dedup_ms=5.0, commit_ms=0.0, committed=False)
    line = lp.log_line()
    m = LOCK_PROFILE.search(line)
    assert m, ('base regex failed', line)
    base = dict(zip(LOCK_PROFILE_FIELDS, [float(g) for g in m.groups()]))
    assert base['train_hold_ms'] == 12.0 and base['train_hold_n'] == 1
    assert base['ingest_hold_ms'] == 40.0 and base['ingest_hold_n'] == 1
    assert base['extend_n'] == 2 and base['extend_noop_n'] == 1
    assert base['extend_copy_dedup_ms'] == 27.0 and base['extend_commit_ms'] == 8.0
    tail = {}
    for name in LOCK_PROFILE_EXT_FIELDS:
        import re
        mt = re.search(r'%s=(-?[\d.]+)' % name, line)
        tail[name] = float(mt.group(1)) if mt else None
    assert tail['extend_copy_ms'] == 10.0 and tail['extend_dedup_ms'] == 17.0
    assert tail['recheck_n'] == 1.0
    print('[test_lock_profile] class <-> analyzer round-trip PASS')


def _write(lines, name):
    p = Path('/tmp') / name
    p.write_text('\n'.join(lines) + '\n')
    return p


def check_parse_and_window():
    rows = []
    for i in range(6):
        ts_ = 1000.0 + i * 5.0
        # O2a-era line: no O2b tail -> must still parse (tail fields None).
        rows.append(f'[WARN] [{ts_:.3f}, 0.0]: [LOCK_PROFILE] '
                    f'train_hold_ms={1000+i*500} train_hold_n={10+i*10} '
                    f'ingest_wait_ms={5*i} ingest_wait_n={2*i} '
                    f'ingest_hold_ms={i*300} ingest_hold_n={i*4} '
                    f'extend_ms={i*280} extend_n={i*3} extend_noop_n=0 '
                    f'extend_copy_dedup_ms={i*200} extend_commit_ms={i*80}')
    p = _write(rows, 'synth_lock_o2a.log')
    recs = parse_lock_profile(p)
    assert len(recs) == 6, len(recs)
    assert recs[-1]['extend_commit_ms'] == 400.0
    assert recs[-1]['extend_copy_ms'] is None and recs[-1]['recheck_n'] is None
    out = lock_profile_window(recs, 1005.0, 1020.0, sum_lock_wait_ms=600.0, n_lock_wait=3)
    d = out['delta']
    assert d['train_hold_ms'] == 1500.0 and d['ingest_hold_ms'] == 900.0
    assert d['extend_ms'] == 840.0 and d['extend_copy_dedup_ms'] == 600.0
    assert 'extend_copy_ms' not in d
    assert abs(out['ingest_hold_over_lock_wait'] - 900.0 / 600.0) < 1e-9
    assert abs(out['copy_dedup_plus_commit_over_extend'] - 1.0) < 1e-9
    # O2b-era line: tail present and parsed.
    rows2 = [r.replace('extend_commit_ms=%d' % (i * 80),
                       'extend_commit_ms=%d extend_copy_ms=%d extend_dedup_ms=%d recheck_n=%d'
                       % (i * 80, i * 60, i * 140, 1 if i else 0))
             for i, r in enumerate(rows)]
    p2 = _write(rows2, 'synth_lock_o2b.log')
    recs2 = parse_lock_profile(p2)
    assert recs2[-1]['extend_copy_ms'] == 300.0 and recs2[-1]['extend_dedup_ms'] == 700.0
    assert recs2[-1]['recheck_n'] == 1.0
    out2 = lock_profile_window(recs2, 1005.0, 1020.0, sum_lock_wait_ms=600.0, n_lock_wait=3)
    assert out2['copy_plus_dedup_subsplit']['recheck_n'] == 0.0
    print('[test_lock_profile] parse + window conservation (O2a/O2b formats) PASS')


def check_gap_closure():
    rows = []
    for i in range(5):
        ts_ = 1000.0 + i * 0.070
        lw = 20.0 + i
        tr = 30.0 + i
        ih = 10.0 + i * 2
        rows.append(f'[WARN] [{ts_:.3f}, 0.0]: [TIMING_SUB] raster=1ms lock_wait=%.0fms '
                    f'other=0ms of_render=5ms' % lw)
        rows.append(f'[WARN] [{ts_ + 0.001:.3f}, 0.0]: [LOCK_PROFILE] '
                    f'train_hold_ms={tr*i} train_hold_n={i} '
                    f'ingest_wait_ms=0 ingest_wait_n=0 '
                    f'ingest_hold_ms={ih*i} ingest_hold_n={i} '
                    f'extend_ms=0 extend_n=0 extend_noop_n=0 '
                    f'extend_copy_dedup_ms=0 extend_commit_ms=0')
    p = _write(rows, 'synth_gap.log')
    recs = parse_lock_profile(p)
    assert len(recs) == 5 and recs[-1]['paired_lock_wait_ms'] is not None
    gc = gap_closure_per_iteration(recs, 999.0, 1001.0)
    assert gc and gc['n_pairs'] > 0, gc
    assert 'fraction_excess_le_nonlock_tol' in gc
    print('[test_lock_profile] gap-closure pairing PASS')


if __name__ == '__main__':
    check_class_line_roundtrip()
    check_parse_and_window()
    check_gap_closure()
    print('[test_lock_profile] ALL PASS')
