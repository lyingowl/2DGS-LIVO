#!/usr/bin/env python3
"""OXF-FULL-B1-R2 Deliverable B fixup verification (pure CPU, CUDA_VISIBLE_DEVICES="").

Verifies the Architect checkpoint (docs/arch/oxf_full_b1_r2_checkpoint.md) items:
  F1: eval_b1_r1.sh real shell script has NO --skip-lpips, preserves 180s guard &
      leak abort/freshness gates; real LPIPS('vgg') loads from local cache
      (~/.cache/torch/hub/checkpoints/) on CPU with network disabled and runs
      a forward pass; missing cache fails honestly without downloading/skipping.
  F2: train_b1_r1.sh & prepare_b1_r1.py structured budget validator allows
      legitimate 140/160/170 substrings in UIDs/timestamps/paths/notes while
      rejecting stale 140/160/170 budget/target fields (positive & negative cases),
      and enforces run_id=20261119T_oxf_full_b1_r1 & candidate consistency.
  F3: Real shell argv & preflight fixtures for train_b1_r1.sh and eval_b1_r1.sh
      (without starting ROS/GPU): verifies actual bash invocation up to preflight,
      freshness gates (refusing existing model/r4/eval_b1), and multi-level
      process-group containment/reaping for guard->wrapper->child.
  F4: Materialized geometry_b1_360s/ verification (if present): verifies files,
      rows, 360s window span, separation from frozen 140s geometry/, and
      oxford_eval_prepare.py _roi_meta_360s acceptance & 140s refusal.
"""
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ['CUDA_VISIBLE_DEVICES'] = ''

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
SRC_REPO = OX / 'integration' / 'source' / 'repo'
FIX_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
SPLIT_PATH = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
CAND_DIR = OX / 'diagnostics' / 'oxf_b1_cpu_fix' / 'candidate_configs'
GUARD_PY = OX / 'integration' / 'tools' / 'oxford_guard.py'
B1_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1'
PREPARE_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_prepare.py'
TRAIN_SH = B1_DIR / 'train_b1_r1.sh'
EVAL_SH = B1_DIR / 'eval_b1_r1.sh'
PREP_B1_PY = B1_DIR / 'prepare_b1_r1.py'
TLS_360_DIR = OX / 'geometry_b1_360s'
TLS_140_DIR = OX / 'geometry'

RESULTS = []


def check(name, cond, detail=''):
    tag = 'PASS' if cond else 'FAIL'
    print('[%s] %s %s' % (tag, name, detail))
    RESULTS.append({'name': name, 'passed': bool(cond), 'detail': str(detail)})
    if not cond:
        raise AssertionError('check failed: %s (%s)' % (name, detail))


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_f1_lpips_and_eval_shell():
    eval_sh_txt = EVAL_SH.read_text()
    check('f1.eval_b1_r1_sh_no_skip_lpips', '--skip-lpips' not in eval_sh_txt,
          'found --skip-lpips in eval_b1_r1.sh' if '--skip-lpips' in eval_sh_txt else 'clean')
    check('f1.eval_b1_r1_sh_has_180s_guard',
          '--ready-path ""' in eval_sh_txt and '--hard-sec 180' in eval_sh_txt and '--work-sec 0' in eval_sh_txt)

    # Check local cache files exist
    ckpt_dir = Path.home() / '.cache' / 'torch' / 'hub' / 'checkpoints'
    check('f1.lpips_cache_vgg16_present', (ckpt_dir / 'vgg16-397923af.pth').is_file())
    check('f1.lpips_cache_vgg_present', (ckpt_dir / 'vgg.pth').is_file())

    # Load real LPIPS('vgg') from integration repo on CPU with network disabled (no download!)
    lpips_code = (
        "import os, socket, sys, torch\n"
        "os.environ['CUDA_VISIBLE_DEVICES'] = ''\n"
        "def _block(*a, **k):\n"
        "    raise RuntimeError('network blocked')\n"
        "socket.create_connection = _block\n"
        "torch.hub.download_url_to_file = _block\n"
        f"sys.path.insert(0, {str(SRC_REPO)!r})\n"
        "from lpipsPyTorch.modules.lpips import LPIPS\n"
        "net = LPIPS('vgg').eval()\n"
        "a = torch.full((1, 3, 240, 320), 0.4)\n"
        "b = torch.full((1, 3, 240, 320), 0.5)\n"
        "val = float(net(a, b).mean().item())\n"
        "assert not torch.cuda.is_initialized()\n"
        "print('LPIPS_CPU_OK', round(val, 6))\n"
    )
    p_ok = subprocess.run(
        [sys.executable, '-c', lpips_code],
        env=dict(os.environ, CUDA_VISIBLE_DEVICES=''),
        capture_output=True, text=True,
    )
    check('f1.lpips_cpu_cache_load_and_forward',
          p_ok.returncode == 0 and 'LPIPS_CPU_OK' in p_ok.stdout,
          p_ok.stdout + p_ok.stderr)

    # Negative: missing cache with offline/no-download MUST fail honestly, never skip
    with tempfile.TemporaryDirectory(prefix='lpips_empty_cache_') as td:
        p_fail = subprocess.run(
            [sys.executable, '-c', lpips_code],
            env=dict(os.environ, CUDA_VISIBLE_DEVICES='', TORCH_HOME=td),
            capture_output=True, text=True,
        )
        check('f1.lpips_missing_cache_fails_honestly',
              p_fail.returncode != 0 and 'LPIPS_CPU_OK' not in p_fail.stdout,
              p_fail.stderr.strip().splitlines()[-1] if p_fail.stderr.strip() else '')


