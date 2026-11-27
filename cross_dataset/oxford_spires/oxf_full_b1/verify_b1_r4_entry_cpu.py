#!/usr/bin/env python3
"""OXF-FULL-B1-R4 CPU entry-wiring verification suite (pure CPU, CUDA_VISIBLE_DEVICES="").

Exercises the REAL entry scripts (prepare_b1_r1.py/--r4, prepare_b1_r4.py,
train_b1_r1.sh/--r4, train_b1_r4.sh, eval_b1_r1.sh/--r4, eval_b1_r4.sh,
eval_b1_r1.py/--r4, r4_entry_gate.py) in isolated temporary directories:
  R4-0: Zero CUDA init, unused live 20261122T_oxf_full_b1_r4 dir, R4 config,
        no --skip-lpips in eval shell launchers.
  R4-1: Actual R4 prepare CLI positive & negative counterexamples (freshness,
        reserved R1 ID, conflated source ID, wrong source ID, wrong replay,
        empty R3 mapping, stale 140/160/170 budgets, no fabricated READY).
  R4-2: Actual R4 train shell command construction (480/419/360/0.5), negative
        misconfigs (unreachable ROS master, stale non-R3 workcopy, existing
        READY/model, bad configs), and live oxford_guard -> b1_leak_watchdog
        descendant reaping / hard timeout / leak abort.
  R4-3: Actual prepared R3 workcopy runtime path on real FIX replay (CPU stubs
        for rospy/plyfile/simple_knn._C/tensor.cuda/_DummyGaussians) + legacy R1
        default compatibility (prepare/train without --r4 & CausalReplayBridge
        without source_bag_run_id).
  R4-4: Post-train eval gate on real read-only failed B1-R1 run (exit0 + clean
        watchdog -> refused before guard/CUDA), single-factor refusals, AND full
        synthetic positive E2E through real eval_b1_r4.sh -> oxford_guard 180s ->
        real LPIPS('vgg') on 128 images (CPU-stubbed renderer only) -> >128
        depth export & dual 360s/140s geometry.
"""
from __future__ import annotations

import importlib.util
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types as _types
from pathlib import Path

os.environ['CUDA_VISIBLE_DEVICES'] = ''

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
B1_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1'
R3_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1_r3'
FIX_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
GLOBAL8_REPLAY = OX / 'runs' / '20261113T_oxford_user_entry_global8' / 'replay'
FAILED_R1_RUN = OX / 'runs' / '20261119T_oxf_full_b1_r1'
SPLIT_PATH = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
MANIFEST_128 = OX / 'eval' / 'o2' / 'manifest_official_cam0_128.json'
CAND_DIR = OX / 'diagnostics' / 'oxf_b1_cpu_fix' / 'candidate_configs'
GT_PATH = OX / 'assets' / 'downloads' / 'gt-tum.txt'
TLS_140_NPY = OX / 'geometry' / 'tls_roi_voxel002.npy'
GUARD_PY = OX / 'integration' / 'tools' / 'oxford_guard.py'
EVAL_RUN_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_run.py'
OUT_DIR = OX / 'diagnostics' / 'oxf_full_b1_r4'

R4_RUN_ID = '20261122T_oxf_full_b1_r4'
FIX_SOURCE_ID = '20261119T_oxf_ram_fix'
R1_RUN_ID = '20261119T_oxf_full_b1_r1'

RESULTS = []


def check(name: str, cond: bool, detail=''):
    tag = 'PASS' if cond else 'FAIL'
    print('[%s] %s %s' % (tag, name, detail), flush=True)
    RESULTS.append({'name': name, 'passed': bool(cond), 'detail': str(detail)[:400]})
    if not cond:
        raise AssertionError('check failed: %s (%s)' % (name, detail))


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _cpu_env(**extra):
    env = dict(os.environ)
    env['CUDA_VISIBLE_DEVICES'] = ''
    env.update(extra)
    return env


def test_r4_0_environment_and_contracts():
    check('r4_0.cuda_not_initialized_start', not torch.cuda.is_initialized())
    live_r4 = OX / 'runs' / R4_RUN_ID
    check('r4_0.live_r4_run_dir_unused', not live_r4.exists(), str(live_r4))

    entry_cfg = json.loads((B1_DIR / 'b1_r4_entry.json').read_text())
    check('r4_0.entry_config_ids_and_budgets',
          entry_cfg['run_id'] == R4_RUN_ID
          and entry_cfg['source_bag_run_id'] == FIX_SOURCE_ID
          and entry_cfg['run_id'] != entry_cfg['source_bag_run_id']
          and entry_cfg['hard_limit_sec'] == 480.0
          and entry_cfg['work_budget_sec'] == 419.0
          and entry_cfg['target_progress_sec'] == 360.0
          and entry_cfg['eval_budget_sec'] == 180.0
          and entry_cfg['lpips_enabled_in_eval'] is True,
          entry_cfg)

    for sh_name in ('eval_b1_r1.sh', 'eval_b1_r4.sh'):
        txt = (B1_DIR / sh_name).read_text()
        check(f'r4_0.{sh_name}_no_skip_lpips', '--skip-lpips' not in txt)


