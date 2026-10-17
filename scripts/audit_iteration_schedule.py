"""Static schedule-coverage audit for a planned train_slam.py run.

Context: several optimization/regularization schedule points in train_slam.py
were tuned against the *default* upstream 2DGS budget (iterations=30_000) and
are either hardcoded iteration thresholds or argparse defaults inherited from
arguments/__init__.py's OptimizationParams. When a SLAM/offline-replay
experiment runs for only a few thousand iterations (as most experiments in
this repo's history have), some of these schedule points silently never fire,
or fire at a moment that discards partially-converged training instead of
recovering. Two concrete cases found by manual code reading motivated this:

  - `lambda_normal = opt.lambda_normal if iteration > 7000 else 0.0` and
    `lambda_dist = opt.lambda_dist if iteration > 3000 else 0.0`
    (train_slam.py, hardcoded, no CLI override) -- normal-consistency loss
    contributes nothing to any run shorter than 7001 iterations.
  - `opacity_reset_interval` defaults to 3000 (arguments/__init__.py) and
    unconditionally zeroes ALL Gaussians' opacity via reset_opacity()
    whenever `iteration % opacity_reset_interval == 0`. In a several-thousand-
    iteration run this can fire once with very little runway left afterward
    for densification to rebuild opacity, making a late test-PSNR reading
    look like an under-fitting floor when it is actually a reset artifact.

This script doesn't run any training. It only evaluates the same iteration
arithmetic train_slam.py itself uses, against a planned `--iterations` budget
and (optionally) the same override flags you'd pass on the command line, and
reports which schedule points activate, how many times, and at what fraction
of the run -- so a bad interaction can be caught before spending GPU time on
a run, instead of after via CSV/tensorboard archaeology.

Usage:
    python3 scripts/audit_iteration_schedule.py --iterations 4000
    python3 scripts/audit_iteration_schedule.py --iterations 8000 --opacity_reset_interval 100000
    python3 scripts/audit_iteration_schedule.py --iterations 4000 --densify_from_iter 500 \\
        --densify_until_iter 15000 --densification_interval 100

All override flags default to the same values as arguments/__init__.py's
OptimizationParams / the hardcoded constants in train_slam.py, so omitting
them audits the actual default schedule.
"""

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))


# Default thresholds copied from train_slam.py; callers may override them to
# match a planned CLI run so the audit reflects the same schedule.
LAMBDA_NORMAL_FROM_ITER = 7000
LAMBDA_DIST_FROM_ITER = 3000
SH_DEGREE_UP_INTERVAL = 1000


