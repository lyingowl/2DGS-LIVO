#!/usr/bin/env python3
"""CPU-only preparation & launch-ready preflight for OXF-FULL-B1-R1.

Zero CUDA initialization (forces CUDA_VISIBLE_DEVICES="").
Performs:
  1. Verifies fresh single-run state for 20261119T_oxf_full_b1_r1 (no executed outputs).
  2. Checks build_b1_workcopy.py consistency and assembles an isolated full runnable
     workcopy at <RUN>/workcopy.
  3. Verifies subprocess Python imports resolve strictly inside <RUN>/workcopy.
  4. Materializes approved <RUN>/governance/release_plan.json and r3_manifest.json
     from CPU-FIX candidates (hard_limit_sec=480.0, work=419.0, target=360.0, rate=1.0,
     first_remaining_progress_sec=null, zero stale 140/160/170 tokens).
  5. Ensures the 360s full-window GT/TLS reference assets exist under
     output/cross_dataset/oxford_spires/geometry_b1_360s/ (distinct from frozen 140s).
  6. Checks host 6GB GPU presence (via nvidia-smi, no CUDA context), disk space,
     FIX replay manifest, official 128 eval manifest, and ROS master/no-rosbag state.
"""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ['CUDA_VISIBLE_DEVICES'] = ''

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
RUN_ID = '20261119T_oxf_full_b1_r1'
RUN = OX / 'runs' / RUN_ID
REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
SPLIT = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
CAND_DIR = OX / 'diagnostics' / 'oxf_b1_cpu_fix' / 'candidate_configs'
OFFICIAL_128 = OX / 'eval' / 'o2' / 'manifest_official_cam0_128.json'
TLS_360_DIR = OX / 'geometry_b1_360s'
B1_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1'
R3_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1_r3'
GS_PY = '/home/zcyf/anaconda3/envs/gs_env/bin/python'

if str(B1_DIR) not in sys.path:
    sys.path.insert(0, str(B1_DIR))
import r4_entry_gate  # noqa: E402