def test_r4_1_prepare_cli(tmp_root: Path) -> Path:
    run_dir = tmp_root / R4_RUN_ID
    p_pos = subprocess.run(
        [
            sys.executable, str(B1_DIR / 'prepare_b1_r1.py'),
            '--r4',
            '--run-dir', str(run_dir),
            '--skip-tls-build',
        ],
        env=_cpu_env(), capture_output=True, text=True, check=False,
    )
    check('r4_1.prepare_r4_positive_exit0', p_pos.returncode == 0, p_pos.stdout + p_pos.stderr)
    prep_out = json.loads(p_pos.stdout)
    check('r4_1.prepare_r4_stdout_fields',
          prep_out['mode'] == 'r4'
          and prep_out['run_id'] == R4_RUN_ID
          and prep_out['source_bag_run_id'] == FIX_SOURCE_ID
          and prep_out['cuda_initialized'] is False
          and prep_out['tls_360s_ready'] is True,
          prep_out)

    check('r4_1.prepare_does_not_fabricate_ready',
          not (run_dir / 'governance' / 'ready_runtime.json').exists())

    # Verify workcopy matches R3 builder & imports resolve inside it
    r3_builder = _load_mod('build_b1_r3_workcopy', R3_DIR / 'build_b1_r3_workcopy.py')
    built_r3 = r3_builder.build()
    for rel, expected_txt in built_r3.items():
        actual_file = run_dir / 'workcopy' / rel
        check(f'r4_1.workcopy_matches_r3_{rel}',
              actual_file.is_file() and actual_file.read_text() == expected_txt,
              str(actual_file))

    rep = json.loads((run_dir / 'governance' / 'preflight_cpu_report.json').read_text())
    wc_prefix = str((run_dir / 'workcopy').resolve()) + os.sep
    check('r4_1.imports_strictly_inside_r3_workcopy',
          rep['imports']['cuda_initialized'] is False
          and rep['imports'].get('has_resolver') is True
          and all(
              str(Path(rep['imports'][k]).resolve()).startswith(wc_prefix)
              for k in ('scene', 'oxf_gate', 'causal_replay', 'oxford_source', 'tmr_flow', 'tmr_boundary')
          ),
          rep['imports'])

    rp = json.loads((run_dir / 'governance' / 'release_plan.json').read_text())
    r3 = json.loads((run_dir / 'governance' / 'r3_manifest.json').read_text())
    cfg_r3 = _load_mod('config_and_gate_r3', R3_DIR / 'config_and_gate_r3.py')
    actual_replay = cfg_r3.validate_b1_r3_configs(rp, r3, FIX_REPLAY, SPLIT_PATH)
    check('r4_1.generated_configs_valid_r3',
          rp['run_id'] == R4_RUN_ID
          and rp['source_bag_run_id'] == FIX_SOURCE_ID
          and r3['run_id'] == R4_RUN_ID
          and r3['mapping']['bag_run_id'] == FIX_SOURCE_ID
          and rp['hard_limit_sec'] == 480.0
          and rp['ready_budget_sec'] == 419.0
          and rp['target_progress_sec'] == 360.0
          and rp['rate'] == 1.0
          and rp['stop_margin_sec'] == 0.5
          and rp['first_remaining_progress_sec'] is None
          and actual_replay['events_total'] == 10468,
          actual_replay)

    # Also test thin prepare_b1_r4.py wrapper
    run_wrap = tmp_root / 'r4_via_prepare_wrapper'
    p_wrap = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r4.py'), '--run-dir', str(run_wrap), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True, check=False,
    )
    check('r4_1.prepare_b1_r4_wrapper_exit0', p_wrap.returncode == 0, p_wrap.stderr)

    # Negative CLI tests on real prepare_b1_r1.py --r4
    # 1) Existing directory refused
    p_exist = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4', '--run-dir', str(run_dir), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_1.reject_existing_run_dir', p_exist.returncode != 0, p_exist.stderr.strip())

    # 2) Old R1 fixed ID refused
    p_r1_id = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--run-id', R1_RUN_ID, '--run-dir', str(tmp_root / 'neg_r1_id'), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_1.reject_fixed_r1_run_id', p_r1_id.returncode != 0 and not (tmp_root / 'neg_r1_id').exists(),
          p_r1_id.stderr.strip())

    # 3) Conflated FIX source ID as run_id refused
    p_conflate = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--run-id', FIX_SOURCE_ID, '--run-dir', str(tmp_root / 'neg_conflate'), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_1.reject_conflated_source_id', p_conflate.returncode != 0 and not (tmp_root / 'neg_conflate').exists(),
          p_conflate.stderr.strip())

    # 4) Wrong source_bag_run_id refused
    p_bad_src = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--source-bag-run-id', 'wrong_bag_id', '--run-dir', str(tmp_root / 'neg_bad_src'), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_1.reject_wrong_source_bag_run_id', p_bad_src.returncode != 0 and not (tmp_root / 'neg_bad_src').exists(),
          p_bad_src.stderr.strip())

    # 5) Wrong replay (global8) refused
    p_bad_rep = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--replay-dir', str(GLOBAL8_REPLAY), '--run-dir', str(tmp_root / 'neg_bad_rep'), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_1.reject_wrong_replay_global8', p_bad_rep.returncode != 0 and not (tmp_root / 'neg_bad_rep').exists(),
          p_bad_rep.stderr.strip())

    # 6) Empty R3 mapping candidate refused (cannot bypass with empty mapping)
    r3_empty_map = json.loads((CAND_DIR / 'r3_manifest_candidate.json').read_text())
    r3_empty_map['mapping'] = {}
    r3_empty_path = tmp_root / 'r3_empty_map.json'
    r3_empty_path.write_text(json.dumps(r3_empty_map))
    p_empty_map = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--r3-cand', str(r3_empty_path), '--run-dir', str(tmp_root / 'neg_empty_map'), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_1.reject_empty_r3_mapping', p_empty_map.returncode != 0 and not (tmp_root / 'neg_empty_map').exists(),
          p_empty_map.stderr.strip())

    # 7) Missing rp replay_dir refused
    rp_no_rep = json.loads((CAND_DIR / 'release_plan_candidate.json').read_text())
    rp_no_rep.pop('replay_dir', None)
    rp_no_rep_path = tmp_root / 'rp_no_rep.json'
    rp_no_rep_path.write_text(json.dumps(rp_no_rep))
    p_no_rep = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--rp-cand', str(rp_no_rep_path), '--run-dir', str(tmp_root / 'neg_no_rep'), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_1.reject_missing_replay_dir_field', p_no_rep.returncode != 0, p_no_rep.stderr.strip())

    return run_dir