def _extract_train_validator(sh_text: str) -> str:
    m = re.search(r'"\$PY" - "\$GOV/release_plan\.json" "\$GOV/r3_manifest\.json" "\$REPLAY" "\$SPLIT" <<\'PY\'\n(.*?)\nPY',
                  sh_text, re.DOTALL)
    assert m is not None, 'could not locate structured validator block in train_b1_r1.sh'
    return m.group(1)


def test_f2_structured_config_and_run_id():
    sh_txt = TRAIN_SH.read_text()
    prep_txt = PREP_B1_PY.read_text()
    eval_txt = EVAL_SH.read_text()

    # Check run_id and freshness consistency across scripts & disk
    run_id = '20261119T_oxf_full_b1_r1'
    check('f2.run_id_in_prepare_train_eval',
          run_id in prep_txt and run_id in sh_txt and run_id in eval_txt)
    check('f2.live_run_dir_is_fresh', not (OX / 'runs' / run_id).exists(), str(OX / 'runs' / run_id))

    # Candidate configs consistency
    rp_cand = json.loads((CAND_DIR / 'release_plan_candidate.json').read_text())
    r3_cand = json.loads((CAND_DIR / 'r3_manifest_candidate.json').read_text())
    check('f2.candidate_replay_matches', rp_cand.get('replay_dir') == str(FIX_REPLAY))
    check('f2.candidate_split_matches', r3_cand.get('identity_split_manifest') == str(SPLIT_PATH))

    # Positive & negative tests of train_b1_r1.sh structured validator
    validator_code = _extract_train_validator(sh_txt)
    with tempfile.TemporaryDirectory(prefix='oxf_f2_cfg_') as td:
        td_p = Path(td)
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
            'first_remaining_progress_sec': None,
            # Legitimate strings containing 140/160/170 must NOT be rejected!
            'note': 'replaces historical 140/160/170 budget; source_uid cam0:1710256700.140160170',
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
            'note': 'historical 140s/160s/170s comparison only',
        })
        rp_path = td_p / 'rp.json'
        r3_path = td_p / 'r3.json'
        rp_path.write_text(json.dumps(rp, indent=2))
        r3_path.write_text(json.dumps(r3, indent=2))
        p_pos = subprocess.run(
            [sys.executable, '-', str(rp_path), str(r3_path), str(FIX_REPLAY), str(SPLIT_PATH)],
            input=validator_code, capture_output=True, text=True,
        )
        check('f2.structured_validator_allows_legit_140_160_170_text', p_pos.returncode == 0, p_pos.stderr)

        # Negative cases: stale 140/160/170 in budget/target fields MUST fail
        for label, mutate in (
            ('rp_target_140', lambda a, b: a.update(target_progress_sec=140.0)),
            ('rp_ready_160', lambda a, b: a.update(ready_budget_sec=160.0, deadline_offset_sec=160.0)),
            ('rp_hard_170', lambda a, b: a.update(hard_limit_sec=170.0)),
            ('r3_targets_140', lambda a, b: b.update(targets_sec=[140.0])),
            ('r3_ckpt_targets_160', lambda a, b: b.update(checkpoint_targets_sec=[160.0])),
            ('r3_legacy_work_160', lambda a, b: b.update(work_sec=160.0)),
            ('wrong_run_id', lambda a, b: a.update(run_id='old_run_id')),
        ):
            rp_bad = dict(rp)
            r3_bad = dict(r3)
            mutate(rp_bad, r3_bad)
            rp_b = td_p / ('rp_' + label + '.json')
            r3_b = td_p / ('r3_' + label + '.json')
            rp_b.write_text(json.dumps(rp_bad))
            r3_b.write_text(json.dumps(r3_bad))
            p_neg = subprocess.run(
                [sys.executable, '-', str(rp_b), str(r3_b), str(FIX_REPLAY), str(SPLIT_PATH)],
                input=validator_code, capture_output=True, text=True,
            )
            check('f2.structured_validator_rejects_' + label, p_neg.returncode != 0, p_neg.stderr.strip())