def audit(iterations, densify_from_iter, densify_until_iter, densification_interval,
          opacity_reset_interval, position_lr_max_steps, max_sh_degree, white_background,
          lambda_normal_from_iter=LAMBDA_NORMAL_FROM_ITER,
          lambda_dist_from_iter=LAMBDA_DIST_FROM_ITER):
    report = []

    # --- lambda_normal / lambda_dist (hardcoded, no CLI override exists today)
    normal_active_iters = max(0, iterations - lambda_normal_from_iter)
    normal_frac = normal_active_iters / iterations if iterations else 0.0
    report.append({
        'name': 'lambda_normal (surface normal consistency)',
        'active': normal_active_iters > 0,
        'detail': (f'activates after iter {lambda_normal_from_iter}; with iterations={iterations} '
                   f'this run gets {normal_active_iters} active iterations ({normal_frac:.1%} of the run)'),
        'severity': 'ok' if normal_frac >= 0.2 else ('warn' if normal_active_iters > 0 else 'fail'),
    })

    dist_active_iters = max(0, iterations - lambda_dist_from_iter)
    dist_frac = dist_active_iters / iterations if iterations else 0.0
    report.append({
        'name': 'lambda_dist (depth distortion regularizer)',
        'active': dist_active_iters > 0,
        'detail': (f'activates after iter {lambda_dist_from_iter}; with iterations={iterations} '
                   f'this run gets {dist_active_iters} active iterations ({dist_frac:.1%} of the run)'),
        'severity': 'ok' if dist_frac >= 0.3 else ('warn' if dist_active_iters > 0 else 'fail'),
    })

    # --- opacity_reset_interval: how many times does it fire, and how much
    # runway is left after the LAST reset for densification to recover?
    reset_iters = [i for i in range(1, iterations + 1) if i % opacity_reset_interval == 0]
    if white_background and densify_from_iter <= iterations:
        # train_slam.py also resets once at iteration == densify_from_iter
        # when dataset.white_background is set.
        reset_iters = sorted(set(reset_iters) | {densify_from_iter})
    if reset_iters:
        last_reset = reset_iters[-1]
        runway_after_last_reset = iterations - last_reset
        runway_frac = runway_after_last_reset / iterations
        severity = 'ok' if runway_frac >= 0.3 else ('warn' if runway_frac >= 0.1 else 'fail')
        detail = (f'fires {len(reset_iters)}x at iters {reset_iters}; last reset at {last_reset}, '
                  f'leaving only {runway_after_last_reset} iterations ({runway_frac:.1%} of the run) '
                  f'for densification to rebuild opacity afterward')
    else:
        severity = 'ok'
        detail = f'never fires within iterations={iterations} (opacity_reset_interval={opacity_reset_interval})'
    report.append({'name': 'opacity_reset_interval (full-model opacity reset)',
                    'active': bool(reset_iters), 'detail': detail, 'severity': severity})

    # --- densify window coverage
    densify_start = min(densify_from_iter, iterations)
    densify_end = min(densify_until_iter, iterations)
    densify_active_iters = max(0, densify_end - densify_start)
    n_densify_cycles = densify_active_iters // densification_interval if densification_interval > 0 else 0
    densify_frac = densify_active_iters / iterations if iterations else 0.0
    report.append({
        'name': 'densify_from_iter..densify_until_iter window',
        'active': n_densify_cycles > 0,
        'detail': (f'window=[{densify_from_iter},{densify_until_iter}) clipped to run -> '
                   f'{densify_active_iters} active iterations ({densify_frac:.1%} of the run), '
                   f'~{n_densify_cycles} densify_and_prune cycles at interval={densification_interval}'),
        'severity': 'ok' if n_densify_cycles >= 5 else ('warn' if n_densify_cycles > 0 else 'fail'),
    })

    # --- SH degree progression
    sh_ups = min(max_sh_degree, iterations // SH_DEGREE_UP_INTERVAL)
    report.append({
        'name': 'oneupSHdegree progression',
        'active': sh_ups > 0,
        'detail': (f'reaches SH degree {sh_ups}/{max_sh_degree} by the end of the run '
                   f'(fires every {SH_DEGREE_UP_INTERVAL} iterations)'),
        'severity': 'ok' if sh_ups >= max_sh_degree else ('warn' if sh_ups > 0 else 'fail'),
    })

    # --- position lr decay progress
    lr_progress = min(1.0, iterations / position_lr_max_steps) if position_lr_max_steps else 1.0
    report.append({
        'name': 'position_lr exponential decay (xyz)',
        'active': True,
        'detail': (f'position_lr_max_steps={position_lr_max_steps}; run reaches {lr_progress:.1%} '
                   f'of the decay schedule by the final iteration (100% = fully decayed to lr_final)'),
        'severity': 'ok' if lr_progress >= 0.5 else ('warn' if lr_progress >= 0.1 else 'fail'),
    })

    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--iterations', type=int, required=True,
                         help='Planned total iteration budget for the run being audited.')
    parser.add_argument('--densify_from_iter', type=int, default=500)
    parser.add_argument('--densify_until_iter', type=int, default=15_000)
    parser.add_argument('--densification_interval', type=int, default=100)
    parser.add_argument('--opacity_reset_interval', type=int, default=3000)
    parser.add_argument('--position_lr_max_steps', type=int, default=30_000)
    parser.add_argument('--max_sh_degree', type=int, default=3)
    parser.add_argument('--white_background', action='store_true', default=False)
    parser.add_argument('--lambda_normal_from_iter', type=int, default=LAMBDA_NORMAL_FROM_ITER)
    parser.add_argument('--lambda_dist_from_iter', type=int, default=LAMBDA_DIST_FROM_ITER)
    args = parser.parse_args()

    print(f"Schedule audit for --iterations {args.iterations}\n")
    report = audit(
        args.iterations, args.densify_from_iter, args.densify_until_iter,
        args.densification_interval, args.opacity_reset_interval,
        args.position_lr_max_steps, args.max_sh_degree, args.white_background,
        args.lambda_normal_from_iter, args.lambda_dist_from_iter,
    )

    icon = {'ok': '[OK]  ', 'warn': '[WARN]', 'fail': '[FAIL]'}
    any_fail = False
    any_warn = False
    for item in report:
        print(f"{icon[item['severity']]} {item['name']}")
        print(f"        {item['detail']}")
        if item['severity'] == 'fail':
            any_fail = True
        elif item['severity'] == 'warn':
            any_warn = True

    print()
    if any_fail:
        print("Result: one or more schedule points NEVER activate at this iteration budget -- "
              "results from this run will not be comparable to a full-length (e.g. 30k-iter) run "
              "for those loss/regularization terms.")
        sys.exit(1)
    elif any_warn:
        print("Result: schedule is technically active but under-exercised (see WARN lines above) -- "
              "interpret results from those terms cautiously.")
        sys.exit(0)
    else:
        print("Result: all audited schedule points get meaningful runway at this iteration budget.")
        sys.exit(0)


if __name__ == "__main__":
    main()