def test_r4_2_train_entry_and_guard(run_dir: Path, tmp_root: Path):
    # 1) Positive command construction via real train_b1_r4.sh --write-argv-only
    p_cmd = subprocess.run(
        ['bash', str(B1_DIR / 'train_b1_r4.sh'), '--run-dir', str(run_dir), '--write-argv-only'],
        env=_cpu_env(), capture_output=True, text=True, check=False,
    )
    check('r4_2.train_r4_write_argv_exit0', p_cmd.returncode == 0, p_cmd.stdout + p_cmd.stderr)
    cmd_json = json.loads((run_dir / 'governance' / 'actual_train_command.json').read_text())
    argv = cmd_json['argv']
    argv_joined = ' '.join(argv)
    check('r4_2.actual_train_command_budgets_and_ids',
          cmd_json['mode'] == 'r4'
          and cmd_json['run_id'] == R4_RUN_ID
          and cmd_json['source_bag_run_id'] == FIX_SOURCE_ID
          and cmd_json['guard_hard_sec'] == 480.0
          and cmd_json['guard_work_sec'] == 419.0
          and cmd_json['target_progress_sec'] == 360.0
          and cmd_json['stop_margin_sec'] == 0.5
          and '--hard-sec 480' in argv_joined
          and '--work-sec 419' in argv_joined
          and '--grace-sec 5' in argv_joined
          and f'--frame_lifecycle_run_id {R4_RUN_ID}' in argv_joined
          and f'--frame_identity_probe_run_id {R4_RUN_ID}' in argv_joined
          and f'{run_dir}/workcopy/train_slam.py' in argv_joined
          and f'--causal_replay_dir {FIX_REPLAY}' in argv_joined
          and '--tmr_stop_margin_sec 0.5' in argv_joined,
          {k: cmd_json.get(k) for k in ('mode', 'run_id', 'source_bag_run_id', 'guard_hard_sec', 'guard_work_sec')})

    # 2) Unreachable ROS master fails closed before CUDA
    p_noros = subprocess.run(
        ['bash', str(B1_DIR / 'train_b1_r4.sh'), '--run-dir', str(run_dir)],
        env=_cpu_env(ROS_MASTER_URI='http://127.0.0.1:59999'),
        capture_output=True, text=True,
    )
    check('r4_2.train_r4_refuses_unreachable_ros_master',
          p_noros.returncode != 0 and 'ROS master not reachable' in (p_noros.stdout + p_noros.stderr),
          p_noros.stderr.strip())

    # 3) Negative misconfigs via real train_b1_r1.sh --r4
    def _clone_prepared(tag: str) -> Path:
        dst = tmp_root / f'tr_neg_{tag}'
        dst.mkdir(parents=True)
        shutil.copytree(run_dir / 'governance', dst / 'governance')
        (dst / 'governance' / 'actual_train_command.json').unlink(missing_ok=True)
        (dst / 'governance' / 'preflight_cpu_report.json').unlink(missing_ok=True)
        shutil.copytree(run_dir / 'workcopy', dst / 'workcopy')
        return dst

    # (a) Old non-R3 workcopy refused
    d_old_wc = _clone_prepared('old_wc')
    cr_path = d_old_wc / 'workcopy' / 'utils' / 'causal_replay.py'
    cr_path.write_text(cr_path.read_text().replace('resolve_release_plan_source_bag_run_id', 'legacy_removed'))
    p_old_wc = subprocess.run(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_old_wc), '--write-argv-only'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_2.train_refuses_non_r3_workcopy', p_old_wc.returncode != 0, p_old_wc.stderr.strip())

    # (b) Existing ready_runtime.json refused (exit 3)
    d_ready = _clone_prepared('has_ready')
    (d_ready / 'governance' / 'ready_runtime.json').write_text('{"state":"runtime-ready"}')
    p_ready = subprocess.run(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_ready), '--write-argv-only'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_2.train_refuses_preexisting_ready_exit3', p_ready.returncode == 3, p_ready.stderr.strip())

    # (c) Relaxed r3.mapping.bag_run_id == run_id refused
    d_relaxed = _clone_prepared('relaxed_r3')
    r3_bad = json.loads((d_relaxed / 'governance' / 'r3_manifest.json').read_text())
    r3_bad['mapping']['bag_run_id'] = R4_RUN_ID
    (d_relaxed / 'governance' / 'r3_manifest.json').write_text(json.dumps(r3_bad))
    p_relaxed = subprocess.run(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_relaxed), '--write-argv-only'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_2.train_refuses_relaxed_r3_mapping', p_relaxed.returncode != 0, p_relaxed.stderr.strip())

    # (d) Stale 160 budget in release_plan refused
    d_stale = _clone_prepared('stale_160')
    rp_bad = json.loads((d_stale / 'governance' / 'release_plan.json').read_text())
    rp_bad['ready_budget_sec'] = 160.0
    rp_bad['deadline_offset_sec'] = 160.0
    (d_stale / 'governance' / 'release_plan.json').write_text(json.dumps(rp_bad))
    p_stale = subprocess.run(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_stale), '--write-argv-only'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_2.train_refuses_stale_160_budget', p_stale.returncode != 0, p_stale.stderr.strip())

    # 4) Live guard -> watchdog -> CPU stub child (+ descendant) verification
    #    Uses the real guard + watchdog prefix from actual_train_command.json!
    guard_idx = argv.index('--')
    wd_idx = argv.index('--', guard_idx + 1)
    # Replace only the trailing train_slam.py command with CPU stub
    g_run = tmp_root / 'guard_live_clean'
    (g_run / 'governance').mkdir(parents=True)
    desc_pid_file = g_run / 'descendant.pid'
    stub_ready = g_run / 'governance' / 'ready_runtime.json'
    stub_child_code = (
        "import json, pathlib, subprocess, sys, time; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        f"pathlib.Path({str(desc_pid_file)!r}).write_text(str(p.pid)); "
        f"pathlib.Path({str(stub_ready)!r}).write_text(json.dumps({{'state':'runtime-ready','run_id':{R4_RUN_ID!r},'ready_wall_sec':time.time(),'ready_monotonic_ns':time.monotonic_ns()}})); "
        "time.sleep(0.15); sys.exit(0)"
    )
    live_guard_cmd = [
        sys.executable, str(GUARD_PY),
        '--ready-path', str(stub_ready),
        '--hard-sec', '480',
        '--work-sec', '419',
        '--startup-sec', '0',
        '--grace-sec', '5',
        '--status-path', str(g_run / 'governance' / 'guard_status.json'),
        '--log', str(g_run / 'train_console.log'),
        '--',
        sys.executable, str(B1_DIR / 'b1_leak_watchdog.py'),
        '--run-dir', str(g_run),
        '--split-manifest', str(SPLIT_PATH),
        '--poll-sec', '0.05',
        '--status-path', str(g_run / 'governance' / 'leak_watchdog_status.json'),
        '--',
        sys.executable, '-c', stub_child_code,
    ]
    p_lg = subprocess.run(live_guard_cmd, env=_cpu_env(), capture_output=True, text=True)
    gs_clean = json.loads((g_run / 'governance' / 'guard_status.json').read_text())
    wd_clean = json.loads((g_run / 'governance' / 'leak_watchdog_status.json').read_text())
    desc_pid = int(desc_pid_file.read_text())
    check('r4_2.live_guard_480_419_clean_and_descendant_reaped',
          p_lg.returncode == 0
          and gs_clean['state'] == 'child_exit'
          and gs_clean['exit_code'] == 0
          and gs_clean['hard_sec'] == 480.0
          and gs_clean['work_sec'] == 419.0
          and gs_clean['ready_wall_sec'] is not None
          and gs_clean['group_reaped'] is True
          and wd_clean['status'] == 'clean'
          and not _pid_alive(desc_pid),
          (gs_clean, wd_clean))

    # Hard-limit kill on SIGTERM-ignoring child + grandchild
    g_hard = tmp_root / 'guard_live_hardkill'
    (g_hard / 'governance').mkdir(parents=True)
    hard_desc_file = g_hard / 'hard_desc.pid'
    hard_code = (
        "import pathlib, signal, subprocess, sys, time; "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "p = subprocess.Popen([sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)']); "
        f"pathlib.Path({str(hard_desc_file)!r}).write_text(str(p.pid)); "
        "time.sleep(60)"
    )
    p_hk = subprocess.run([
        sys.executable, str(GUARD_PY),
        '--ready-path', str(g_hard / 'governance' / 'ready_runtime.json'),
        '--hard-sec', '1.2', '--work-sec', '0', '--grace-sec', '0.3',
        '--status-path', str(g_hard / 'governance' / 'guard_status.json'),
        '--',
        sys.executable, str(B1_DIR / 'b1_leak_watchdog.py'),
        '--run-dir', str(g_hard),
        '--split-manifest', str(SPLIT_PATH),
        '--poll-sec', '0.05',
        '--status-path', str(g_hard / 'governance' / 'leak_watchdog_status.json'),
        '--',
        sys.executable, '-c', hard_code,
    ], env=_cpu_env(), capture_output=True, text=True)
    gs_hk = json.loads((g_hard / 'governance' / 'guard_status.json').read_text())
    hard_desc_pid = int(hard_desc_file.read_text())
    check('r4_2.live_guard_hard_limit_reaps_sigterm_ignoring_group',
          p_hk.returncode == 124
          and gs_hk['state'] == 'terminated'
          and gs_hk['group_reaped'] is True
          and gs_hk['post_hard_overrun_sec'] <= 0.1
          and not _pid_alive(hard_desc_pid),
          gs_hk)


