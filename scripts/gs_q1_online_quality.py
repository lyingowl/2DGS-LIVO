#!/usr/bin/env python3
"""GS-Q1 task-local single-arm online quality run.

This is intentionally a thin adapter over the already-reviewed KF-E/KF-STOP
runner.  It does not implement a new scheduler, stop rule, service counter or
quality metric.  Its only additions are:

* prepare one ``ctl_s0`` package with N0/window32/reset0.1/AUX-skip;
* append ``--tmr_terminal_checkpoint_dir`` so the exact terminal map can be
  rendered again after the run (SSIM/visual inspection);
* execute exactly one already-authorized run with the existing stop gate.

No arm comparison, parameter sweep, D5 detector or dynamic cleanup is started.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_kf_e_runner as runner  # noqa: E402
import tm_kf_stop_gate as stop_entry  # noqa: E402

PACKAGE = ROOT / 'output/s6/gs_quality_service_q1/online_run/package'
TERMINAL = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
            'fixed40_eval_manifest.json')
ALTERNATIVES = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
                'fixed40_pose_alternatives.json')


def _read(path):
    return json.loads(Path(path).read_text())


def prepare(package=PACKAGE):
    package = Path(package).resolve()
    report = runner.prepare(
        package=package,
        terminal_eval_manifest=TERMINAL,
        dataset=ROOT,
        run_ids=('ctl_s0',),
        pose_alternatives=ALTERNATIVES,
    )
    # Record the one extra output path in the arm config/commands for audit.
    for arm in ('ctl_s0',):
        cfg_path = package / 'runs' / arm / 'slam_cfg.json'
        cfg = _read(cfg_path)
        cfg['tmr_terminal_checkpoint_dir'] = str(
            package / 'runs' / arm / 'terminal_checkpoint')
        cfg_path.write_text(json.dumps(cfg, indent=2, sort_keys=True) + '\n')
    return report


def run(package=PACKAGE, execute=False):
    if not execute:
        raise SystemExit('refusing to start a GPU/ROS run without --execute')
    package = Path(package).resolve()
    with stop_entry._stop_patches(stop_entry.INDEX):
        old_train = runner._train_command

        def train_command(dataset, paths, cfg, run_id):
            cmd = old_train(dataset, paths, cfg, run_id)
            cmd += [
                '--tmr_terminal_checkpoint_dir',
                str(Path(paths['run_dir']) / 'terminal_checkpoint'),
            ]
            return cmd

        runner._train_command = train_command
        try:
            return runner.run(package=package, execute=True, arm='ctl_s0')
        finally:
            runner._train_command = old_train


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    exit_code = 0
    if args.mode == 'prepare':
        result = prepare(Path(args.package))
    else:
        result = run(Path(args.package), execute=args.execute)
        exit_code = 0 if result.get('ok') is True else 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