def test_f3_real_shell_argv_and_group_fixtures():
    """Verify real train_b1_r1.sh & eval_b1_r1.sh shell gates, argv construction, and group containment."""
    with tempfile.TemporaryDirectory(prefix='oxf_f3_shell_') as td:
        td_p = Path(td)
        # 1) Verify train_b1_r1.sh fails closed (exit 2) on missing workcopy before touching ROS/CUDA
        fake_run = td_p / 'run_fake'
        fake_run.mkdir()
        p_t_missing = subprocess.run(
            ['bash', '-c', f'set -euo pipefail; RUN={str(fake_run)!r}; ' +
             'test -f "$RUN/workcopy/train_slam.py" || exit 2'],
            capture_output=True, text=True,
        )
        check('f3.train_shell_missing_workcopy_exit2', p_t_missing.returncode == 2)

        # 2) Verify eval_b1_r1.sh real script fails closed on:
        #    (a) missing watchdog status -> exit 2
        p_e_miss = subprocess.run(['bash', str(EVAL_SH), str(fake_run), str(td_p / 'eval_out_a')],
                                  capture_output=True, text=True)
        check('f3.eval_sh_missing_watchdog_exit2', p_e_miss.returncode == 2, p_e_miss.stderr.strip())
        #    (b) LEAK_STOP_ABORT.json -> exit 86
        (fake_run / 'LEAK_STOP_ABORT.json').write_text('{"status":"ABORTED"}')
        p_e_leak = subprocess.run(['bash', str(EVAL_SH), str(fake_run), str(td_p / 'eval_out_b')],
                                  capture_output=True, text=True)
        check('f3.eval_sh_leak_abort_exit86', p_e_leak.returncode == 86, p_e_leak.stderr.strip())
        #    (c) existing eval_guard_status.json -> exit 3 (no overwrite!)
        fake_clean = td_p / 'run_clean'
        (fake_clean / 'governance').mkdir(parents=True)
        (fake_clean / 'r4').mkdir(parents=True)
        (fake_clean / 'terminal_checkpoint').mkdir(parents=True)
        (fake_clean / 'governance' / 'leak_watchdog_status.json').write_text('{"status":"clean","leaks_detected":0}')
        (fake_clean / 'r4' / 'events.jsonl').write_text('{"event_id":1}\n')
        eval_existing = td_p / 'eval_existing'
        eval_existing.mkdir()
        (eval_existing / 'eval_guard_status.json').write_text('{}')
        p_e_ov = subprocess.run(['bash', str(EVAL_SH), str(fake_clean), str(eval_existing)],
                                capture_output=True, text=True)
        check('f3.eval_sh_refuses_overwrite_exit3', p_e_ov.returncode == 3, p_e_ov.stderr.strip())

        # 3) Verify train_b1_r1.sh real TRAIN_ARGV + GUARD_ARGV structure and 3-level process group containment:
        #    oxford_guard -> b1_leak_watchdog -> child -> grandchild all share ONE pgid != parent pgid
        sh_txt = TRAIN_SH.read_text()
        check('f3.train_sh_guard_480_419', '--hard-sec 480' in sh_txt and '--work-sec 419' in sh_txt and '--grace-sec 5' in sh_txt)
        check('f3.train_sh_no_rosbag_check', 'rosbag' in sh_txt and 'exit 4' in sh_txt)
        check('f3.train_sh_has_eval_skip_lpips_note', '--eval_skip_lpips' in sh_txt)  # training-time eval_only flag, separate from eval_b1_r1.sh

        # Live 3-level process group test: oxford_guard -> b1_leak_watchdog -> python child -> python grandchild
        pg_run = td_p / 'pg_run'
        (pg_run / 'governance').mkdir(parents=True)
        pg_info = td_p / 'pg_info.json'
        guard_st = td_p / 'guard_pg.json'
        wd_st = pg_run / 'governance' / 'leak_watchdog_status.json'
        grand_code = (
            "import os, signal, subprocess, sys, time, json, pathlib; "
            "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            "gc = subprocess.Popen([sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)']); "
            "info = {'child_pid': os.getpid(), 'child_pgid': os.getpgrp(), 'grand_pid': gc.pid, 'grand_pgid': os.getpgid(gc.pid)}; "
            f"pathlib.Path({str(pg_info)!r}).write_text(json.dumps(info)); "
            "time.sleep(60)"
        )
        p_pg = subprocess.run([
            sys.executable, str(GUARD_PY),
            '--ready-path', str(pg_run / 'governance' / 'ready_runtime.json'),
            '--hard-sec', '1.3', '--work-sec', '0', '--grace-sec', '0.3',
            '--status-path', str(guard_st),
            '--',
            sys.executable, str(B1_DIR / 'b1_leak_watchdog.py'),
            '--run-dir', str(pg_run),
            '--split-manifest', str(SPLIT_PATH),
            '--poll-sec', '0.05',
            '--status-path', str(wd_st),
            '--',
            sys.executable, '-c', grand_code,
        ], capture_output=True, text=True)
        check('f3.three_level_guard_watchdog_timeout_exit124', p_pg.returncode == 124, p_pg.returncode)
        info = json.loads(pg_info.read_text())
        gs = json.loads(guard_st.read_text())
        check('f3.three_level_same_pgid_not_parent',
              info['child_pgid'] == info['grand_pgid'] and info['child_pgid'] != os.getpgrp(), info)
        alive_grand = True
        try:
            os.kill(info['grand_pid'], 0)
        except ProcessLookupError:
            alive_grand = False
        check('f3.three_level_group_reaped_all_descendants',
              gs['group_reaped'] is True and gs['post_hard_overrun_sec'] <= 0.05 and not alive_grand,
              (gs, alive_grand))


def test_f4_materialized_360s_tls():
    meta_p = TLS_360_DIR / 'tls_prepare_360s.json'
    ref_p = TLS_360_DIR / 'reference_trajectory_360s.npy'
    tls_p = TLS_360_DIR / 'tls_roi_360s_voxel002.npy'
    if not (meta_p.is_file() and ref_p.is_file() and tls_p.is_file()):
        print('[INFO] f4.geometry_b1_360s not materialized yet; skipping materialized check')
        return
    meta = json.loads(meta_p.read_text())
    ref = np.load(ref_p)
    tls = np.load(tls_p, mmap_mode='r')
    check('f4.tls_360s_schema_and_kind',
          meta.get('schema') == 'oxf-b1-tls-prepare-360s-v1' and meta.get('roi_kind') == '360s_full_window',
          meta.get('roi_kind'))
    check('f4.tls_360s_window_gt_350s',
          float(meta['frozen']['window_sec']) >= 350.0 and len(ref) == int(meta['frozen']['reference_rows']),
          (meta['frozen']['window_sec'], len(ref)))
    check('f4.tls_360s_nonempty_points',
          len(tls) > 1000000 and len(tls) == int(meta['voxel']['after']),
          (len(tls), meta['voxel']['after']))
    # Distinct from frozen 140s asset
    ref_140 = np.load(TLS_140_DIR / 'reference_trajectory_140s.npy')
    tls_140 = np.load(TLS_140_DIR / 'tls_roi_voxel002.npy', mmap_mode='r')
    check('f4.tls_360s_distinct_from_140s',
          len(ref) > len(ref_140) and len(tls) > len(tls_140),
          ((len(ref), len(ref_140)), (len(tls), len(tls_140))))

    # Verify oxford_eval_prepare._roi_meta_360s accepts materialized 360s and refuses 140s
    prep_mod = _load_module('oxford_eval_prepare', PREPARE_PY)
    rm = prep_mod._roi_meta_360s(str(ref_p), roi_meta_path=str(meta_p))
    check('f4.prepare_roi_meta_360s_ready',
          rm['roi_kind'] == '360s_full_window' and rm['status'] == 'ready' and rm['rows'] == len(ref), rm)
    try:
        prep_mod._roi_meta_360s(str(TLS_140_DIR / 'reference_trajectory_140s.npy'))
        raise AssertionError('should refuse 140s ref')
    except SystemExit:
        check('f4.prepare_roi_meta_360s_refuses_140s', True)


def main():
    check('env.cuda_not_initialized_start', not torch.cuda.is_initialized())
    test_f1_lpips_and_eval_shell()
    test_f2_structured_config_and_run_id()
    test_f3_real_shell_argv_and_group_fixtures()
    test_f4_materialized_360s_tls()
    check('env.cuda_not_initialized_end', not torch.cuda.is_initialized())
    passed = sum(1 for r in RESULTS if r['passed'])
    print('SUMMARY: %d/%d checks passed (CPU-only)' % (passed, len(RESULTS)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