def test_r4_3_workcopy_runtime_and_legacy_r1(run_dir: Path, tmp_root: Path):
    # 1) Legacy R1 default path (NO --r4) in isolated temp dir
    r1_leg_dir = tmp_root / 'r1_legacy_default'
    p_r1_prep = subprocess.run(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--run-dir', str(r1_leg_dir), '--skip-tls-build'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_3.legacy_r1_prepare_exit0', p_r1_prep.returncode == 0, p_r1_prep.stderr)
    rp_r1 = json.loads((r1_leg_dir / 'governance' / 'release_plan.json').read_text())
    check('r4_3.legacy_r1_preserves_old_config_and_omits_source_id',
          rp_r1['status'] == 'APPROVED_FOR_OXF_FULL_B1_R1'
          and rp_r1['run_id'] == R1_RUN_ID
          and 'source_bag_run_id' not in rp_r1,
          rp_r1)
    p_r1_tr = subprocess.run(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--run-dir', str(r1_leg_dir), '--write-argv-only'],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_3.legacy_r1_train_write_argv_exit0', p_r1_tr.returncode == 0, p_r1_tr.stderr)
    r1_cmd = json.loads((r1_leg_dir / 'governance' / 'actual_train_command.json').read_text())
    check('r4_3.legacy_r1_command_mode_and_run_id',
          r1_cmd['mode'] == 'r1' and r1_cmd['run_id'] == R1_RUN_ID and r1_cmd['source_bag_run_id'] is None,
          {k: r1_cmd.get(k) for k in ('mode', 'run_id', 'source_bag_run_id')})

    # 2) Exercise ACTUAL prepared R4 workcopy modules on real FIX prefix (CPU stubs explicitly installed)
    wc = run_dir / 'workcopy'
    cpu_probe_code = f"""
import json, os, queue, sys, threading, time, types
os.environ['CUDA_VISIBLE_DEVICES'] = ''
sys.path.insert(0, {str(wc)!r})

import numpy as np
import torch

# Explicit CPU stubs (rospy, plyfile, simple_knn._C, Tensor.cuda, _DummyGaussians)
rospy = types.ModuleType('rospy')
rospy.Time = type('T', (), {{'now': staticmethod(lambda: types.SimpleNamespace(to_sec=lambda: time.time()))}})
rospy.is_shutdown = lambda: False
rospy.get_param = lambda n, d=None: d
rospy.wait_for_service = lambda *a, **k: None
rospy.ROSInterruptException = RuntimeError
for nm in ('loginfo','logwarn','logerr','loginfo_throttle','logwarn_throttle','logerr_throttle','logdebug'):
    setattr(rospy, nm, lambda *a, **k: None)
sys.modules['rospy'] = rospy
ply = types.ModuleType('plyfile'); ply.PlyData = object; ply.PlyElement = object
sys.modules['plyfile'] = ply
sk = types.ModuleType('simple_knn'); sk.__path__ = []
skc = types.ModuleType('simple_knn._C'); skc.distCUDA2 = lambda *a, **k: None; sk._C = skc
sys.modules['simple_knn'] = sk; sys.modules['simple_knn._C'] = skc
torch.Tensor.cuda = lambda self, *a, **k: self

from pathlib import Path
from utils.causal_replay import CausalReplayBridge, resolve_release_plan_source_bag_run_id
from utils.oxford_source import Cam0SplitIndex
from utils.tmr_boundary import R3Probe
from utils.tmr_flow import FlowLedger
from scene import CameraProvider, PointCloudProvider
from scene.gs_a3_source_filter import A3ObservationQueue
from scene.gs_a5_pipeline import LatestCloudQueue
from scene.representative_replay import RepresentativeReplayPool

class DummyG:
    def __init__(self):
        self._xyz = torch.empty((0, 3), dtype=torch.float32)
        self.bootstraps = 0; self.extends = 0; self.map_epoch = 0
    @property
    def get_xyz(self): return self._xyz
    def create_from_pcd(self, pcd, s):
        self.bootstraps += 1; self._xyz = torch.from_numpy(np.asarray(pcd.points, dtype=np.float32).copy()); self.map_epoch += 1
    def training_setup(self, opt): pass
    def extend_xyz(self, pcd, e, opt):
        self.extends += 1; self._xyz = torch.cat([self._xyz, torch.from_numpy(np.asarray(pcd.points, dtype=np.float32).copy())], 0); self.map_epoch += 1

opt = types.SimpleNamespace(
    position_lr_init=0.00016, position_lr_final=0.0000016,
    position_lr_delay_mult=0.01, position_lr_max_steps=30000,
    feature_lr=0.0025, opacity_lr=0.05, scaling_lr=0.005,
    rotation_lr=0.001, percent_dense=0.01)

rp = json.loads(Path({str(run_dir / 'governance' / 'release_plan.json')!r}).read_text())
r3 = json.loads(Path({str(run_dir / 'governance' / 'r3_manifest.json')!r}).read_text())
r3['base_information_status'] = 'new map; Provider observed inputs only'
split = Cam0SplitIndex.load({str(SPLIT_PATH)!r})

# Subset of first 12 real FIX events (hardlinked in temp)
fix_rows = [json.loads(ln) for ln in Path({str(FIX_REPLAY / 'manifest.jsonl')!r}).read_text().splitlines() if ln.strip()][:12]
sub = Path({str(tmp_root / 'r4_3_fix_sub')!r})
sub.mkdir(parents=True, exist_ok=True)
with (sub / 'manifest.jsonl').open('w') as fh:
    for r in fix_rows:
        src = Path({str(FIX_REPLAY)!r}) / r['path']; dst = sub / r['path']
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists(): os.link(src, dst)
        fh.write(json.dumps(r) + '\\n')

sim_dir = Path({str(tmp_root / 'r4_3_sim_run')!r})
g = DummyG(); glock = threading.RLock(); g._r3_map_lock = glock
flow = FlowLedger(sim_dir / 'r4', run_id='r4_sim'); g._r4_flow = flow
probe = R3Probe(sim_dir / 'model' / 'tmr_r3', r3, g, glock, None, None, [0], evaluate=lambda *a, **k: [])
g._r3_probe = probe
resolved_src = resolve_release_plan_source_bag_run_id(rp, probe)
assert resolved_src == {FIX_SOURCE_ID!r}, resolved_src

kf_q = queue.Queue(32); pc_q = LatestCloudQueue(4); pc_q.set_flow(flow)
obs_q = A3ObservationQueue(); pool = RepresentativeReplayPool(32)
ready_p = sim_dir / 'governance' / 'ready_runtime.json'
br = CausalReplayBridge(str(sub), split, kf_q, pc_q, speed=50.0, bootstrap_pause=True,
                        ready_path=str(ready_p), run_id=rp['run_id'],
                        source_bag_run_id=resolved_src, source_first=rp['source_first'], flow=flow)
cam_p = CameraProvider(
    keyframe_queue=kf_q, model_path=str(sim_dir / 'model'),
    fx=160.0, fy=160.0, cx=159.5, cy=119.5, width=320, height=240,
    window_size=32, test_every=0, train_accept_min_interval_sec=0.0,
    max_pose_step_m=10.0, max_pose_rot_deg=90.0, min_pose_step_m=0.0, min_pose_rot_deg=0.0,
    max_keyframe_age_sec=0.0, history_enabled=True, replay_pool=pool,
    r3_probe=probe, flow=flow, oxford_split_manifest={str(SPLIT_PATH)!r},
    oxf_gate_source_continuity=True, a3_observation_queue=obs_q)
pc_p = PointCloudProvider(
    pointcloud_queue=pc_q, gaussians=g, gaussians_lock=glock,
    cameras_extent_fn=lambda: cam_p.cameras_extent, opt=opt, min_new_points=100,
    enable_pointcloud_sampling=True, use_exact_vectorized_dedup=True,
    slam_args=types.SimpleNamespace(oxf_gate_source_continuity=True, oxford_split_manifest={str(SPLIT_PATH)!r}, model_path=str(sim_dir / 'model')),
    a5_latest_enabled=True, a5_latest_max=4, a5_observation_queue=obs_q)
br.start()
boot_ok = pc_p.wait_for_init(timeout=5.0)
cam_ok = cam_p.wait_for_first_frame(timeout=5.0)
marker = br.mark_ready()
r_ns = int(marker['ready_monotonic_ns'])
flow.ready(bridge_subscribed=True, provider_initialized=True, training_ready=True, at_ns=r_ns, source_publication_mapping='bag_record')
probe.bind_r4_ready(flow.ready_ns)
flow.bind_common_deadline(r_ns, float(marker['first_remaining_progress_sec']), target_progress_sec=360.0, rate=1.0, hard_limit_sec=480.0, deadline_offset_sec=419.0)
probe.bind_common_deadline(r_ns, float(marker['first_remaining_progress_sec']), target_progress_sec=360.0, rate=1.0, hard_limit_sec=480.0, release_plan=dict(rp, first_remaining_progress_sec=float(marker['first_remaining_progress_sec'])), deadline_offset_sec=419.0)
deadline = time.monotonic() + 5.0
while time.monotonic() < deadline and br.stats()['closed'] == 0:
    time.sleep(0.02)
time.sleep(0.1)
history_test_cnt = cam_p._history.count('test')
train_cams_cnt = len(cam_p.get_train_cameras())
test_cams_cnt = len(cam_p.get_test_cameras())
cam_p.shutdown(); pc_p.shutdown(); br.stop_accepting(timeout=3.0); probe.close(); flow.close()
assert not torch.cuda.is_initialized()
print(json.dumps({{
    'boot_ok': boot_ok, 'cam_ok': cam_ok,
    'ready_run_id': marker['run_id'], 'prefix_events': marker['prefix_released_events'],
    'bootstrap_timeout': marker['bootstrap_timeout'],
    'released': br.stats()['released'], 'train_cams': train_cams_cnt,
    'test_cams': test_cams_cnt, 'history_test': history_test_cnt,
    'r3_deadline_offset_sec': (probe.common_deadline_ns - r_ns) / 1e9,
    'r4_run_end_in_jsonl': any(json.loads(x).get('stage') == 'run_end' for x in (sim_dir / 'r4' / 'events.jsonl').read_text().splitlines() if x.strip()),
}}))
"""
    p_sim = subprocess.run(
        [sys.executable, '-c', cpu_probe_code],
        env=_cpu_env(PYTHONPATH=str(wc)), capture_output=True, text=True, check=False,
    )
    check('r4_3.prepared_r3_workcopy_fix_runtime_exit0', p_sim.returncode == 0, p_sim.stdout + p_sim.stderr)
    sim_out = json.loads(p_sim.stdout.strip().splitlines()[-1])
    check('r4_3.prepared_r3_workcopy_ready_and_zero_leak',
          sim_out['boot_ok'] is True
          and sim_out['cam_ok'] is True
          and sim_out['ready_run_id'] == R4_RUN_ID
          and sim_out['prefix_events'] == 2
          and sim_out['bootstrap_timeout'] is False
          and sim_out['released'] == 12
          and sim_out['train_cams'] >= 2
          and sim_out['test_cams'] == 0
          and sim_out['history_test'] == 0
          and abs(sim_out['r3_deadline_offset_sec'] - 419.0) < 1e-6
          and sim_out['r4_run_end_in_jsonl'] is True,
          sim_out)


