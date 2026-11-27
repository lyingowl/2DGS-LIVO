#!/usr/bin/env python3
"""OXF-FULL-B1-R5 lightweight CPU entry-closure verification suite.

Pure CPU (CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS=2, MKL_NUM_THREADS=2).
Reuses the R4 entry fixture design while separating heavy CPU VGG/TLS compute
from entry/gate/guard/schema verification:
  - Keeps host lpipsPyTorch and eval_b1_r1.sh / eval_b1_r4.sh completely intact
    (zero --skip-lpips in launchers).
  - Confines CPU renderer + test-only LPIPS stub strictly to the temporary
    fixture subprocess (B1_EVAL_RUN_SCRIPT), and uses small subsampled TLS
    clouds (B1_TLS_360 / B1_TLS_140) with the real 360s/140s ROI trajectory
    assets.
  - Real CPU LPIPS('vgg') forward evidence is NOT re-run here; only the
    persistent R2 F1 check is cited separately in the R5 report.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ['CUDA_VISIBLE_DEVICES'] = ''
os.environ.setdefault('OMP_NUM_THREADS', '2')
os.environ.setdefault('MKL_NUM_THREADS', '2')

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
TLS_360_NPY = OX / 'geometry_b1_360s' / 'tls_roi_360s_voxel002.npy'
TLS_140_NPY = OX / 'geometry' / 'tls_roi_voxel002.npy'
GUARD_PY = OX / 'integration' / 'tools' / 'oxford_guard.py'
EVAL_RUN_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_run.py'
EVAL_R1_PY = B1_DIR / 'eval_b1_r1.py'
OUT_DIR = OX / 'diagnostics' / 'oxf_full_b1_r5'

R4_RUN_ID = '20261122T_oxf_full_b1_r4'
FIX_SOURCE_ID = '20261119T_oxf_ram_fix'
R1_RUN_ID = '20261119T_oxf_full_b1_r1'

RESULTS = []
COMMANDS = []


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
    env['OMP_NUM_THREADS'] = '2'
    env['MKL_NUM_THREADS'] = '2'
    env.update(extra)
    return env


def _run_cmd(cmd, *, env=None, label=''):
    t0 = time.monotonic()
    p = subprocess.run(cmd, env=env or _cpu_env(), capture_output=True, text=True, check=False)
    dt = round(time.monotonic() - t0, 3)
    if label:
        COMMANDS.append({
            'label': label,
            'cmd': [str(x) for x in cmd],
            'returncode': p.returncode,
            'wall_sec': dt,
        })
    return p, dt


def test_r5_0_environment_and_contracts():
    check('r5_0.cuda_not_initialized_start', not torch.cuda.is_initialized())
    live_r4 = OX / 'runs' / R4_RUN_ID
    check('r5_0.live_r4_run_dir_unused', not live_r4.exists(), str(live_r4))

    r1_guard = json.loads((FAILED_R1_RUN / 'governance' / 'guard_status.json').read_text())
    check('r5_0.failed_r1_preserved',
          r1_guard.get('exit_code') == 0
          and r1_guard.get('ready_wall_sec') is None
          and (r1_guard.get('watermark') or {}).get('status') == 'missing')

    entry_cfg = json.loads((B1_DIR / 'b1_r4_entry.json').read_text())
    check('r5_0.entry_config_ids_and_budgets',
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
        check(f'r5_0.{sh_name}_no_skip_lpips', '--skip-lpips' not in txt)

    host_lpips = ROOT / 'lpipsPyTorch' / 'modules' / 'lpips.py'
    integ_lpips = OX / 'integration' / 'source' / 'repo' / 'lpipsPyTorch' / 'modules' / 'lpips.py'
    check('r5_0.host_lpips_intact', host_lpips.is_file() and integ_lpips.is_file())


def test_r5_1_prepare_cli(tmp_root: Path) -> Path:
    run_dir = tmp_root / R4_RUN_ID
    p_pos, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4', '--run-dir', str(run_dir), '--skip-tls-build'],
        label='prepare_r4_positive',
    )
    check('r5_1.prepare_r4_positive_exit0', p_pos.returncode == 0, p_pos.stdout + p_pos.stderr)
    prep_out = json.loads(p_pos.stdout)
    check('r5_1.prepare_r4_stdout_fields',
          prep_out['mode'] == 'r4'
          and prep_out['run_id'] == R4_RUN_ID
          and prep_out['source_bag_run_id'] == FIX_SOURCE_ID
          and prep_out['cuda_initialized'] is False
          and prep_out['tls_360s_ready'] is True,
          prep_out)
    check('r5_1.prepare_does_not_fabricate_ready',
          not (run_dir / 'governance' / 'ready_runtime.json').exists())

    r3_builder = _load_mod('build_b1_r3_workcopy', R3_DIR / 'build_b1_r3_workcopy.py')
    built_r3 = r3_builder.build()
    for rel, expected_txt in built_r3.items():
        actual_file = run_dir / 'workcopy' / rel
        check(f'r5_1.workcopy_matches_r3_{rel}',
              actual_file.is_file() and actual_file.read_text() == expected_txt,
              str(actual_file))
    check('r5_1.workcopy_has_host_lpips',
          (run_dir / 'workcopy' / 'lpipsPyTorch' / 'modules' / 'lpips.py').is_file())

    rep = json.loads((run_dir / 'governance' / 'preflight_cpu_report.json').read_text())
    wc_prefix = str((run_dir / 'workcopy').resolve()) + os.sep
    check('r5_1.imports_strictly_inside_r3_workcopy',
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
    check('r5_1.generated_configs_valid_r3',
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

    # Wrapper prepare_b1_r4.py
    run_wrap = tmp_root / 'r4_via_prepare_wrapper'
    p_wrap, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r4.py'), '--run-dir', str(run_wrap), '--skip-tls-build'],
        label='prepare_b1_r4_wrapper',
    )
    check('r5_1.prepare_b1_r4_wrapper_exit0', p_wrap.returncode == 0, p_wrap.stderr)

    # Negative CLI tests on real prepare_b1_r1.py --r4
    p_exist, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4', '--run-dir', str(run_dir), '--skip-tls-build'],
    )
    check('r5_1.reject_existing_run_dir', p_exist.returncode != 0, p_exist.stderr.strip())

    p_r1_id, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--run-id', R1_RUN_ID, '--run-dir', str(tmp_root / 'neg_r1_id'), '--skip-tls-build'],
    )
    check('r5_1.reject_fixed_r1_run_id', p_r1_id.returncode != 0 and not (tmp_root / 'neg_r1_id').exists(),
          p_r1_id.stderr.strip())

    p_conflate, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--run-id', FIX_SOURCE_ID, '--run-dir', str(tmp_root / 'neg_conflate'), '--skip-tls-build'],
    )
    check('r5_1.reject_conflated_source_id', p_conflate.returncode != 0 and not (tmp_root / 'neg_conflate').exists(),
          p_conflate.stderr.strip())

    p_ws, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--run-id', f' {R4_RUN_ID} ', '--run-dir', str(tmp_root / 'neg_ws'), '--skip-tls-build'],
    )
    check('r5_1.reject_whitespace_run_id', p_ws.returncode != 0 and not (tmp_root / 'neg_ws').exists(),
          p_ws.stderr.strip())

    # Fake non-FIX replay whose parent dir name matches --source-bag-run-id: MUST STILL BE REFUSED!
    fake_src_rep = tmp_root / 'wrong_bag_id' / 'replay'
    fake_src_rep.mkdir(parents=True)
    shutil.copy2(FIX_REPLAY / 'manifest.jsonl', fake_src_rep / 'manifest.jsonl')
    p_bad_src, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--source-bag-run-id', 'wrong_bag_id', '--replay-dir', str(fake_src_rep),
         '--run-dir', str(tmp_root / 'neg_bad_src'), '--skip-tls-build'],
    )
    check('r5_1.reject_wrong_source_bag_run_id_even_with_matching_parent',
          p_bad_src.returncode != 0 and not (tmp_root / 'neg_bad_src').exists(),
          p_bad_src.stderr.strip())

    p_bad_rep, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--replay-dir', str(GLOBAL8_REPLAY), '--run-dir', str(tmp_root / 'neg_bad_rep'), '--skip-tls-build'],
    )
    check('r5_1.reject_wrong_replay_global8', p_bad_rep.returncode != 0 and not (tmp_root / 'neg_bad_rep').exists(),
          p_bad_rep.stderr.strip())

    # Candidate rp_cand with mismatched replay_dir (global8) must fail closed (no silent overwrite!)
    rp_mismatch = json.loads((CAND_DIR / 'release_plan_candidate.json').read_text())
    rp_mismatch['replay_dir'] = str(GLOBAL8_REPLAY)
    rp_mismatch_path = tmp_root / 'rp_mismatch_replay.json'
    rp_mismatch_path.write_text(json.dumps(rp_mismatch))
    p_cand_rep, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--rp-cand', str(rp_mismatch_path), '--run-dir', str(tmp_root / 'neg_cand_rep'), '--skip-tls-build'],
    )
    check('r5_1.reject_rp_cand_mismatched_replay_dir',
          p_cand_rep.returncode != 0 and not (tmp_root / 'neg_cand_rep').exists(),
          p_cand_rep.stderr.strip())

    # Candidate r3_cand with mismatched split must fail closed
    r3_bad_split = json.loads((CAND_DIR / 'r3_manifest_candidate.json').read_text())
    r3_bad_split['identity_split_manifest'] = str(tmp_root / 'other_split.json')
    r3_bad_split_path = tmp_root / 'r3_bad_split.json'
    r3_bad_split_path.write_text(json.dumps(r3_bad_split))
    p_cand_split, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--r3-cand', str(r3_bad_split_path), '--run-dir', str(tmp_root / 'neg_cand_split'), '--skip-tls-build'],
    )
    check('r5_1.reject_r3_cand_mismatched_split',
          p_cand_split.returncode != 0 and not (tmp_root / 'neg_cand_split').exists(),
          p_cand_split.stderr.strip())

    # Empty R3 mapping candidate refused
    r3_empty_map = json.loads((CAND_DIR / 'r3_manifest_candidate.json').read_text())
    r3_empty_map['mapping'] = {}
    r3_empty_path = tmp_root / 'r3_empty_map.json'
    r3_empty_path.write_text(json.dumps(r3_empty_map))
    p_empty_map, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--r3-cand', str(r3_empty_path), '--run-dir', str(tmp_root / 'neg_empty_map'), '--skip-tls-build'],
    )
    check('r5_1.reject_empty_r3_mapping', p_empty_map.returncode != 0 and not (tmp_root / 'neg_empty_map').exists(),
          p_empty_map.stderr.strip())

    # Missing rp replay_dir refused
    rp_no_rep = json.loads((CAND_DIR / 'release_plan_candidate.json').read_text())
    rp_no_rep.pop('replay_dir', None)
    rp_no_rep_path = tmp_root / 'rp_no_rep.json'
    rp_no_rep_path.write_text(json.dumps(rp_no_rep))
    p_no_rep, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--r4',
         '--rp-cand', str(rp_no_rep_path), '--run-dir', str(tmp_root / 'neg_no_rep'), '--skip-tls-build'],
    )
    check('r5_1.reject_missing_replay_dir_field', p_no_rep.returncode != 0, p_no_rep.stderr.strip())

    return run_dir


def test_r5_2_train_entry_and_guard(run_dir: Path, tmp_root: Path):
    p_cmd, _ = _run_cmd(
        ['bash', str(B1_DIR / 'train_b1_r4.sh'), '--run-dir', str(run_dir), '--write-argv-only'],
        label='train_r4_write_argv_only',
    )
    check('r5_2.train_r4_write_argv_exit0', p_cmd.returncode == 0, p_cmd.stdout + p_cmd.stderr)
    cmd_json = json.loads((run_dir / 'governance' / 'actual_train_command.json').read_text())
    argv = cmd_json['argv']
    argv_joined = ' '.join(argv)
    check('r5_2.actual_train_command_budgets_and_ids',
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

    p_noros, _ = _run_cmd(
        ['bash', str(B1_DIR / 'train_b1_r4.sh'), '--run-dir', str(run_dir)],
        env=_cpu_env(ROS_MASTER_URI='http://127.0.0.1:59999'),
    )
    check('r5_2.train_r4_refuses_unreachable_ros_master',
          p_noros.returncode != 0 and 'ROS master not reachable' in (p_noros.stdout + p_noros.stderr),
          p_noros.stderr.strip())

    def _clone_prepared(tag: str) -> Path:
        dst = tmp_root / f'tr_neg_{tag}'
        dst.mkdir(parents=True)
        shutil.copytree(run_dir / 'governance', dst / 'governance')
        (dst / 'governance' / 'actual_train_command.json').unlink(missing_ok=True)
        (dst / 'governance' / 'preflight_cpu_report.json').unlink(missing_ok=True)
        shutil.copytree(run_dir / 'workcopy', dst / 'workcopy')
        return dst

    d_old_wc = _clone_prepared('old_wc')
    cr_path = d_old_wc / 'workcopy' / 'utils' / 'causal_replay.py'
    cr_path.write_text(cr_path.read_text().replace('resolve_release_plan_source_bag_run_id', 'legacy_removed'))
    p_old_wc, _ = _run_cmd(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_old_wc), '--write-argv-only'],
    )
    check('r5_2.train_refuses_non_r3_workcopy', p_old_wc.returncode != 0, p_old_wc.stderr.strip())

    d_ready = _clone_prepared('has_ready')
    (d_ready / 'governance' / 'ready_runtime.json').write_text('{"state":"runtime-ready"}')
    p_ready, _ = _run_cmd(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_ready), '--write-argv-only'],
    )
    check('r5_2.train_refuses_preexisting_ready_exit3', p_ready.returncode == 3, p_ready.stderr.strip())

    d_relaxed = _clone_prepared('relaxed_r3')
    r3_bad = json.loads((d_relaxed / 'governance' / 'r3_manifest.json').read_text())
    r3_bad['mapping']['bag_run_id'] = R4_RUN_ID
    (d_relaxed / 'governance' / 'r3_manifest.json').write_text(json.dumps(r3_bad))
    p_relaxed, _ = _run_cmd(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_relaxed), '--write-argv-only'],
    )
    check('r5_2.train_refuses_relaxed_r3_mapping', p_relaxed.returncode != 0, p_relaxed.stderr.strip())

    d_stale = _clone_prepared('stale_160')
    rp_bad = json.loads((d_stale / 'governance' / 'release_plan.json').read_text())
    rp_bad['ready_budget_sec'] = 160.0
    rp_bad['deadline_offset_sec'] = 160.0
    (d_stale / 'governance' / 'release_plan.json').write_text(json.dumps(rp_bad))
    p_stale, _ = _run_cmd(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_stale), '--write-argv-only'],
    )
    check('r5_2.train_refuses_stale_160_budget', p_stale.returncode != 0, p_stale.stderr.strip())

    d_src_override = _clone_prepared('src_override')
    p_src_ov, _ = _run_cmd(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--r4', '--run-dir', str(d_src_override),
         '--source-bag-run-id', 'fake_source', '--write-argv-only'],
    )
    check('r5_2.train_refuses_source_override', p_src_ov.returncode != 0, p_src_ov.stderr.strip())

    # Live oxford_guard (480/419) -> b1_leak_watchdog -> CPU child + grandchild + watermark
    g_run = tmp_root / 'guard_live_clean'
    (g_run / 'governance').mkdir(parents=True)
    (g_run / 'model' / 'tmr_r3' / 'terminal').mkdir(parents=True)
    wm_file = g_run / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json'
    wm_file.write_text(json.dumps({
        'schema': 'tmr-terminal-v1',
        'consumed_progress_max': 359.8,
        'target_label': 'actual_consumed_watermark_not_target_140',
    }))
    desc_pid_file = g_run / 'descendant.pid'
    stub_ready = g_run / 'governance' / 'ready_runtime.json'
    stub_child_code = (
        "import json, pathlib, subprocess, sys, time; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        f"pathlib.Path({str(desc_pid_file)!r}).write_text(str(p.pid)); "
        f"pathlib.Path({str(stub_ready)!r}).write_text(json.dumps({{'state':'runtime-ready','run_id':{R4_RUN_ID!r},'ready_wall_sec':time.time(),'ready_monotonic_ns':time.monotonic_ns()}})); "
        "time.sleep(0.15); sys.exit(0)"
    )
    p_lg, _ = _run_cmd([
        sys.executable, str(GUARD_PY),
        '--ready-path', str(stub_ready),
        '--hard-sec', '480',
        '--work-sec', '419',
        '--startup-sec', '0',
        '--grace-sec', '5',
        '--status-path', str(g_run / 'governance' / 'guard_status.json'),
        '--watermark-path', str(wm_file),
        '--log', str(g_run / 'train_console.log'),
        '--',
        sys.executable, str(B1_DIR / 'b1_leak_watchdog.py'),
        '--run-dir', str(g_run),
        '--split-manifest', str(SPLIT_PATH),
        '--poll-sec', '0.05',
        '--status-path', str(g_run / 'governance' / 'leak_watchdog_status.json'),
        '--',
        sys.executable, '-c', stub_child_code,
    ], label='live_guard_480_419_clean')
    gs_clean = json.loads((g_run / 'governance' / 'guard_status.json').read_text())
    wd_clean = json.loads((g_run / 'governance' / 'leak_watchdog_status.json').read_text())
    desc_pid = int(desc_pid_file.read_text())
    check('r5_2.live_guard_480_419_clean_and_descendant_reaped',
          p_lg.returncode == 0
          and gs_clean['state'] == 'child_exit'
          and gs_clean['exit_code'] == 0
          and gs_clean['hard_sec'] == 480.0
          and gs_clean['work_sec'] == 419.0
          and gs_clean['ready_wall_sec'] is not None
          and gs_clean['group_reaped'] is True
          and (gs_clean.get('watermark') or {}).get('status') == 'ok'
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
    p_hk, _ = _run_cmd([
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
    ], label='live_guard_hardkill')
    gs_hk = json.loads((g_hard / 'governance' / 'guard_status.json').read_text())
    hard_desc_pid = int(hard_desc_file.read_text())
    check('r5_2.live_guard_hard_limit_reaps_sigterm_ignoring_group',
          p_hk.returncode == 124
          and gs_hk['state'] == 'terminated'
          and gs_hk['group_reaped'] is True
          and gs_hk['post_hard_overrun_sec'] <= 0.1
          and not _pid_alive(hard_desc_pid),
          gs_hk)

    # Live watchdog leak abort (held-out UID injected -> exit 86 + LEAK_STOP_ABORT.json + group reaped)
    split_obj = json.loads(SPLIT_PATH.read_text())
    heldout_uid = split_obj['in'][0]
    g_leak = tmp_root / 'guard_live_leak_abort'
    (g_leak / 'governance').mkdir(parents=True)
    leak_desc_file = g_leak / 'leak_desc.pid'
    leak_probe = g_leak / 'frame_identity_probe.jsonl'
    leak_code = (
        "import json, pathlib, subprocess, sys, time; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        f"pathlib.Path({str(leak_desc_file)!r}).write_text(str(p.pid)); "
        f"pathlib.Path({str(leak_probe)!r}).write_text(json.dumps({{'event': 'frame', 'source_uid': {heldout_uid!r}, 'split': 'in'}}) + '\\n'); "
        "time.sleep(60)"
    )
    p_lk, _ = _run_cmd([
        sys.executable, str(GUARD_PY),
        '--ready-path', str(g_leak / 'governance' / 'ready_runtime.json'),
        '--hard-sec', '15', '--work-sec', '0', '--grace-sec', '0.3',
        '--status-path', str(g_leak / 'governance' / 'guard_status.json'),
        '--',
        sys.executable, str(B1_DIR / 'b1_leak_watchdog.py'),
        '--run-dir', str(g_leak),
        '--split-manifest', str(SPLIT_PATH),
        '--poll-sec', '0.05',
        '--status-path', str(g_leak / 'governance' / 'leak_watchdog_status.json'),
        '--',
        sys.executable, '-c', leak_code,
    ], label='live_guard_watchdog_leak_abort')
    gs_lk = json.loads((g_leak / 'governance' / 'guard_status.json').read_text())
    leak_desc_pid = int(leak_desc_file.read_text())
    check('r5_2.live_watchdog_leak_abort_exit86_and_reaped',
          p_lk.returncode == 86
          and (g_leak / 'LEAK_STOP_ABORT.json').is_file()
          and gs_lk['exit_code'] == 86
          and gs_lk['group_reaped'] is True
          and not _pid_alive(leak_desc_pid),
          gs_lk)


def test_r5_3_legacy_r1_and_workcopy_runtime(run_dir: Path, tmp_root: Path):
    # Legacy R1 prepare + train + eval gate preservation (NO --r4)
    r1_leg_dir = tmp_root / 'r1_legacy_default'
    p_r1_prep, _ = _run_cmd(
        [sys.executable, str(B1_DIR / 'prepare_b1_r1.py'), '--run-dir', str(r1_leg_dir), '--skip-tls-build'],
        label='legacy_r1_prepare',
    )
    check('r5_3.legacy_r1_prepare_exit0', p_r1_prep.returncode == 0, p_r1_prep.stderr)
    rp_r1 = json.loads((r1_leg_dir / 'governance' / 'release_plan.json').read_text())
    check('r5_3.legacy_r1_preserves_old_config_and_omits_source_id',
          rp_r1['status'] == 'APPROVED_FOR_OXF_FULL_B1_R1'
          and rp_r1['run_id'] == R1_RUN_ID
          and 'source_bag_run_id' not in rp_r1,
          rp_r1)
    p_r1_tr, _ = _run_cmd(
        ['bash', str(B1_DIR / 'train_b1_r1.sh'), '--run-dir', str(r1_leg_dir), '--write-argv-only'],
        label='legacy_r1_train_argv',
    )
    check('r5_3.legacy_r1_train_write_argv_exit0', p_r1_tr.returncode == 0, p_r1_tr.stderr)
    r1_cmd = json.loads((r1_leg_dir / 'governance' / 'actual_train_command.json').read_text())
    check('r5_3.legacy_r1_command_mode_and_run_id',
          r1_cmd['mode'] == 'r1' and r1_cmd['run_id'] == R1_RUN_ID and r1_cmd['source_bag_run_id'] is None,
          {k: r1_cmd.get(k) for k in ('mode', 'run_id', 'source_bag_run_id')})

    # Verify legacy eval_b1_r1.sh (without --r4) still uses legacy R1 shell gate when release_plan is APPROVED_FOR_OXF_FULL_B1_R1
    # (reaches oxford_guard/eval_b1_r1.py without invoking R4 gate, even without guard_status.json / ready_runtime.json)
    r1_eval_compat = tmp_root / 'r1_legacy_eval_compat'
    (r1_eval_compat / 'governance').mkdir(parents=True)
    (r1_eval_compat / 'r4').mkdir(parents=True)
    (r1_eval_compat / 'terminal_checkpoint').mkdir(parents=True)
    (r1_eval_compat / 'governance' / 'release_plan.json').write_text(json.dumps(rp_r1))
    (r1_eval_compat / 'governance' / 'leak_watchdog_status.json').write_text(json.dumps({
        'status': 'clean', 'leaks_detected': 0,
    }))
    (r1_eval_compat / 'r4' / 'events.jsonl').write_text('{"stage":"flow_closed"}\n')
    p_r1_ev, _ = _run_cmd(
        ['bash', str(B1_DIR / 'eval_b1_r1.sh'), str(r1_eval_compat), str(r1_eval_compat / 'eval_b1')],
        label='legacy_r1_eval_compat_check',
    )
    # It enters oxford_guard -> eval_b1_r1.py (writes eval_guard_status.json) and fails later at b1-grad-roster
    check('r5_3.legacy_r1_eval_sh_bypasses_r4_gate_as_designed',
          p_r1_ev.returncode != 0
          and (r1_eval_compat / 'eval_b1' / 'eval_guard_status.json').is_file()
          and '[R4-GATE]' not in p_r1_ev.stderr,
          p_r1_ev.stderr.strip())

    # Actual prepared R4 workcopy modules on real 12-event FIX prefix (CPU stubs)
    wc = run_dir / 'workcopy'
    cpu_probe_code = f"""
