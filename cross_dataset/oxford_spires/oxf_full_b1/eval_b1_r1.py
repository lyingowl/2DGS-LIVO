#!/usr/bin/env python3
"""Independent B1 evaluation orchestrator (runs inside 180s oxford_guard.py group).

Pipeline:
  0. Fail closed if runtime leak abort exists or watchdog status != clean.
  1. oxford_eval_prepare.py b1-grad-roster -> gradient_roster.json (unbounded >128).
  2. oxford_eval_prepare.py b1-fit -> references_360s.json AND references_140s.json.
  3. oxford_eval_run.py (official NVS 128 + >128 depth/alpha/K/Twc export).
  4. oxford_eval_geometry.py for 360s_full_window AND 140s_frozen separately
     (each uses its own ROI & TLS reference; insufficient GT/reg -> not_measured).
  5. Write unified b1_eval_summary.json keeping NVS-128, 360s ROI, and 140s ROI distinct.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
PREPARE_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_prepare.py'
EVAL_RUN_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_run.py'
GEOM_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_geometry.py'

DEFAULT_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
DEFAULT_SPLIT = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
DEFAULT_MANIFEST_128 = OX / 'eval' / 'o2' / 'manifest_official_cam0_128.json'
DEFAULT_TLS_360 = OX / 'geometry_b1_360s' / 'tls_roi_360s_voxel002.npy'
DEFAULT_ROI_360 = OX / 'geometry_b1_360s' / 'reference_trajectory_360s.npy'
DEFAULT_META_360 = OX / 'geometry_b1_360s' / 'tls_prepare_360s.json'
DEFAULT_TLS_140 = OX / 'geometry' / 'tls_roi_voxel002.npy'
DEFAULT_ROI_140 = OX / 'geometry' / 'reference_trajectory_140s.npy'


def _run_step(cmd, env=None):
    proc = subprocess.Popen(cmd, env=env)
    try:
        rc = proc.wait()
    except BaseException:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        raise
    if rc != 0:
        raise SystemExit('step failed (rc=%d): %s' % (rc, ' '.join(str(x) for x in cmd)))


def _check_leak_gate(run_dir: Path):
    abort_path = run_dir / 'LEAK_STOP_ABORT.json'
    if abort_path.is_file():
        raise SystemExit('refusing eval: runtime leak abort present at %s' % abort_path)
    wd_path = run_dir / 'governance' / 'leak_watchdog_status.json'
    if not wd_path.is_file():
        raise SystemExit('refusing eval: missing leak_watchdog_status.json at %s' % wd_path)
    wd = json.loads(wd_path.read_text())
    if wd.get('status') != 'clean' or int(wd.get('leaks_detected', 1)) != 0:
        raise SystemExit('refusing eval: watchdog status not clean: %s' % wd)
    return wd


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--out-dir', default='')
    ap.add_argument('--repo', default='')
    ap.add_argument('--replay-dir', default=str(DEFAULT_REPLAY))
    ap.add_argument('--split', default=str(DEFAULT_SPLIT))
    ap.add_argument('--manifest', default=str(DEFAULT_MANIFEST_128))
    ap.add_argument('--tls-360', default=str(DEFAULT_TLS_360))
    ap.add_argument('--roi-360', default=str(DEFAULT_ROI_360))
    ap.add_argument('--meta-360', default=str(DEFAULT_META_360))
    ap.add_argument('--tls-140', default=str(DEFAULT_TLS_140))
    ap.add_argument('--roi-140', default=str(DEFAULT_ROI_140))
    ap.add_argument('--eval-run-script', default=str(EVAL_RUN_PY))
    ap.add_argument('--skip-lpips', action='store_true')
    ap.add_argument('--max-frames', type=int, default=0)
    ap.add_argument('--budget-sec', type=float, default=180.0)
    ap.add_argument('--r4', action='store_true',
                    help='Enforce full R4 post-train gate (READY, R3 no measurement_stopped, closed R4, .pth checkpoint).')
    args = ap.parse_args(argv)

    started = time.time()
    run_dir = Path(args.run_dir).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (run_dir / 'eval_b1')
    repo = Path(args.repo).resolve() if args.repo else (run_dir / 'workcopy')
    py = sys.executable

    def _sig_exit(signum, _frame):
        raise SystemExit(128 + int(signum))
    signal.signal(signal.SIGTERM, _sig_exit)
    signal.signal(signal.SIGINT, _sig_exit)

    if args.r4:
        b1_dir = Path(__file__).resolve().parent
        if str(b1_dir) not in sys.path:
            sys.path.insert(0, str(b1_dir))
        import r4_entry_gate
        gate_info = r4_entry_gate.check_train_run_ready_for_eval_r4(run_dir)
        wd = gate_info['watchdog']
    else:
        wd = _check_leak_gate(run_dir)

    out_dir.mkdir(parents=True, exist_ok=True)
    r4_events = run_dir / 'r4' / 'events.jsonl'
    ckpt_dir = run_dir / 'terminal_checkpoint'
    r3_term = run_dir / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json'

    roster_path = out_dir / 'gradient_roster.json'
    roster_cmd = [
        py, str(PREPARE_PY), 'b1-grad-roster',
        '--r4-events', str(r4_events),
        '--replay-dir', str(args.replay_dir),
        '--out', str(roster_path),
        '--split', str(args.split),
        '--checkpoint', str(ckpt_dir),
    ]
    if r3_term.is_file():
        roster_cmd.extend(['--r3-terminal', str(r3_term)])
    _run_step(roster_cmd)

    ref_360 = out_dir / 'references_360s.json'
    _run_step([
        py, str(PREPARE_PY), 'b1-fit',
        '--admitted', str(roster_path),
        '--out', str(ref_360),
        '--roi-kind', '360s_full_window',
        '--roi-ref', str(args.roi_360),
        '--roi-meta', str(args.meta_360),
    ])

    ref_140 = out_dir / 'references_140s.json'
    _run_step([
        py, str(PREPARE_PY), 'b1-fit',
        '--admitted', str(roster_path),
        '--out', str(ref_140),
        '--roi-kind', '140s_frozen',
    ])

    nvs_dir = out_dir / 'nvs_and_depth'
    eval_cmd = [
        py, str(args.eval_run_script),
        '--repo', str(repo),
        '--checkpoint', str(ckpt_dir),
        '--manifest', str(args.manifest),
        '--references', str(ref_360),
        '--admitted-manifest', str(roster_path),
        '--out', str(nvs_dir),
        '--budget-sec', str(args.budget_sec),
        '--allow-over-128',
        '--expected-admitted-schema', 'oxford-b1-gradient-roster-v1',
        '--expected-roi-kind', '360s_full_window',
    ]
    if args.skip_lpips:
        eval_cmd.append('--skip-lpips')
    if args.max_frames:
        eval_cmd.extend(['--max-frames', str(args.max_frames)])
    _run_step(eval_cmd)

    geom_360_dir = out_dir / 'geometry_360s'
    _run_step([
        py, str(GEOM_PY),
        '--depth-dir', str(nvs_dir / 'admitted_depth'),
        '--admitted-manifest', str(roster_path),
        '--references', str(ref_360),
        '--tls', str(args.tls_360),
        '--roi-ref', str(args.roi_360),
        '--out', str(geom_360_dir),
        '--allow-over-128',
        '--expected-admitted-schema', 'oxford-b1-gradient-roster-v1',
        '--expected-roi-kind', '360s_full_window',
        '--write-not-measured-on-blocked',
    ])

    geom_140_dir = out_dir / 'geometry_140s'
    _run_step([
        py, str(GEOM_PY),
        '--depth-dir', str(nvs_dir / 'admitted_depth'),
        '--admitted-manifest', str(roster_path),
        '--references', str(ref_140),
        '--tls', str(args.tls_140),
        '--roi-ref', str(args.roi_140),
        '--out', str(geom_140_dir),
        '--allow-over-128',
        '--expected-admitted-schema', 'oxford-b1-gradient-roster-v1',
        '--expected-roi-kind', '140s_frozen',
        '--write-not-measured-on-blocked',
    ])

    roster = json.loads(roster_path.read_text())
    eval_sum = json.loads((nvs_dir / 'summary.json').read_text())
    g360 = json.loads((geom_360_dir / 'geometry_metrics.json').read_text())
    g140 = json.loads((geom_140_dir / 'geometry_metrics.json').read_text())
    summary = {
        'schema': 'oxf-b1-eval-summary-v1',
        'entry_mode': 'r4' if args.r4 else 'r1',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'run_dir': str(run_dir),
        'watchdog': wd,
        'gradient_roster': {
            'path': str(roster_path),
            'schema': roster.get('schema'),
            'gradient_attribution_closed': roster.get('gradient_attribution_closed'),
            'unique_gradient_cameras': roster.get('unique_gradient_cameras'),
            'effective_optimizer_completed_events': roster.get('effective_optimizer_completed_events'),
        },
        'official_nvs_128': {
            'n_frames': eval_sum.get('n_frames'),
            'in': eval_sum.get('in'),
            'out': eval_sum.get('out'),
            'all': eval_sum.get('all'),
            'admitted_export_count': (eval_sum.get('admitted_export') or {}).get('count'),
        },
        'geometry_360s_full_window': {
            'roi_kind': g360.get('roi_kind'),
            'status': g360.get('status'),
            'verified_cameras': g360.get('verified_cameras'),
            'metrics': g360.get('metrics'),
            'blocked_reasons': g360.get('blocked_reasons'),
        },
        'geometry_140s_frozen_historical': {
            'roi_kind': g140.get('roi_kind'),
            'status': g140.get('status'),
            'verified_cameras': g140.get('verified_cameras'),
            'metrics': g140.get('metrics'),
            'blocked_reasons': g140.get('blocked_reasons'),
            'note': 'historical comparability only; distinct from 360s_full_window',
        },
        'wall_sec': time.time() - started,
        'budget_sec': float(args.budget_sec),
    }
    (out_dir / 'b1_eval_summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    print('[b1-eval] done wall=%.2fs nvs=%s geom360=%s geom140=%s'
          % (summary['wall_sec'], eval_sum.get('n_frames'), g360.get('status'), g140.get('status')))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