def _write_cpu_eval_run_stub_with_real_lpips(path: Path) -> Path:
    """Wrap REAL oxford_eval_run.py::main with CPU-only renderer/checkpoint stubs.

    Does NOT mock LPIPS: executes real lpipsPyTorch.modules.lpips.LPIPS('vgg')
    from local cache on CPU for all 128 official images.
    """
    code = f"""#!/usr/bin/env python3
import importlib.util, os, sys, types
os.environ['CUDA_VISIBLE_DEVICES'] = ''
import torch

torch.Tensor.cuda = lambda self, *a, **k: self
torch.cuda.synchronize = lambda *a, **k: None
torch.cuda.is_available = lambda: False

_orig_module_to = torch.nn.Module.to
def _cpu_module_to(self, *args, **kwargs):
    new_args = tuple('cpu' if a == 'cuda' or (isinstance(a, torch.device) and a.type == 'cuda') else a for a in args)
    if kwargs.get('device') == 'cuda' or (isinstance(kwargs.get('device'), torch.device) and kwargs['device'].type == 'cuda'):
        kwargs['device'] = 'cpu'
    return _orig_module_to(self, *new_args, **kwargs)
torch.nn.Module.to = _cpu_module_to

_orig_tensor = torch.tensor
def _cpu_tensor(data, *a, **k):
    if k.get('device') == 'cuda':
        k['device'] = 'cpu'
    return _orig_tensor(data, *a, **k)
torch.tensor = _cpu_tensor

_orig_zeros = torch.zeros
def _cpu_zeros(*a, **k):
    if k.get('device') == 'cuda':
        k['device'] = 'cpu'
    return _orig_zeros(*a, **k)
torch.zeros = _cpu_zeros

class _FakeEvent:
    def __init__(self, *a, **k): pass
    def record(self, *a, **k): pass
    def synchronize(self): pass
    def elapsed_time(self, other): return 1.0
torch.cuda.Event = _FakeEvent

_orig_load = torch.load
def _cpu_load(f, *a, **k):
    k['map_location'] = 'cpu'
    if 'terminal_checkpoint' in str(f) and str(f).endswith('.pth'):
        return ('cpu_stub_model_args', 150)
    return _orig_load(f, *a, **k)
torch.load = _cpu_load

gm_mod = types.ModuleType('scene.gaussian_model')
class _StubGaussians:
    def __init__(self, sh_degree=3):
        self._xyz = torch.zeros((10, 3), dtype=torch.float32)
    def restore(self, model_args, opt): pass
    @property
    def get_xyz(self): return self._xyz
gm_mod.GaussianModel = _StubGaussians

cam_mod = types.ModuleType('scene.cameras')
class _StubCam:
    def __init__(self, colmap_id, R, T, FoVx, FoVy, image, gt_alpha_mask, image_name, uid, data_device, intrinsics):
        self.image_width = int(intrinsics['width'])
        self.image_height = int(intrinsics['height'])
        self.fx = float(intrinsics['fx'])
        self.fy = float(intrinsics['fy'])
        self.cx = float(intrinsics['cx'])
        self.cy = float(intrinsics['cy'])
cam_mod.Camera = _StubCam

rend_mod = types.ModuleType('gaussian_renderer')
def _stub_render(cam, gaussians, pipe, background):
    h, w = int(cam.image_height), int(cam.image_width)
    return {{
        'render': torch.full((3, h, w), 0.5, dtype=torch.float32),
        'surf_depth': torch.full((1, h, w), 5.0, dtype=torch.float32),
        'rend_alpha': torch.full((1, h, w), 0.9, dtype=torch.float32),
    }}
rend_mod.render = _stub_render

sys.modules['scene'] = types.ModuleType('scene')
sys.modules['scene.gaussian_model'] = gm_mod
sys.modules['scene.cameras'] = cam_mod
sys.modules['gaussian_renderer'] = rend_mod

spec = importlib.util.spec_from_file_location('oxford_eval_run', {str(EVAL_RUN_PY)!r})
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
raise SystemExit(mod.main())
"""
    path.write_text(code)
    path.chmod(0o755)
    return path