import json, os, queue, sys, threading, time, types
os.environ['CUDA_VISIBLE_DEVICES'] = ''
sys.path.insert(0, {str(wc)!r})

import numpy as np
import torch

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

fix_rows = [json.loads(ln) for ln in Path({str(FIX_REPLAY / 'manifest.jsonl')!r}).read_text().splitlines() if ln.strip()][:12]
sub = Path({str(tmp_root / 'r5_3_fix_sub')!r})
sub.mkdir(parents=True, exist_ok=True)
with (sub / 'manifest.jsonl').open('w') as fh:
    for r in fix_rows:
        src = Path({str(FIX_REPLAY)!r}) / r['path']; dst = sub / r['path']
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists(): os.link(src, dst)
        fh.write(json.dumps(r) + '\\n')

sim_dir = Path({str(tmp_root / 'r5_3_sim_run')!r})
g = DummyG(); glock = threading.RLock(); g._r3_map_lock = glock
flow = FlowLedger(sim_dir / 'r4', run_id='r5_sim'); g._r4_flow = flow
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
    p_sim, _ = _run_cmd(
        [sys.executable, '-c', cpu_probe_code],
        env=_cpu_env(PYTHONPATH=str(wc)),
        label='prepared_r3_workcopy_fix_runtime',
    )
    check('r5_3.prepared_r3_workcopy_fix_runtime_exit0', p_sim.returncode == 0, p_sim.stdout + p_sim.stderr)
    sim_out = json.loads(p_sim.stdout.strip().splitlines()[-1])
    check('r5_3.prepared_r3_workcopy_ready_and_zero_leak',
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


def _write_fixture_cpu_eval_run_stub(path: Path) -> Path:
    """Fixture-only CPU stub wrapping REAL oxford_eval_run.py::main.

    Confines CPU renderer, checkpoint restore, and test-only LPIPS stub
    strictly to this fixture subprocess; host lpipsPyTorch remains untouched.
    """
    code = f"""#!/usr/bin/env python3
import importlib.util, os, sys, types
os.environ['CUDA_VISIBLE_DEVICES'] = ''
import torch

torch.Tensor.cuda = lambda self, *a, **k: self
torch.cuda.synchronize = lambda *a, **k: None
torch.cuda.is_available = lambda: False

class _FakeEvent:
    def __init__(self, *a, **k): pass
    def record(self, *a, **k): pass
    def synchronize(self): pass
    def elapsed_time(self, other): return 1.0
torch.cuda.Event = _FakeEvent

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

_orig_load = torch.load
def _cpu_load(f, *a, **k):
    k['map_location'] = 'cpu'
    return _orig_load(f, *a, **k)
torch.load = _cpu_load

# Test-only LPIPS stub confined strictly to this fixture process
lp_root = types.ModuleType('lpipsPyTorch'); lp_root.__path__ = []
lp_mods = types.ModuleType('lpipsPyTorch.modules'); lp_mods.__path__ = []
lp_mod = types.ModuleType('lpipsPyTorch.modules.lpips')
class _StubLPIPS:
    def __init__(self, net='vgg'):
        self.net = net
    def to(self, *a, **k): return self
    def eval(self): return self
    def __call__(self, x, y):
        return torch.full((1, 1, 1, 1), 0.1234, dtype=torch.float32)
lp_mod.LPIPS = _StubLPIPS
sys.modules['lpipsPyTorch'] = lp_root
sys.modules['lpipsPyTorch.modules'] = lp_mods
sys.modules['lpipsPyTorch.modules.lpips'] = lp_mod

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
    depth = torch.zeros((1, h, w), dtype=torch.float32)
    alpha = torch.zeros((1, h, w), dtype=torch.float32)
    # Sparse valid points aligned on stride-2 pixels (non-empty per camera, <<2.88M points)
    depth[:, ::20, ::20] = 5.0
    alpha[:, ::20, ::20] = 0.9
    return {{
        'render': torch.full((3, h, w), 0.5, dtype=torch.float32),
        'surf_depth': depth,
        'rend_alpha': alpha,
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


def _build_complete_r5_synthetic_run(prepared_r4_dir: Path, tmp_root: Path):
    """Build a synthetic post-train R5 run dir using real FlowLedger.close(),
    real torch.save checkpoint, real tmr-terminal-v1 manifest, and real
    oxford_guard.py + b1_leak_watchdog.py execution (zero hand-crafted guard_status).
    """
    split_obj = json.loads(SPLIT_PATH.read_text())
    heldout_uids = set(split_obj.get('in', [])) | set(split_obj.get('out', []))
    rows = [json.loads(ln) for ln in (FIX_REPLAY / 'manifest.jsonl').read_text().splitlines() if ln.strip()]
    kfs = []
    for r in rows:
        if r.get('type') != 'keyframe':
            continue
        with np.load(FIX_REPLAY / r['path'], allow_pickle=False) as d:
            suid = str(d['oxford_source_uid'])
        if suid not in heldout_uids:
            kfs.append(r)
    idx = np.linspace(0, len(kfs) - 1, 150).round().astype(int)
    chosen_kfs = [kfs[i] for i in idx]

    replay_sub = tmp_root / 'r5_eval_replay_150'
    replay_sub.mkdir(parents=True, exist_ok=True)
    with (replay_sub / 'manifest.jsonl').open('w') as fh:
        for r in chosen_kfs:
            src = FIX_REPLAY / r['path']
            dst = replay_sub / r['path']
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                os.link(src, dst)
            fh.write(json.dumps(r) + '\n')

    rd = tmp_root / 'r5_synthetic_complete_run'
    shutil.copytree(prepared_r4_dir / 'governance', rd / 'governance')
    shutil.copytree(prepared_r4_dir / 'workcopy', rd / 'workcopy')
    (rd / 'model' / 'tmr_r3' / 'terminal').mkdir(parents=True)
    (rd / 'terminal_checkpoint').mkdir(parents=True)

    # Real FlowLedger.close() -> r4/events.jsonl (with 'run_end'), events.sqlite3, integrity_service.json
    wc = rd / 'workcopy'
    sys.path.insert(0, str(wc))
    try:
        from utils.tmr_flow import FlowLedger
        t = 1_000_000_000
        clk = lambda: t
        flow = FlowLedger(rd / 'r4', clock=clk, run_id=R4_RUN_ID)
        t += 10
        flow.ready(bridge_subscribed=True, provider_initialized=True, training_ready=True,
                   at_ns=t, source_publication_mapping='bag_record')
        ready_ns = flow.ready_ns
        flow.bind_common_deadline(ready_ns, 0.0, target_progress_sec=360.0, rate=1.0,
                                  hard_limit_sec=480.0, deadline_offset_sec=419.0)
        for step, r in enumerate(chosen_kfs, start=1):
            with np.load(replay_sub / r['path'], allow_pickle=False) as d:
                suid = str(d['oxford_source_uid'])
                ht = float(d['header_ts'])
                rt = float(d['recv_ts'])
            oid = f'{R4_RUN_ID}:rgb:{step}'
            t += 10
            flow.event('rgb_replayed', oid, at_ns=t, domain='replay', topic='rgb',
                       source_uid=suid, source_time=ht, replay_recv_ts=rt)
            t += 10
            flow.event('enqueued', oid, at_ns=t, domain='replay', topic='rgb')
            t += 10
            flow.event('dequeued', oid, at_ns=t, domain='replay', topic='rgb')
            t += 10
            flow.event('accept_train', oid, at_ns=t, iteration=step, frame_uid=step - 1)
            t += 10
            sel_row = flow.event('selected', oid, at_ns=t, iteration=step)
            sel_id = sel_row['event_id']
            t += 10
            tok = f'tok-{step}'
            ver_row = flow.event('optimizer_step_verified', None, at_ns=t,
                                 iteration=step, step_token=tok, audit_mode='light',
                                 parameter_change_verified=False, changed=None,
                                 participant_occurrence_ids=[oid],
                                 selection_event_ids=[sel_id],
                                 completion_evidence='cuda_event_synchronize')
            t += 10
            flow.event('optimizer_completed', oid, at_ns=t,
                       iteration=step, rgb_update_seq=step, step_token=tok,
                       optimizer_verification_event_id=ver_row['event_id'],
                       audit_mode='light', parameter_change_verified=False,
                       participant_occurrence_ids=[oid],
                       selection_event_ids=[sel_id],
                       completion_evidence='cuda_event_synchronize',
                       finite_loss=True, effective_gradient=True)
        t += 100
        flow.close({'first_remaining_progress_sec': 0.0, 'window_end_ns': flow.common_deadline_ns})
    finally:
        if sys.path and sys.path[0] == str(wc):
            sys.path.pop(0)

    # Real tmr-terminal-v1 manifest + R3 manifest/events + real torch.save checkpoint
    term_path = rd / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json'
    term_path.write_text(json.dumps({
        'schema': 'tmr-terminal-v1',
        'kind': 'terminal',
        'phase': 'terminal',
        'directory': 'terminal',
        'deadline_known': True,
        'deadline_reached': True,
        'common_deadline_monotonic_ns': int(ready_ns + 419_000_000_000),
        'consumed_progress_max': 359.8,
        'admitted_progress_max': 359.8,
        'target_progress_sec': 359.8,
        'target_label': 'actual_consumed_watermark_not_target_140',
        'stop_gate_enabled': True,
        'stop_gate_valid': True,
    }, indent=2, sort_keys=True) + '\n')

    (rd / 'model' / 'tmr_r3' / 'events.jsonl').write_text(
        json.dumps({'event': 'optimizer_completed', 'in_window': True}) + '\n'
    )
    (rd / 'model' / 'tmr_r3' / 'manifest.json').write_text(json.dumps({
        'schema': 'tmr-r3b-v1',
        'stop_status': 'terminal barrier captured; source/coverage/alignment requirements still separate',
        'stop_gate': {'enabled': True, 'valid': True},
    }, indent=2) + '\n')

    torch.save((('cpu_stub_model_args',), 150), rd / 'terminal_checkpoint' / 'terminal_000150.pth')

    # Generate REAL guard_status.json & leak_watchdog_status.json via oxford_guard.py + b1_leak_watchdog.py
    ready_path = rd / 'governance' / 'ready_runtime.json'
    ready_payload = {
        'schema': 'oxford-causal-replay-ready-runtime-v1',
        'state': 'runtime-ready',
        'bootstrap_timeout': False,
        'prefix_released_events': 2,
        'run_id': R4_RUN_ID,
    }
    child_code = (
        "import json, pathlib, time; "
        f"p = {str(ready_path)!r}; "
        f"d = {ready_payload!r}; "
        "d['ready_wall_sec'] = time.time(); d['ready_monotonic_ns'] = time.monotonic_ns(); "
        "pathlib.Path(p).write_text(json.dumps(d)); "
        "time.sleep(0.05)"
    )
    p_train_guard, _ = _run_cmd([
        sys.executable, str(GUARD_PY),
        '--ready-path', str(ready_path),
        '--hard-sec', '480',
        '--work-sec', '419',
        '--startup-sec', '0',
        '--grace-sec', '5',
        '--status-path', str(rd / 'governance' / 'guard_status.json'),
        '--watermark-path', str(term_path),
        '--log', str(rd / 'train_console.log'),
        '--',
        sys.executable, str(B1_DIR / 'b1_leak_watchdog.py'),
        '--run-dir', str(rd),
        '--split-manifest', str(SPLIT_PATH),
        '--poll-sec', '0.05',
        '--status-path', str(rd / 'governance' / 'leak_watchdog_status.json'),
        '--',
        sys.executable, '-c', child_code,
    ], label='synthetic_train_guard_for_eval_fixture')
    if p_train_guard.returncode != 0:
        tlog = (rd / 'train_console.log').read_text() if (rd / 'train_console.log').is_file() else ''
        raise RuntimeError(f'failed to produce real guard_status (rc={p_train_guard.returncode}): {p_train_guard.stderr}\n{tlog}')

    return rd, replay_sub


def test_r5_4_eval_gates_and_lightweight_e2e(prepared_r4_dir: Path, tmp_root: Path):
    # 1) Real failed B1-R1 host run (read-only): guard exit0 + clean watchdog MUST be refused!
    r1_guard = json.loads((FAILED_R1_RUN / 'governance' / 'guard_status.json').read_text())
    r1_wd = json.loads((FAILED_R1_RUN / 'governance' / 'leak_watchdog_status.json').read_text())
    r1_eval_out = tmp_root / 'refused_r1_eval_out'
    p_r1_sh, _ = _run_cmd(
        ['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(FAILED_R1_RUN), '--out-dir', str(r1_eval_out)],
        label='eval_r4_refuse_failed_b1_r1',
    )
    check('r5_4.eval_sh_refuses_real_failed_b1_r1_despite_exit0',
          r1_guard.get('exit_code') == 0 and r1_wd.get('status') == 'clean'
          and p_r1_sh.returncode != 0
          and not r1_eval_out.exists()
          and 'missing_ready_runtime' in p_r1_sh.stderr
          and 'r3_measurement_stopped' in p_r1_sh.stderr
          and 'missing_recoverable_checkpoint' in p_r1_sh.stderr,
          p_r1_sh.stderr.strip())

    p_r1_leg, _ = _run_cmd(
        ['bash', str(B1_DIR / 'eval_b1_r1.sh'), str(FAILED_R1_RUN), str(tmp_root / 'refused_r1_leg')],
    )
    check('r5_4.eval_sh_legacy_refuses_real_failed_b1_r1',
          p_r1_leg.returncode != 0 and not (tmp_root / 'refused_r1_leg').exists(),
          p_r1_leg.stderr.strip())

    r1_py_out = tmp_root / 'refused_r1_py_out'
    p_r1_py, _ = _run_cmd(
        [sys.executable, str(EVAL_R1_PY), '--r4', '--run-dir', str(FAILED_R1_RUN), '--out-dir', str(r1_py_out)],
    )
    check('r5_4.eval_py_r4_refuses_real_failed_b1_r1',
          p_r1_py.returncode != 0 and not r1_py_out.exists() and 'EvalGateError' in p_r1_py.stderr,
          p_r1_py.stderr.strip())

    # 2) Build valid R5 synthetic run (real guard_status, real FlowLedger, real torch.save ckpt)
    valid_rd, replay_sub = _build_complete_r5_synthetic_run(prepared_r4_dir, tmp_root)

    # Confirm valid_rd passes check-eval cleanly before testing single-factor mutations
    p_pre, _ = _run_cmd([sys.executable, str(B1_DIR / 'r4_entry_gate.py'), 'check-eval', '--run-dir', str(valid_rd)])
    check('r5_4.valid_fixture_passes_check_eval', p_pre.returncode == 0, p_pre.stderr)

    def _clone_valid(tag: str) -> Path:
        dst = tmp_root / f'ev_neg_{tag}'
        shutil.copytree(valid_rd, dst)
        return dst

    def _assert_eval_refused(tag: str, mutator, expected_token: str, *, expected_rc: int | None = None):
        d = _clone_valid(tag)
        mutator(d)
        p, _ = _run_cmd(['bash', str(B1_DIR / 'eval_b1_r4.sh'), '--run-dir', str(d)])
        ok = (p.returncode != 0 and not (d / 'eval_b1').exists())
        if expected_rc is not None:
            ok = ok and (p.returncode == expected_rc)
        if expected_token:
            ok = ok and (expected_token in p.stderr)
        check(f'r5_4.eval_sh_refuses_{tag}', ok, p.stderr.strip())

    # All R4 + new R5 single-factor negative counterexamples via REAL eval_b1_r4.sh
    _assert_eval_refused('missing_release_plan', lambda d: (d / 'governance' / 'release_plan.json').unlink(), 'missing_release_plan')
    _assert_eval_refused('missing_guard_status', lambda d: (d / 'governance' / 'guard_status.json').unlink(), 'missing_guard_status')
    _assert_eval_refused('missing_r3_manifest_config', lambda d: (d / 'governance' / 'r3_manifest.json').unlink(), 'missing_r3_manifest_config')

    def _mut_guard_ready_none(d):
        p = d / 'governance' / 'guard_status.json'
        g = json.loads(p.read_text()); g['state'] = 'ready'; g['exit_code'] = None
        p.write_text(json.dumps(g))
    _assert_eval_refused('guard_state_ready_exit_none', _mut_guard_ready_none, 'guard_state_not_child_exit:ready')

    def _mut_guard_term(d):
        p = d / 'governance' / 'guard_status.json'
        g = json.loads(p.read_text()); g['state'] = 'terminated'; g['exit_code'] = 124
        p.write_text(json.dumps(g))
    _assert_eval_refused('guard_terminated', _mut_guard_term, 'guard_terminated')

    def _mut_guard_not_reaped(d):
        p = d / 'governance' / 'guard_status.json'
        g = json.loads(p.read_text()); g['group_reaped'] = False
        p.write_text(json.dumps(g))
    _assert_eval_refused('guard_group_not_reaped', _mut_guard_not_reaped, 'guard_group_not_reaped')

    def _mut_wm_missing(d):
        p = d / 'governance' / 'guard_status.json'
        g = json.loads(p.read_text()); g['watermark'] = {'path': str(d / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json'), 'status': 'missing'}
        p.write_text(json.dumps(g))
    _assert_eval_refused('guard_watermark_missing', _mut_wm_missing, 'guard_watermark_not_ok:missing')

    def _mut_wm_mismatch(d):
        p = d / 'governance' / 'guard_status.json'
        g = json.loads(p.read_text()); g['watermark']['value'] = 123.4
        p.write_text(json.dumps(g))
    _assert_eval_refused('guard_watermark_value_mismatch', _mut_wm_mismatch, 'guard_watermark_value_mismatch')

    def _mut_wrong_source_in_rp(d):
        p = d / 'governance' / 'release_plan.json'
        rp = json.loads(p.read_text()); rp['source_bag_run_id'] = 'wrong_bag'
        p.write_text(json.dumps(rp))
    _assert_eval_refused('wrong_source_bag_run_id', _mut_wrong_source_in_rp, 'r4_config_invalid')

    def _mut_global8_replay_in_rp(d):
        p = d / 'governance' / 'release_plan.json'
        rp = json.loads(p.read_text()); rp['replay_dir'] = str(GLOBAL8_REPLAY)
        p.write_text(json.dumps(rp))
    _assert_eval_refused('wrong_replay_global8_in_rp', _mut_global8_replay_in_rp, 'r4_config_invalid')

    _assert_eval_refused('missing_ready_only', lambda d: (d / 'governance' / 'ready_runtime.json').unlink(), 'missing_ready_runtime')

    def _mut_boot_to(d):
        p = d / 'governance' / 'ready_runtime.json'
        rd = json.loads(p.read_text()); rd['bootstrap_timeout'] = True
        p.write_text(json.dumps(rd))
    _assert_eval_refused('bootstrap_timeout', _mut_boot_to, 'ready_bootstrap_timeout')

    def _mut_ready_run_mismatch(d):
        p = d / 'governance' / 'ready_runtime.json'
        rd = json.loads(p.read_text()); rd['run_id'] = 'other_run_id'
        p.write_text(json.dumps(rd))
    _assert_eval_refused('ready_run_id_mismatch', _mut_ready_run_mismatch, 'ready_run_id_mismatch')

    _assert_eval_refused(
        'r3_measurement_stopped',
        lambda d: (d / 'model' / 'tmr_r3' / 'events.jsonl').write_text(json.dumps({'event': 'measurement_stopped', 'reason': 'insufficient'}) + '\n'),
        'r3_measurement_stopped',
    )

    _assert_eval_refused(
        'r3_stopped_manifest',
        lambda d: (d / 'model' / 'tmr_r3' / 'manifest.json').write_text(json.dumps({'schema': 'tmr-r3b-v1', 'stop_status': 'stopped: premature'})),
        'r3_stop_status',
    )

    _assert_eval_refused('missing_terminal_manifest', lambda d: (d / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json').unlink(), 'missing_r3_terminal_manifest')
    _assert_eval_refused('missing_checkpoint', lambda d: (d / 'terminal_checkpoint' / 'terminal_000150.pth').unlink(), 'missing_recoverable_checkpoint')
    _assert_eval_refused('garbage_checkpoint_bytes', lambda d: (d / 'terminal_checkpoint' / 'terminal_000150.pth').write_bytes(b'not_a_torch_ckpt'), 'unreadable_or_invalid_checkpoint')

    _assert_eval_refused(
        'unclosed_r4',
        lambda d: (d / 'r4' / 'events.jsonl').write_text(json.dumps({'stage': 'rgb_replayed'}) + '\n'),
        'r4_events_not_closed',
    )
    _assert_eval_refused(
        'corrupt_r4_line_with_run_end',
        lambda d: (d / 'r4' / 'events.jsonl').write_text('{"stage":"run_end"}\n{corrupt_json\n'),
        'corrupt_r4_event_line',
    )
    _assert_eval_refused(
        'leak_abort_exit86',
        lambda d: (d / 'LEAK_STOP_ABORT.json').write_text(json.dumps({'status': 'ABORTED'})),
        'leak abort exists',
        expected_rc=86,
    )

    # 3) Lightweight positive E2E through REAL eval_b1_r4.sh -> oxford_guard 180s ->
    #    real oxford_eval_prepare + real oxford_eval_run (fixture-only CPU renderer + LPIPS stub) +
    #    real oxford_eval_geometry (360s_full_window & 140s_frozen with small subsampled TLS fixtures)
    small_tls_360 = tmp_root / 'small_tls_360_fixture.npy'
    small_tls_140 = tmp_root / 'small_tls_140_fixture.npy'
    np.save(small_tls_360, np.asarray(np.load(TLS_360_NPY, mmap_mode='r')[::1000], dtype=np.float32))
    np.save(small_tls_140, np.asarray(np.load(TLS_140_NPY, mmap_mode='r')[::1000], dtype=np.float32))

    eval_stub_py = _write_fixture_cpu_eval_run_stub(tmp_root / 'cpu_eval_run_fixture_stub.py')
    eval_out = valid_rd / 'eval_b1'
    p_pos, dt_eval = _run_cmd(
        [
            'bash', str(B1_DIR / 'eval_b1_r4.sh'),
            '--run-dir', str(valid_rd),
            '--out-dir', str(eval_out),
            '--replay-dir', str(replay_sub),
        ],
        env=_cpu_env(
            B1_EVAL_RUN_SCRIPT=str(eval_stub_py),
            B1_TLS_360=str(small_tls_360),
            B1_TLS_140=str(small_tls_140),
        ),
        label='eval_b1_r4_lightweight_e2e_180s_guard',
    )
    console_log = (eval_out / 'eval_console.log').read_text() if (eval_out / 'eval_console.log').is_file() else ''
    check('r5_4.eval_r4_lightweight_e2e_exit0',
          p_pos.returncode == 0,
          f'rc={p_pos.returncode} wall={dt_eval:.2f}s\n{p_pos.stdout}\n{p_pos.stderr}\nLOG:\n{console_log[-2000:]}')

    egs = json.loads((eval_out / 'eval_guard_status.json').read_text())
    esum = json.loads((eval_out / 'b1_eval_summary.json').read_text())
    check('r5_4.eval_guard_180_clean',
          egs['schema'] == 'oxford-guard-status-v2'
          and egs['state'] == 'child_exit'
          and egs['exit_code'] == 0
          and egs['group_reaped'] is True
          and egs['hard_sec'] == 180.0
          and egs['work_sec'] == 0.0
          and egs['post_hard_overrun_sec'] == 0.0,
          {k: egs.get(k) for k in ('schema', 'state', 'exit_code', 'group_reaped', 'hard_sec', 'work_sec', 'post_hard_overrun_sec')})

    nvs = esum['official_nvs_128']
    check('r5_4.eval_summary_128_nvs_150_grad_dual_roi',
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
          and esum['gradient_roster']['gradient_attribution_closed'] is True
          and esum['geometry_360s_full_window']['roi_kind'] == '360s_full_window'
          and esum['geometry_360s_full_window']['status'] == 'measured'
          and esum['geometry_360s_full_window']['verified_cameras'] == 150
          and esum['geometry_140s_frozen_historical']['roi_kind'] == '140s_frozen'
          and esum['geometry_140s_frozen_historical']['status'] == 'measured'
          and esum['geometry_140s_frozen_historical']['verified_cameras'] == 150,
          {'wall_sec': dt_eval, 'nvs': nvs,
           'g360': esum['geometry_360s_full_window']['status'],
           'g140': esum['geometry_140s_frozen_historical']['status']})

    # 4) Eval guard hard-limit termination & descendant reclamation counterexample
    #    Uses real oxford_guard (--ready-path "") -> eval_b1_r1.py --r4 -> hanging eval_run stub + SIGTERM-ignoring grandchild
    ev_hang_dir = _clone_valid('eval_guard_hang')
    hang_out = ev_hang_dir / 'eval_b1'
    shutil.rmtree(hang_out, ignore_errors=True)
    # Rebind guard_status watermark path to the cloned run_dir (r4_entry_gate rejects cross-run watermark paths)
    hang_gs_path = ev_hang_dir / 'governance' / 'guard_status.json'
    hang_gs_obj = json.loads(hang_gs_path.read_text())
    hang_term_str = str(ev_hang_dir / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json')
    hang_gs_obj['watermark_path'] = hang_term_str
    hang_gs_obj['watermark']['path'] = hang_term_str
    hang_gs_path.write_text(json.dumps(hang_gs_obj, indent=2))
    hang_pid_file = ev_hang_dir / 'hang_grand.pid'
    hang_stub = tmp_root / 'eval_hang_stub.py'
    hang_stub.write_text(
        "import pathlib, signal, subprocess, sys, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)'])\n"
        f"pathlib.Path({str(hang_pid_file)!r}).write_text(str(p.pid))\n"
        "time.sleep(60)\n"
    )
    p_ev_hk, _ = _run_cmd([
        sys.executable, str(GUARD_PY),
        '--ready-path', '',
        '--hard-sec', '8.0',
        '--work-sec', '0',
        '--startup-sec', '0',
        '--grace-sec', '0.3',
        '--status-path', str(hang_out / 'eval_guard_status.json'),
        '--',
        sys.executable, str(EVAL_R1_PY),
        '--r4',
        '--run-dir', str(ev_hang_dir),
        '--out-dir', str(hang_out),
        '--replay-dir', str(replay_sub),
        '--eval-run-script', str(hang_stub),
    ], label='eval_guard_hardkill_reap')
    check('r5_4.eval_guard_hang_pid_written',
          hang_pid_file.is_file(),
          f'rc={p_ev_hk.returncode} stdout={p_ev_hk.stdout[-500:]} stderr={p_ev_hk.stderr[-500:]}')
    ev_hk_gs = json.loads((hang_out / 'eval_guard_status.json').read_text())
    hang_pid = int(hang_pid_file.read_text())
    check('r5_4.eval_guard_hard_limit_reaps_descendant',
          p_ev_hk.returncode == 124
          and ev_hk_gs['state'] == 'terminated'
          and ev_hk_gs['group_reaped'] is True
          and ev_hk_gs['post_hard_overrun_sec'] <= 0.1
          and not _pid_alive(hang_pid),
          ev_hk_gs)

    return {
        'eval_e2e_wall_sec': dt_eval,
        'eval_guard_status': {k: egs.get(k) for k in ('schema', 'state', 'exit_code', 'group_reaped', 'hard_sec', 'work_sec', 'elapsed_sec', 'post_hard_overrun_sec')},
        'n_frames_official': nvs['n_frames'],
        'in_n': nvs['in']['n'],
        'out_n': nvs['out']['n'],
        'admitted_export_count': nvs['admitted_export_count'],
        'unique_gradient_cameras': esum['gradient_roster']['unique_gradient_cameras'],
        'geometry_360s_status': esum['geometry_360s_full_window']['status'],
        'geometry_360s_verified_cameras': esum['geometry_360s_full_window']['verified_cameras'],
        'geometry_140s_status': esum['geometry_140s_frozen_historical']['status'],
        'geometry_140s_verified_cameras': esum['geometry_140s_frozen_historical']['verified_cameras'],
        'small_tls_360_points': int(np.load(small_tls_360, mmap_mode='r').shape[0]),
        'small_tls_140_points': int(np.load(small_tls_140, mmap_mode='r').shape[0]),
        'fixture_stubs_confined_to_subprocess': ['gaussian_renderer', 'scene.gaussian_model', 'scene.cameras', 'lpipsPyTorch.modules.lpips'],
        'host_lpips_untouched': True,
    }


def main():
    t_start = time.monotonic()
    test_r5_0_environment_and_contracts()
    with tempfile.TemporaryDirectory(prefix='oxf_b1_r5_entry_cpu_') as td:
        tmp_root = Path(td)
        prepared_r4_dir = test_r5_1_prepare_cli(tmp_root)
        test_r5_2_train_entry_and_guard(prepared_r4_dir, tmp_root)
        test_r5_3_legacy_r1_and_workcopy_runtime(prepared_r4_dir, tmp_root)
        eval_info = test_r5_4_eval_gates_and_lightweight_e2e(prepared_r4_dir, tmp_root)

    cuda_init = bool(torch.cuda.is_initialized())
    check('final.torch_cuda_not_initialized', not cuda_init)
    check('final.live_r4_run_dir_still_unused', not (OX / 'runs' / R4_RUN_ID).exists())

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        'schema': 'oxf-b1-r5-entry-cpu-summary-v1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'elapsed_sec': round(time.monotonic() - t_start, 3),
        'env': {
            'CUDA_VISIBLE_DEVICES': os.environ.get('CUDA_VISIBLE_DEVICES'),
            'OMP_NUM_THREADS': os.environ.get('OMP_NUM_THREADS'),
            'MKL_NUM_THREADS': os.environ.get('MKL_NUM_THREADS'),
        },
        'torch_cuda_initialized': cuda_init,
        'live_r4_run_dir_exists': (OX / 'runs' / R4_RUN_ID).exists(),
        'total_checks': len(RESULTS),
        'passed_checks': sum(1 for r in RESULTS if r['passed']),
        'failed_checks': [r['name'] for r in RESULTS if not r['passed']],
        'eval_lightweight_e2e': eval_info,
        'commands': COMMANDS,
        'checks': RESULTS,
    }
    out_path = OUT_DIR / 'b1_r5_entry_cpu_summary.json'
    out_path.write_text(json.dumps(summary, indent=2) + '\n')
    print(f'\nALL {len(RESULTS)} CHECKS PASSED in {summary["elapsed_sec"]:.2f}s; '
          f'cuda_initialized={cuda_init}; summary={out_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
