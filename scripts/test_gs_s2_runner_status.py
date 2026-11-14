#!/usr/bin/env python3
"""GS-S2 CPU check for the offline-subset runner status adaptation.

Read-only on the original attempt.  Negative cases copy the real attempt into a
temporary directory and mutate only that copy (SQL row deletion, file removal,
JSON field change); no original DB/JSON/checkpoint is touched.

Run:
  CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
      scripts/test_gs_s2_runner_status.py
"""
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_q1_online_quality_complete as entry  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_n5_runner as n5  # noqa: E402

PASSED = []


def check(name):
    PASSED.append(name)
    print('GS-S2 RUNNER CHECK PASS: %s' % name)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def find_attempt():
    attempts = sorted((ROOT / 'output/s6/gs_service_s2/package/attempts').glob(
        'attempt_*'))
    if len(attempts) != 1:
        raise AssertionError('expected exactly one S2 attempt, got %s'
                             % [p.name for p in attempts])
    return attempts[0]


def original_hashes(attempt):
    files = [attempt / 'ctl_s0/r4/events.sqlite3',
             attempt / 'ctl_s0/model/tmr_r3/terminal/manifest.json',
             attempt / 'ctl_s0/model/tmr_r3/events.jsonl',
             ROOT / 'output/s6/gs_service_s2/logs/run.exit']
    files += sorted((attempt).glob('run_result*.json'))
    return {str(path): sha256(path) for path in files}


def main():
    attempt = find_attempt()
    run_dir = attempt / 'ctl_s0'
    state = n5._arm_side('ctl_s0', attempt)
    terminal = state['terminal']
    assert terminal['ok'] is True, terminal['reasons']
    before = original_hashes(attempt)

    task_off = dict(provider_priority_n=1, publish_dynamic_voxels=False,
                    inrun_terminal_eval=False)
    with entry._task_arm_config(task_off):
        assert runner._fixed40_side is entry._offline_subset_fixed40_side
        result = runner._fixed40_side(run_dir, terminal)
    assert result['ok'] is True, result['reasons']
    assert result['mode'] == 'offline_subset_no_inrun_eval'
    assert result['checks']['run_end_present'] is True
    assert result['checks']['checkpoint_iteration_matches_terminal'] is True
    assert result['checks']['map_epoch_matches_r3_terminal'] is True
    assert result['details']['terminal_iteration'] == 500
    assert result['details']['terminal_map_epoch'] == 1302
    check('real attempt: run_end + checkpoint iteration + terminal/R3 map_epoch ok')

    original_fixed40 = runner._fixed40_side
    with entry._task_arm_config(dict(task_off, inrun_terminal_eval=True)):
        assert runner._fixed40_side is original_fixed40
    # The default/ON branch is the original function (not the S2 adapter).
    assert runner._fixed40_side is original_fixed40
    assert runner._fixed40_side.__name__ == '_fixed40_side'
    default = runner._fixed40_side(run_dir, terminal)
    assert default['ok'] is False and 'missing_terminal_fixed40_manifest' in default['reasons']
    check('default/ON branch keeps the original fixed-40 rule')

    with tempfile.TemporaryDirectory(prefix='gs_s2_status_', dir='/tmp/opencode') as tmp:
        tmp = Path(tmp)
        copy = tmp / 'attempt'
        shutil.copytree(attempt, copy, symlinks=False)
        copy_run = copy / 'ctl_s0'

        def run_status():
            with entry._task_arm_config(task_off):
                return runner._fixed40_side(copy_run, terminal)

        con = sqlite3.connect(str(copy_run / 'r4/events.sqlite3'))
        con.execute("DELETE FROM events WHERE stage='run_end'")
        con.commit()
        con.close()
        bad = run_status()
        assert bad['ok'] is False and 'run_end_present' in bad['reasons'], bad
        check('temporary copy without run_end fails closed')

        shutil.rmtree(copy_run / 'terminal_checkpoint')
        bad = run_status()
        assert bad['ok'] is False and 'checkpoint_present' in bad['reasons'], bad
        check('temporary copy without checkpoint fails closed')

        # Restore only the temporary copy from a fresh real copy for JSON edits.
        shutil.rmtree(copy)
        shutil.copytree(attempt, copy, symlinks=False)
        manifest_path = copy_run / 'model/tmr_r3/terminal/manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['iteration'] = int(manifest['iteration']) + 1
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        bad = run_status()
        assert bad['ok'] is False and (
            'checkpoint_iteration_matches_terminal' in bad['reasons']
            or 'r3_terminal_iteration_matches_terminal' in bad['reasons']), bad
        check('temporary copy with conflicting checkpoint/terminal iteration fails')

        shutil.rmtree(copy)
        shutil.copytree(attempt, copy, symlinks=False)
        manifest_path = copy_run / 'model/tmr_r3/terminal/manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['map_epoch'] = int(manifest['map_epoch']) + 1
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        bad = run_status()
        assert bad['ok'] is False and 'map_epoch_matches_r3_terminal' in bad['reasons'], bad
        check('temporary copy with conflicting terminal/R3 map_epoch fails')

    after = original_hashes(attempt)
    assert before == after, 'original attempt bytes changed during the check'
    check('original attempt DB/JSON/checkpoint/run_result hashes unchanged')
    print('GS-S2 RUNNER CHECKS PASSED: %d' % len(PASSED))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