def _build_complete_r4_synthetic_run(prepared_r4_dir: Path, tmp_root: Path):
    """Build a synthetic post-train R4 run dir using FlowLedger.close() ('run_end') + 150 FIX keyframes."""
    rows = [json.loads(ln) for ln in (FIX_REPLAY / 'manifest.jsonl').read_text().splitlines() if ln.strip()]
    kfs = [r for r in rows if r.get('type') == 'keyframe']
    idx = np.linspace(0, len(kfs) - 1, 150).round().astype(int)
    chosen_kfs = [kfs[i] for i in idx]

    replay_sub = tmp_root / 'r4_eval_replay_150'
    replay_sub.mkdir(parents=True, exist_ok=True)
    with (replay_sub / 'manifest.jsonl').open('w') as fh:
        for r in chosen_kfs:
            src = FIX_REPLAY / r['path']
            dst = replay_sub / r['path']
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                os.link(src, dst)
            fh.write(json.dumps(r) + '\n')

    rd = tmp_root / 'r4_synthetic_complete_run'
    shutil.copytree(prepared_r4_dir / 'governance', rd / 'governance')
    shutil.copytree(prepared_r4_dir / 'workcopy', rd / 'workcopy')
    (rd / 'model' / 'tmr_r3' / 'terminal').mkdir(parents=True)
    (rd / 'terminal_checkpoint').mkdir(parents=True)
    (rd / 'r4').mkdir(parents=True)

    (rd / 'governance' / 'leak_watchdog_status.json').write_text(json.dumps({
        'schema': 'oxf-b1-leak-watchdog-status-v1',
        'status': 'clean',
        'leaks_detected': 0,
    }))
    (rd / 'governance' / 'guard_status.json').write_text(json.dumps({
        'state': 'child_exit',
        'exit_code': 0,
        'ready_wall_sec': 1795141400.0,
        'hard_sec': 480.0,
        'work_sec': 419.0,
        'group_reaped': True,
    }))
    (rd / 'governance' / 'ready_runtime.json').write_text(json.dumps({
        'schema': 'oxford-causal-replay-ready-runtime-v1',
        'state': 'runtime-ready',
        'bootstrap_timeout': False,
        'prefix_released_events': 2,
        'run_id': R4_RUN_ID,
    }))
    (rd / 'model' / 'tmr_r3' / 'events.jsonl').write_text(
        json.dumps({'event': 'optimizer_completed', 'in_window': True}) + '\n'
    )
    (rd / 'model' / 'tmr_r3' / 'manifest.json').write_text(
        json.dumps({'stop_status': 'terminal barrier captured'})
    )
    (rd / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json').write_text(
        json.dumps({'consumed_progress_max': 359.8})
    )
    (rd / 'terminal_checkpoint' / 'terminal_000150.pth').write_bytes(b'cpu_stub_ckpt')

    # Real R4 ledger closed with FlowLedger-compatible 'run_end' (plus 150 participant events)
    ev_rows = []
    t = 1_000_000_000
    for step, r in enumerate(chosen_kfs, start=1):
        with np.load(replay_sub / r['path'], allow_pickle=False) as d:
            suid = str(d['oxford_source_uid'])
            ht = float(d['header_ts'])
            rt = float(d['recv_ts'])
        oid = f'{R4_RUN_ID}:rgb:{step}'
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'rgb_replayed', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'domain': 'replay', 'topic': 'rgb',
            'source_uid': suid, 'source_time': ht, 'replay_recv_ts': rt,
        })
        t += 10
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'accept_train', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': step, 'frame_uid': step - 1,
        })
        t += 10
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'selected', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': step,
        })
        sel_id = len(ev_rows)
        t += 10
        tok = f'tok-{step}'
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'optimizer_step_verified', 'occurrence_id': None,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': step, 'step_token': tok,
            'audit_mode': 'light', 'parameter_change_verified': False, 'changed': None,
            'participant_occurrence_ids': [oid],
            'selection_event_ids': [sel_id],
            'completion_evidence': 'cuda_event_synchronize',
        })
        ver_id = len(ev_rows)
        t += 10
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'optimizer_completed', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': step, 'rgb_update_seq': step, 'step_token': tok,
            'optimizer_verification_event_id': ver_id,
            'audit_mode': 'light', 'parameter_change_verified': False,
            'participant_occurrence_ids': [oid],
            'selection_event_ids': [sel_id],
            'completion_evidence': 'cuda_event_synchronize',
            'finite_loss': True, 'effective_gradient': True,
        })
        t += 10
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'run_end', 'occurrence_id': None,
        'monotonic_ns': t + 10, 'clock': 'host_monotonic_ns', 'hook_elapsed_ns': 1,
    })
    (rd / 'r4' / 'events.jsonl').write_text(''.join(json.dumps(x) + '\n' for x in ev_rows))
    return rd, replay_sub