def _load_builder(r4_mode: bool = False):
    builder_path = (
        R3_DIR / 'build_b1_r3_workcopy.py' if r4_mode
        else B1_DIR / 'build_b1_workcopy.py'
    )
    spec = importlib.util.spec_from_file_location(builder_path.stem, str(builder_path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, builder_path


def _ensure_fresh_run(run_dir: Path, *, r4_mode: bool = False):
    if r4_mode and run_dir.exists():
        raise SystemExit(
            f'refusing R4 prep: target run directory already exists (use a fresh unused run_dir): {run_dir}'
        )
    for forbidden in (
        run_dir / 'model',
        run_dir / 'r4',
        run_dir / 'terminal_checkpoint',
        run_dir / 'eval_b1',
        run_dir / 'governance' / 'guard_status.json',
        run_dir / 'governance' / 'ready_runtime.json',
        run_dir / 'train_console.log',
        run_dir / 'LEAK_STOP_ABORT.json',
    ):
        if forbidden.exists():
            raise SystemExit(f'refusing prep: executed run artifact already exists: {forbidden}')


def _prepare_workcopy(builder, builder_path: Path, run_dir: Path, *, r4_mode: bool = False):
    chk = subprocess.run(
        [GS_PY, str(builder_path), '--check'],
        capture_output=True, text=True, check=False,
    )
    if chk.returncode != 0:
        raise SystemExit(f'{builder_path.name} --check failed:\n{chk.stdout}\n{chk.stderr}')
    wc = run_dir / 'workcopy'
    if wc.exists():
        if r4_mode:
            raise SystemExit(f'refusing R4 prep: existing workcopy directory not allowed: {wc}')
        # Verify patched files match builder.build() exactly; refuse stale partial dirs.
        built = builder.build()
        for rel, text in built.items():
            p = wc / rel
            if not p.is_file() or p.read_text() != text:
                raise SystemExit(f'existing workcopy differs from B1 build at {p}; remove clean unused workcopy or inspect')
        if not (wc / 'utils' / 'causal_replay.py').is_file():
            raise SystemExit(f'existing workcopy is incomplete (missing utils/causal_replay.py): {wc}')
        return wc, 'verified_existing_assembled'
    run_dir.mkdir(parents=True, exist_ok=True)
    builder.assemble(str(wc))
    return wc, 'newly_assembled'


def _verify_imports(wc: Path, *, r4_mode: bool = False):
    extra = (
        ", 'has_resolver': hasattr(utils.causal_replay, 'resolve_release_plan_source_bag_run_id')"
        if r4_mode else ''
    )
    code = (
        "import json, os, sys; "
        "os.environ['CUDA_VISIBLE_DEVICES']=''; "
        "sys.path.insert(0, '/opt/ros/noetic/lib/python3/dist-packages'); "
        f"sys.path.insert(0, {str(wc)!r}); "
        "import torch, rospy, scene, scene.oxf_gate_pose_continuity, "
        "utils.causal_replay, utils.oxford_source, utils.tmr_flow, utils.tmr_boundary; "
        "out = {"
        "  'cuda_initialized': bool(torch.cuda.is_initialized()), "
        "  'scene': scene.__file__, "
        "  'oxf_gate': scene.oxf_gate_pose_continuity.__file__, "
        "  'causal_replay': utils.causal_replay.__file__, "
        "  'oxford_source': utils.oxford_source.__file__, "
        "  'tmr_flow': utils.tmr_flow.__file__, "
        "  'tmr_boundary': utils.tmr_boundary.__file__"
        f"{extra}"
        "}; "
        "print(json.dumps(out))"
    )
    env = dict(os.environ, CUDA_VISIBLE_DEVICES='', PYTHONPATH=str(wc))
    proc = subprocess.run([GS_PY, '-c', code], capture_output=True, text=True, env=env, check=True)
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    if info['cuda_initialized']:
        raise SystemExit('CUDA was unexpectedly initialized during CPU import check')
    if r4_mode and not info.get('has_resolver'):
        raise SystemExit('R3 workcopy missing resolve_release_plan_source_bag_run_id')
    wc_prefix = str(wc.resolve()) + os.sep
    for k, path_str in info.items():
        if k in ('cuda_initialized', 'has_resolver'):
            continue
        if not str(Path(path_str).resolve()).startswith(wc_prefix):
            raise SystemExit(f'import {k} resolved outside assembled workcopy: {path_str}')
    if r4_mode:
        r4_entry_gate.verify_r3_workcopy_layout(wc)
    return info


def _write_approved_configs(
    wc: Path,
    run_dir: Path,
    *,
    run_id: str,
    replay_dir: Path,
    r4_mode: bool = False,
    source_bag_run_id: object = None,
    rp_cand_path: object = None,
    r3_cand_path: object = None,
):
    gov = run_dir / 'governance'
    gov.mkdir(parents=True, exist_ok=True)

    rp_cand = json.loads((rp_cand_path or (CAND_DIR / 'release_plan_candidate.json')).read_text())
    r3_cand = json.loads((r3_cand_path or (CAND_DIR / 'r3_manifest_candidate.json')).read_text())

    if r4_mode:
        sys.path.insert(0, str(wc))
        try:
            from utils.tmr_boundary import expected_r3_wall_budget_sec
            rp, r3, actual_replay = r4_entry_gate.build_and_validate_r4_configs(
                rp_cand,
                r3_cand,
                run_id=run_id,
                source_bag_run_id=str(source_bag_run_id),
                replay_dir=replay_dir,
                split_path=SPLIT,
                hard_limit_sec=r4_entry_gate.DEFAULT_HARD_LIMIT_SEC,
                expected_r3_wall_budget_fn=expected_r3_wall_budget_sec,
            )
        finally:
            if sys.path and sys.path[0] == str(wc):
                sys.path.pop(0)
        rp_path = gov / 'release_plan.json'
        r3_path = gov / 'r3_manifest.json'
        rp_path.write_text(json.dumps(rp, indent=2) + '\n')
        r3_path.write_text(json.dumps(r3, indent=2) + '\n')
        return {'release_plan': str(rp_path), 'r3_manifest': str(r3_path), 'replay_identity': actual_replay}

    if rp_cand.get('replay_dir') != str(replay_dir):
        raise SystemExit(f'candidate replay_dir mismatch: {rp_cand.get("replay_dir")}')
    if r3_cand.get('identity_split_manifest') != str(SPLIT):
        raise SystemExit(f'candidate split mismatch: {r3_cand.get("identity_split_manifest")}')

    rp = dict(rp_cand)
    rp.pop('recommended_safe_hard_limit_sec', None)
    rp.update({
        'status': 'APPROVED_FOR_OXF_FULL_B1_R1',
        'run_id': run_id,
        'target_progress_sec': 360.0,
        'rate': 1.0,
        'ready_budget_sec': 419.0,
        'hard_limit_sec': 480.0,
        'stop_margin_sec': 0.5,
        'deadline_offset_sec': 419.0,
        'deadline_definition': (
            'internal R3/R4 StopGate closes new work at C = real READY + 418.5 s '
            'and shared terminal deadline D = real READY + 419.0 s (after replay end READY + 418.039 s); '
            'binding external guard hard limit is launch + 480.0 s'
        ),
        'first_remaining_progress_sec': None,
    })

    r3 = dict(r3_cand)
    r3.update({
        'status': 'APPROVED_FOR_OXF_FULL_B1_R1',
        'run_id': run_id,
        'target_progress_sec': 360.0,
        'targets_sec': [360.0],
        'checkpoint_targets_sec': [360.0],
        'wall_budget_sec': 419.0,
        'deadline_offset_sec': 419.0,
        'external_guard_hard_limit_sec': 480.0,
        'external_guard_anchor': 'process_launch_monotonic',
    })

    stale_budget_nums = {140.0, 160.0, 170.0}
    for cfg_name, cfg in (('release_plan', rp), ('r3_manifest', r3)):
        for key in ('target_progress_sec', 'ready_budget_sec', 'deadline_offset_sec',
                    'hard_limit_sec', 'ready_sec', 'work_sec', 'budget_sec',
                    'wall_budget_sec', 'external_guard_hard_limit_sec'):
            val = cfg.get(key)
            if val is not None and not isinstance(val, bool) and float(val) in stale_budget_nums:
                raise SystemExit(f'stale budget value {val!r} in {cfg_name}.{key}')
        for seq_key in ('targets_sec', 'checkpoint_targets_sec'):
            for val in (cfg.get(seq_key) or []):
                if val is not None and not isinstance(val, bool) and float(val) in stale_budget_nums:
                    raise SystemExit(f'stale budget value {val!r} in {cfg_name}.{seq_key}')
    rp_text = json.dumps(rp, indent=2) + '\n'
    r3_text = json.dumps(r3, indent=2) + '\n'

    sys.path.insert(0, str(wc))
    try:
        from utils.tmr_boundary import expected_r3_wall_budget_sec
        if float(expected_r3_wall_budget_sec(r3)) != 419.0:
            raise SystemExit('expected_r3_wall_budget_sec(r3) != 419.0')
    finally:
        sys.path.pop(0)

    rp_path = gov / 'release_plan.json'
    r3_path = gov / 'r3_manifest.json'
    rp_path.write_text(rp_text)
    r3_path.write_text(r3_text)
    return {'release_plan': str(rp_path), 'r3_manifest': str(r3_path)}


def _check_gpu_and_host():
    gpu_info = {'checked': False}
    try:
        p = subprocess.run(
            ['nvidia-smi', '--query-gpu=name,memory.total,memory.free', '--format=csv,noheader'],
            capture_output=True, text=True, check=True,
        )
        gpu_info = {'checked': True, 'nvidia_smi': p.stdout.strip().splitlines()}
    except Exception as exc:
        gpu_info = {'checked': False, 'error': str(exc)}

    usage = shutil.disk_usage(str(OX))
    ros_master_ok = False
    ros_master_uri = os.environ.get('ROS_MASTER_URI', 'http://localhost:11311')
    try:
        import xmlrpc.client
        code, _, _ = xmlrpc.client.ServerProxy(ros_master_uri).getUri('/b1_r1_cpu_prep')
        ros_master_ok = (code == 1)
    except Exception:
        ros_master_ok = False

    rosbag_active = subprocess.run(
        ['pgrep', '-af', 'rosbag[[:space:]]+play'],
        capture_output=True, text=True, check=False,
    ).returncode == 0

    return {
        'gpu': gpu_info,
        'disk_free_gib': round(usage.free / (1 << 30), 3),
        'ros_master_uri': ros_master_uri,
        'ros_master_reachable': ros_master_ok,
        'rosbag_play_active': rosbag_active,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--skip-tls-build', action='store_true',
                    help='Skip building 360s TLS if not present (still checks existing).')
    ap.add_argument('--r4', action='store_true',
                    help='Opt-in R4 entry wiring (uses build_b1_r3_workcopy + config_and_gate_r3).')
    ap.add_argument('--run-id', default='',
                    help='Override training run_id (R4 defaults to 20261122T_oxf_full_b1_r4).')
    ap.add_argument('--run-dir', default='',
                    help='Override target run directory (defaults to <OX>/runs/<run_id>).')
    ap.add_argument('--replay-dir', default='',
                    help='Override replay directory (defaults to frozen FIX replay).')
    ap.add_argument('--source-bag-run-id', default=None,
                    help='Override frozen source_bag_run_id in R4 mode (default: 20261119T_oxf_ram_fix).')
    ap.add_argument('--rp-cand', default='',
                    help='Optional override path to release_plan_candidate.json.')
    ap.add_argument('--r3-cand', default='',
                    help='Optional override path to r3_manifest_candidate.json.')
    args = ap.parse_args(argv)

    r4_mode = bool(args.r4)
    if r4_mode:
        run_id = args.run_id or r4_entry_gate.DEFAULT_R4_RUN_ID
        source_bag_run_id = (
            args.source_bag_run_id if args.source_bag_run_id is not None
            else r4_entry_gate.DEFAULT_SOURCE_BAG_RUN_ID
        )
    else:
        run_id = args.run_id or RUN_ID
        source_bag_run_id = args.source_bag_run_id

    run_dir = Path(args.run_dir).resolve() if args.run_dir else (OX / 'runs' / run_id)
    replay_dir = Path(args.replay_dir).resolve() if args.replay_dir else REPLAY
    rp_cand_path = Path(args.rp_cand).resolve() if args.rp_cand else None
    r3_cand_path = Path(args.r3_cand).resolve() if args.r3_cand else None

    _ensure_fresh_run(run_dir, r4_mode=r4_mode)
    if not (replay_dir / 'manifest.jsonl').is_file():
        raise SystemExit(f'missing FIX replay manifest: {replay_dir / "manifest.jsonl"}')
    if not SPLIT.is_file():
        raise SystemExit(f'missing official split manifest: {SPLIT}')
    if not OFFICIAL_128.is_file():
        raise SystemExit(f'missing official 128 eval manifest: {OFFICIAL_128}')
    m128 = json.loads(OFFICIAL_128.read_text())
    if m128.get('counts') != {'in': 23, 'out': 105} or m128.get('total') != 128:
        raise SystemExit(f'unexpected official 128 manifest counts: {m128.get("counts")}')

    if r4_mode:
        # Fail closed on bad run_id / source_bag_run_id / replay_dir / candidate configs BEFORE touching run_dir.
        rp_cand_obj = json.loads((rp_cand_path or (CAND_DIR / 'release_plan_candidate.json')).read_text())
        r3_cand_obj = json.loads((r3_cand_path or (CAND_DIR / 'r3_manifest_candidate.json')).read_text())
        r4_entry_gate.build_and_validate_r4_configs(
            rp_cand_obj,
            r3_cand_obj,
            run_id=run_id,
            source_bag_run_id=source_bag_run_id,
            replay_dir=replay_dir,
            split_path=SPLIT,
            hard_limit_sec=r4_entry_gate.DEFAULT_HARD_LIMIT_SEC,
        )

    builder, builder_path = _load_builder(r4_mode=r4_mode)
    wc, wc_state = _prepare_workcopy(builder, builder_path, run_dir, r4_mode=r4_mode)
    imports = _verify_imports(wc, r4_mode=r4_mode)
    cfgs = _write_approved_configs(
        wc,
        run_dir,
        run_id=run_id,
        replay_dir=replay_dir,
        r4_mode=r4_mode,
        source_bag_run_id=source_bag_run_id,
        rp_cand_path=rp_cand_path,
        r3_cand_path=r3_cand_path,
    )

    tls_meta = TLS_360_DIR / 'tls_prepare_360s.json'
    tls_npy = TLS_360_DIR / 'tls_roi_360s_voxel002.npy'
    ref_npy = TLS_360_DIR / 'reference_trajectory_360s.npy'
    tls_ready = tls_meta.is_file() and tls_npy.is_file() and ref_npy.is_file()
    if not tls_ready and not args.skip_tls_build:
        subprocess.run([GS_PY, str(B1_DIR / 'b1_tls_prepare.py')], check=True)
        tls_ready = tls_meta.is_file() and tls_npy.is_file() and ref_npy.is_file()

    host = _check_gpu_and_host()
    if host['rosbag_play_active']:
        raise SystemExit('rosbag play is active; stop it before proceeding')

    report = {
        'schema': 'oxf-b1-r4-cpu-preflight-v1' if r4_mode else 'oxf-b1-r1-cpu-preflight-v1',
        'mode': 'r4' if r4_mode else 'r1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'run_id': run_id,
        'source_bag_run_id': source_bag_run_id,
        'run_dir': str(run_dir),
        'workcopy': str(wc),
        'workcopy_state': wc_state,
        'builder': str(builder_path),
        'imports': imports,
        'configs': cfgs,
        'replay_dir': str(replay_dir),
        'split_manifest': str(SPLIT),
        'official_128_manifest': str(OFFICIAL_128),
        'tls_360s_ready': tls_ready,
        'tls_360s_dir': str(TLS_360_DIR),
        'host': host,
    }
    report_path = run_dir / 'governance' / 'preflight_cpu_report.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({
        'mode': report['mode'],
        'run_id': run_id,
        'source_bag_run_id': source_bag_run_id,
        'workcopy_state': wc_state,
        'cuda_initialized': imports['cuda_initialized'],
        'tls_360s_ready': tls_ready,
        'ros_master_reachable': host['ros_master_reachable'],
        'rosbag_play_active': host['rosbag_play_active'],
        'disk_free_gib': host['disk_free_gib'],
        'report': str(report_path),
    }, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
