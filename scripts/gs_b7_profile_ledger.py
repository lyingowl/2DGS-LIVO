#!/usr/bin/env python3
"""GS-B7 B7-1 consolidation: host categories + R4 ledger lock split + bounds.

Reads the profiler CSV/summary and the R4 ledger from the same attempt, then
writes one machine-readable decomposition:

  * exclusive host categories (from gs_b7_profile_analyze.py output),
  * GPU event times (raster/backward, read once at finalize),
  * the R4 ledger's own ``lock_request_to_acquire_ns`` (Gaussian-writer lock
    wait, directly measured by the submit ledger) and
    ``submit_to_completion_ns``,
  * hard upper bounds for the two approved fix categories, the 25 % recovery
    requirement, and the resulting decision fields.
"""
import argparse
import csv
import json
import sqlite3
import statistics
from pathlib import Path


def _stats(values):
    values = sorted(float(v) for v in values)
    n = len(values)
    if not n:
        return dict(n=0, mean=None, p50=None, p95=None)
    def pct(q):
        k = (n - 1) * q
        lo, hi = int(k), min(int(k) + 1, n - 1)
        return values[lo] + (values[hi] - values[lo]) * (k - lo)
    return dict(n=n, mean=sum(values) / n, p50=pct(0.5), p95=pct(0.95))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--profile-dir', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    attempt = Path(args.attempt)
    profile = Path(args.profile_dir)
    summary = json.loads((profile / 'profile_summary.json').read_text())
    analysis = json.loads((profile / 'profile_analysis.json').read_text())
    with open(profile / 'profile_attempts.csv', newline='') as stream:
        rows = list(csv.DictReader(stream))
    starts = [int(float(r['cycle_mono_ns'])) for r in rows]
    ends = [int(float(r['cycle_mono_ns'])) + int(float(r['cycle_ms']) * 1e6)
            for r in rows]
    lo, hi = min(starts), max(ends)

    db = sqlite3.connect(str(attempt / 'b7_profile/r4/events.sqlite3'))
    def ledger(stage, field):
        values = []
        for ns, payload in db.execute(
                'select monotonic_ns,payload from events where stage = ?',
                (stage,)):
            if lo <= ns <= hi:
                value = json.loads(payload).get(field)
                if value is not None:
                    values.append(value / 1e6)
        return _stats(values)

    lock_wait = ledger('optimizer_lock_acquired', 'lock_request_to_acquire_ns')
    submit_to_completion = ledger('optimizer_sync_completed',
                                  'submit_to_completion_ns')
    request_to_submit = ledger('optimizer_step_submitted',
                               'lock_request_to_submit_ns')

    def corr(a, b):
        n = len(a)
        ma, mb = sum(a) / n, sum(b) / n
        va = sum((x - ma) ** 2 for x in a) ** 0.5
        vb = sum((y - mb) ** 2 for y in b) ** 0.5
        if va == 0.0 or vb == 0.0:
            return None
        return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb)

    points = [float(r['n_points']) for r in rows]
    digest = [float(r['r4_digest_ms']) for r in rows]
    prep = [float(r['prep_zeros_alloc_ms']) for r in rows]
    scaling = dict(
        n_points=[min(points), max(points)],
        corr_r4_digest_vs_points=corr(digest, points),
        corr_prep_zeros_vs_points=corr(prep, points),
        r4_digest_first10_ms=statistics.mean(digest[:10]),
        r4_digest_last10_ms=statistics.mean(digest[-10:]),
        points_first10=statistics.mean(points[:10]),
        points_last10=statistics.mean(points[-10:]),
        note='narrow 24-28k window; an extrapolation to 140k would be unmeasured',
    )

    def combo(fn):
        return _stats([fn(r) for r in rows])

    derived = dict(
        r4_combined=combo(lambda r: float(r['r4_ms']) + float(r['r4_digest_ms'])),
        r4_receipt=combo(lambda r: float(r['r4_ms'])),
        optimizer_excl_digest=combo(
            lambda r: float(r['optimizer_ms']) - float(r['r4_digest_ms'])),
        note=('r4/optimizer rows are recomputed per attempt then summarised; '
              'percentiles are not added'),
    )

    cats = analysis['host_categories']
    cycle_mean = analysis['cycle']['mean']
    # Throughput +25% means T / 1.25, i.e. T - T/1.25 = 0.2*T of wall time must
    # be removed (not 0.25*T).
    required_25_ms = 0.2 * cycle_mean
    required_25_formal_ms = 0.2 * 78.125  # plan's 12.8 iter/s reference
    prep_zeros = analysis['nested']['prep_zeros_alloc']['mean']
    prep_wall = _stats([float(r['render_prep_wall_ms']) for r in rows])['mean']
    render_prep_outer = cats['render_prep']['mean']
    render_prep_unseparated = render_prep_outer - prep_wall
    payload = dict(
        schema='gs-b7-profile-decomposition-v1',
        attempt=str(attempt),
        window=summary,
        n_attempts=summary['attempts'],
        valid_completions=summary['valid_completions'],
        points=dict(first=summary['n_points_first'], last=summary['n_points_last']),
        cycle_ms=analysis['cycle'],
        host_categories=cats,
        nested=analysis['nested'],
        gpu=analysis['gpu'],
        ranking=analysis['ranking'],
        top2=analysis['top2'],
        top2_note=('top2 is the order among the classified categories only; the '
                   'unclassified residual is larger than the second item, so the '
                   'true top-2 is not established'),
        closure_residual_ms=analysis['closure_residual_mean_ms'],
        ledger=dict(gaussian_lock_wait_ms=lock_wait,
                    lock_request_to_submit_ms=request_to_submit,
                    submit_to_completion_ms=submit_to_completion),
        selection_only_ms=(cats['select_lock']['mean'] - lock_wait['mean']),
        scaling_within_window=scaling,
        derived_combined=derived,
        required_25pct_recovery_ms=required_25_ms,
        required_25pct_rule='T - T/1.25 = 0.2*T; the window cycle mean is 0.2*T',
        required_25pct_formal_reference_ms=required_25_formal_ms,
        formal_reference_note=('15.625 ms assumes the plan reference 12.8 iter/s '
                               '(78.125 ms/step); not measured this round'),
        coverage_and_measured_intervals=dict(
            prep_zeros_alloc=dict(
                measured_ms=prep_zeros,
                scope=('gaussian_renderer.render step 1 only: Python '
                       'torch.zeros_like(get_xyz)+0 and retain_grad'),
                excludes=('C++ RasterizeGaussiansCUDA torch::full outputs, '
                          'torch::empty({0}) workspace tensors and '
                          'resizeFunctional resize_/contiguous growth; also the '
                          'rasterizer call host time and render post host time'),
                cxx_workspace_ms=None,
                cxx_workspace_status='not measured by this profile',
                render_prep_outer_ms=render_prep_outer,
                render_prep_python_prep_ms=prep_wall,
                render_prep_unseparated_ms=render_prep_unseparated,
            ),
            readback=dict(
                post_render_plus_loss_span_ms=(cats['post_render']['mean']
                                               + cats['loss']['mean']),
                scope=('host spans that contain the .item()/bool(tensor) reads, '
                       'but also GPU-dependent enqueue/branch work'),
                readback_only_ms=None,
                readback_only_status=('the individual readback stalls are not '
                                      'isolated; the span is not an upper bound'),
            ),
            r4_digest=dict(
                measured_ms=analysis['nested']['r4_digest']['mean'],
                scope=('optimizer receipt digest inside GaussianModel.'
                       'optimizer_step: two full-parameter D2H copies + SHA-256, '
                       'before and after self.optimizer.step'),
            ),
        ),
        unattributed_residual_ms=analysis['closure_residual_mean_ms'],
        classified_top2=analysis['top2'],
        residual_exceeds_second_classified=bool(
            analysis['closure_residual_mean_ms']
            > (cats['r4']['mean'] + analysis['nested']['r4_digest']['mean'])),
        decision=dict(
            four_runs_started=False,
            classification_complete=False,
            top2_scope='classified categories only',
            top2_classified=analysis['top2'],
            fix_selection_possible=False,
            reason=('the unclassified residual is larger than the second '
                    'classified category, so the true top-2 is not established; '
                    'the approved fix categories are not individually isolated by '
                    'this profile (C++ workspace and per-readback costs have no '
                    'direct measurement). Current evidence is insufficient to '
                    'select an approved fix, so B7-2/B7-3 are not started.'),
            note=('this is a coverage/evidence stop, not a proof that the two '
                  'approved categories are below the 25% requirement'),
        ),
        notes=[
            'host categories are exclusive time.monotonic spans from the profiler',
            'ledger lock wait is the submit ledger own clock (monotonic_ns)',
            'GPU event times are never added to the host closure',
            'r4_digest is nested inside the optimizer span and attributed to R4',
        ])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: payload[k] for k in
                      ('top2', 'closure_residual_ms', 'selection_only_ms',
                       'required_25pct_recovery_ms',
                       'required_25pct_formal_reference_ms',
                       'coverage_and_measured_intervals', 'decision')},
                     indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