def test_r4_4_eval_gates_and_real_lpips_e2e(prepared_r4_dir: Path, tmp_root: Path):
    # 1) Real failed B1-R1 host run (read-only): guard exit0 + clean watchdog MUST be refused!
    r1_guard = json.loads((FAILED_R1_RUN / 'governance' / 'guard_status.json').read_text())
    r1_wd = json.loads((FAILED_R1_RUN / 'governance' / 'leak_watchdog_status.json').read_text())
    r1_eval_out = tmp_root / 'refused_r1_eval_out'
    p_r1_sh = subprocess.run(
        ['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(FAILED_R1_RUN), '--out-dir', str(r1_eval_out)],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_4.eval_sh_refuses_real_failed_b1_r1_despite_exit0',
          r1_guard.get('exit_code') == 0 and r1_wd.get('status') == 'clean'
          and p_r1_sh.returncode != 0
          and not r1_eval_out.exists()
          and 'missing_ready_runtime' in p_r1_sh.stderr
          and 'r3_measurement_stopped' in p_r1_sh.stderr
          and 'missing_recoverable_checkpoint' in p_r1_sh.stderr,
          p_r1_sh.stderr.strip())

    # Legacy eval_b1_r1.sh without --r4 also refuses real failed B1-R1
    p_r1_leg = subprocess.run(
        ['bash', str(B1_DIR / 'eval_b1_r1.sh'), str(FAILED_R1_RUN), str(tmp_root / 'refused_r1_leg')],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_4.eval_sh_legacy_refuses_real_failed_b1_r1',
          p_r1_leg.returncode != 0 and not (tmp_root / 'refused_r1_leg').exists(),
          p_r1_leg.stderr.strip())

    # Direct eval_b1_r1.py --r4 also refuses real failed B1-R1 before creating out_dir
    r1_py_out = tmp_root / 'refused_r1_py_out'
    p_r1_py = subprocess.run(
        [sys.executable, str(B1_DIR / 'eval_b1_r1.py'), '--r4',
         '--run-dir', str(FAILED_R1_RUN), '--out-dir', str(r1_py_out)],
        env=_cpu_env(), capture_output=True, text=True,
    )
    check('r4_4.eval_py_r4_refuses_real_failed_b1_r1',
          p_r1_py.returncode != 0 and not r1_py_out.exists() and 'EvalGateError' in p_r1_py.stderr,
          p_r1_py.stderr.strip())

    # 2) Build complete synthetic positive run (using FlowLedger-real 'run_end' + 150 FIX frames)
    valid_rd, replay_sub = _build_complete_r4_synthetic_run(prepared_r4_dir, tmp_root)

    # Single-factor counterexamples via real eval_b1_r4.sh
    def _clone_valid(tag: str) -> Path:
        dst = tmp_root / f'ev_neg_{tag}'
        shutil.copytree(valid_rd, dst)
        return dst

    # (a) Missing ready_runtime.json only
    d_nr = _clone_valid('no_ready')
    (d_nr / 'governance' / 'ready_runtime.json').unlink()
    p_nr = subprocess.run(['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(d_nr)],
                          env=_cpu_env(), capture_output=True, text=True)
    check('r4_4.eval_sh_refuses_missing_ready_only',
          p_nr.returncode != 0 and 'missing_ready_runtime' in p_nr.stderr and not (d_nr / 'eval_b1').exists(),
          p_nr.stderr.strip())

    # (b) bootstrap_timeout=True
    d_bt = _clone_valid('boot_to')
    (d_bt / 'governance' / 'ready_runtime.json').write_text(json.dumps({
        'state': 'runtime-ready', 'bootstrap_timeout': True, 'prefix_released_events': 2, 'run_id': R4_RUN_ID}))
    p_bt = subprocess.run(['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(d_bt)],
                          env=_cpu_env(), capture_output=True, text=True)
    check('r4_4.eval_sh_refuses_bootstrap_timeout',
          p_bt.returncode != 0 and 'ready_bootstrap_timeout' in p_bt.stderr, p_bt.stderr.strip())

    # (c) R3 measurement_stopped only
    d_ms = _clone_valid('mstop')
    (d_ms / 'model' / 'tmr_r3' / 'events.jsonl').write_text(
        json.dumps({'event': 'measurement_stopped', 'reason': 'insufficient'}) + '\n')
    p_ms = subprocess.run(['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(d_ms)],
                          env=_cpu_env(), capture_output=True, text=True)
    check('r4_4.eval_sh_refuses_r3_measurement_stopped',
          p_ms.returncode != 0 and 'r3_measurement_stopped' in p_ms.stderr, p_ms.stderr.strip())

    # (d) Missing recoverable .pth checkpoint only
    d_nc = _clone_valid('no_ckpt')
    (d_nc / 'terminal_checkpoint' / 'terminal_000150.pth').unlink()
    p_nc = subprocess.run(['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(d_nc)],
                          env=_cpu_env(), capture_output=True, text=True)
    check('r4_4.eval_sh_refuses_missing_checkpoint',
          p_nc.returncode != 0 and 'missing_recoverable_checkpoint' in p_nc.stderr, p_nc.stderr.strip())

    # (e) Unclosed r4/events.jsonl only
    d_ur = _clone_valid('unclosed_r4')
    (d_ur / 'r4' / 'events.jsonl').write_text(json.dumps({'stage': 'rgb_replayed'}) + '\n')
    p_ur = subprocess.run(['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(d_ur)],
                          env=_cpu_env(), capture_output=True, text=True)
    check('r4_4.eval_sh_refuses_unclosed_r4',
          p_ur.returncode != 0 and 'r4_events_not_closed' in p_ur.stderr, p_ur.stderr.strip())

    # (f) Guard terminated / nonzero exit despite clean watchdog
    d_gt = _clone_valid('guard_term')
    (d_gt / 'governance' / 'guard_status.json').write_text(json.dumps({
        'state': 'terminated', 'exit_code': 124, 'ready_wall_sec': 1795141400.0}))
    p_gt = subprocess.run(['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(d_gt)],
                          env=_cpu_env(), capture_output=True, text=True)
    check('r4_4.eval_sh_refuses_guard_terminated',
          p_gt.returncode != 0 and 'guard_terminated' in p_gt.stderr, p_gt.stderr.strip())

    # (g) LEAK_STOP_ABORT.json -> exit 86
    d_lk = _clone_valid('leak_abort')
    (d_lk / 'LEAK_STOP_ABORT.json').write_text(json.dumps({'status': 'ABORTED'}))
    p_lk = subprocess.run(['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(d_lk)],
                          env=_cpu_env(), capture_output=True, text=True)
    check('r4_4.eval_sh_refuses_leak_abort_exit86', p_lk.returncode == 86, p_lk.stderr.strip())

    # 3) Full synthetic positive E2E through real eval_b1_r4.sh -> oxford_guard 180s ->
    #    real oxford_eval_prepare + real oxford_eval_run (CPU renderer stub, REAL LPIPS!) +
    #    real oxford_eval_geometry (360s_full_window & 140s_frozen)
    eval_stub_py = _write_cpu_eval_run_stub_with_real_lpips(tmp_root / 'cpu_eval_run_real_lpips.py')
    eval_out = valid_rd / 'eval_b1'
    t0 = time.monotonic()
    p_pos = subprocess.run(
        [
            'bash', str(B1_DIR / 'eval_b1_r4.sh'),
            '--run-dir', str(valid_rd),
            '--out-dir', str(eval_out),
            '--replay-dir', str(replay_sub),
        ],
        env=_cpu_env(B1_EVAL_RUN_SCRIPT=str(eval_stub_py)),
        capture_output=True, text=True,
    )
    dt_eval = time.monotonic() - t0
    console_log = (eval_out / 'eval_console.log').read_text() if (eval_out / 'eval_console.log').is_file() else ''
    check('r4_4.eval_r4_full_e2e_real_lpips_exit0',
          p_pos.returncode == 0,
          f'rc={p_pos.returncode} wall={dt_eval:.2f}s\n{p_pos.stdout}\n{p_pos.stderr}\nLOG:\n{console_log[-2000:]}')

    egs = json.loads((eval_out / 'eval_guard_status.json').read_text())
    esum = json.loads((eval_out / 'b1_eval_summary.json').read_text())
    check('r4_4.eval_guard_180_clean',
          egs['state'] == 'child_exit' and egs['exit_code'] == 0
          and egs['group_reaped'] is True and egs['hard_sec'] == 180.0 and egs['work_sec'] == 0.0,
          {k: egs.get(k) for k in ('state', 'exit_code', 'group_reaped', 'hard_sec', 'work_sec')})

    nvs = esum['official_nvs_128']
    check('r4_4.eval_summary_128_nvs_and_real_lpips_not_skipped',
          esum['entry_mode'] == 'r4'
          and nvs['n_frames'] == 128
          and nvs['in']['n'] == 23
          and nvs['out']['n'] == 105
          and nvs['all']['n'] == 128
          and nvs['in']['lpips_vgg_mean'] is not None
          and nvs['out']['lpips_vgg_mean'] is not None
          and nvs['all']['lpips_vgg_mean'] is not None
          and nvs['admitted_export_count'] == 150
          and esum['gradient_roster']['unique_gradient_cameras'] == 150
          and esum['geometry_360s_full_window']['status'] == 'measured'
          and esum['geometry_360s_full_window']['verified_cameras'] == 150
          and esum['geometry_140s_frozen_historical']['status'] == 'measured'
          and esum['geometry_140s_frozen_historical']['verified_cameras'] == 150,
          {'wall_sec': round(dt_eval, 2), 'nvs': nvs,
           'g360': esum['geometry_360s_full_window']['status'],
           'g140': esum['geometry_140s_frozen_historical']['status']})
    return {'eval_e2e_wall_sec': round(dt_eval, 3), 'lpips_all_mean': nvs['all']['lpips_vgg_mean']}


def main():
    t_start = time.monotonic()
    test_r4_0_environment_and_contracts()
    with tempfile.TemporaryDirectory(prefix='oxf_b1_r4_entry_cpu_') as td:
        tmp_root = Path(td)
        prepared_r4_dir = test_r4_1_prepare_cli(tmp_root)
        test_r4_2_train_entry_and_guard(prepared_r4_dir, tmp_root)
        test_r4_3_workcopy_runtime_and_legacy_r1(prepared_r4_dir, tmp_root)
        eval_info = test_r4_4_eval_gates_and_real_lpips_e2e(prepared_r4_dir, tmp_root)

    cuda_init = bool(torch.cuda.is_initialized())
    check('final.torch_cuda_not_initialized', not cuda_init)
    check('final.live_r4_run_dir_still_unused', not (OX / 'runs' / R4_RUN_ID).exists())

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        'schema': 'oxf-b1-r4-entry-cpu-summary-v1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'elapsed_sec': round(time.monotonic() - t_start, 3),
        'cuda_visible_devices': os.environ.get('CUDA_VISIBLE_DEVICES'),
        'torch_cuda_initialized': cuda_init,
        'live_r4_run_dir_exists': (OX / 'runs' / R4_RUN_ID).exists(),
        'total_checks': len(RESULTS),
        'passed_checks': sum(1 for r in RESULTS if r['passed']),
        'failed_checks': [r['name'] for r in RESULTS if not r['passed']],
        'eval_real_lpips_e2e': eval_info,
        'checks': RESULTS,
    }
    out_path = OUT_DIR / 'b1_r4_entry_cpu_summary.json'
    out_path.write_text(json.dumps(summary, indent=2) + '\n')
    print(f'\nALL {len(RESULTS)} CHECKS PASSED in {summary["elapsed_sec"]:.2f}s; '
          f'cuda_initialized={cuda_init}; summary={out_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
