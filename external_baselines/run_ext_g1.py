#!/usr/bin/env python3
"""Guarded launcher for the single EXT-G1 scientific attempt.

* Run A: official, uncapped, 30k, seed 1.
* Run B: only if Run A hits a real CUDA OOM; new directory, same 200k
  initial points, cap=400000 net increase.  Run A evidence is never
  overwritten.
* After a successful attempt: render 5k/10k/20k/30k and score fixed40/fit40.

The launcher records a guard before start and refuses to overwrite an existing
unfinished attempt.  It never resumes an OOM model.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from external_baselines import common

VENV = common.EXT_ROOT / 'env' / 'venv' / 'bin' / 'python'
OFFICIAL = common.OFFICIAL_REPO
DATASET = common.DATASET_ROOT
RUN_ROOT = common.RUN_ROOT
LOG_ROOT = common.LOG_ROOT
CAP = 400000
TRAIN_BUDGET_SEC = 2 * 3600
EVAL_BUDGET_SEC = 30 * 60


def utc_now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def write_json(path, payload):
    common.write_json(path, payload)


def read_json(path):
    return common.load_json(path)


def gpu_used_mib():
    try:
        out = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
            text=True, stderr=subprocess.DEVNULL).strip().splitlines()
        return int(max(float(v) for v in out))
    except Exception:
        return None


class GpuMonitor(threading.Thread):
    def __init__(self, interval=1.0):
        super().__init__(daemon=True)
        self.interval = interval
        self.peak = 0
        self.samples = 0
        self.stop_flag = threading.Event()

    def run(self):
        while not self.stop_flag.is_set():
            try:
                out = subprocess.check_output(
                    ['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
                    text=True, stderr=subprocess.DEVNULL).strip().splitlines()
                used = max(int(float(v)) for v in out)
                self.peak = max(self.peak, used)
                self.samples += 1
            except Exception:
                pass
            self.stop_flag.wait(self.interval)

    def stop(self):
        self.stop_flag.set()
        self.join(timeout=5)


def build_train_command(model_dir, log_path, cap=0):
    cmd = [
        str(VENV), '-m', 'external_baselines.train_3dgs',
        '-s', str(DATASET),
        '-m', str(model_dir),
        '--iterations', '30000',
        '--save_iterations', '5000', '10000', '20000',
        '--test_iterations', '1000000000',
        '--data_device', 'cpu',
        '--sh_degree', '3',
        '--disable_viewer',
    ]
    env = os.environ.copy()
    env.update({
        'EXT_G1_OFFICIAL_REPO': str(OFFICIAL),
        'EXT_G1_SEED': '1',
        'EXT_G1_LOG': str(log_path),
        'PYTHONHASHSEED': '1',
        'CUDA_VISIBLE_DEVICES': env.get('CUDA_VISIBLE_DEVICES', '0'),
    })
    if cap:
        env['EXT_G1_DENSIFY_CAP'] = str(cap)
        env['EXT_G1_CAP_LOG'] = str(model_dir.parent / 'cap_events.jsonl')
    return cmd, env


def last_log_iteration(log_path):
    last = None
    if log_path.is_file():
        with open(log_path) as stream:
            for line in stream:
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if 'iteration' in obj:
                    last = obj
    return last


def run_attempt(name, cap=0, timeout=TRAIN_BUDGET_SEC):
    attempt_dir = RUN_ROOT / name
    model_dir = attempt_dir / 'model'
    guard_dir = attempt_dir / 'guard'
    guard_dir.mkdir(parents=True, exist_ok=True)
    launch = guard_dir / 'launch.json'
    if launch.exists():
        state = read_json(launch).get('state')
        raise SystemExit('REFUSING duplicate start: %s exists with state=%r' % (launch, state))

    attempt_dir.mkdir(parents=True, exist_ok=True)
    log_path = model_dir / 'train_log.jsonl'
    stdout_path = attempt_dir / 'train_stdout_stderr.log'
    cap_log = attempt_dir / 'cap_events.jsonl'
    cmd, env = build_train_command(model_dir, log_path, cap)
    record = {
        'schema': 'ext-g1-guard-launch-v1',
        'state': 'starting',
        'attempt': 1 if cap == 0 else 2,
        'name': name,
        'cap': cap,
        'seed': 1,
        'started_utc': utc_now(),
        'command': cmd,
        'cwd': str(common.ROOT),
        'dataset': str(DATASET),
        'model_dir': str(model_dir),
        'env_subset': {k: env[k] for k in (
            'EXT_G1_OFFICIAL_REPO', 'EXT_G1_SEED', 'EXT_G1_LOG', 'PYTHONHASHSEED',
            'CUDA_VISIBLE_DEVICES') if k in env} | (
            {k: env[k] for k in ('EXT_G1_DENSIFY_CAP', 'EXT_G1_CAP_LOG') if k in env}),
    }
    write_json(launch, record)

    monitor = GpuMonitor()
    monitor.start()
    started = time.time()
    with open(stdout_path, 'w') as out_stream:
        proc = subprocess.Popen(cmd, cwd=str(common.ROOT), env=env,
                                stdout=out_stream, stderr=subprocess.STDOUT)
        record['pid'] = proc.pid
        record['state'] = 'running'
        write_json(launch, record)
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.send_signal(signal.SIGTERM)
            try:
                code = proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                code = proc.wait()
            code = 124
    wall = time.time() - started
    monitor.stop()

    text = stdout_path.read_text(errors='replace') if stdout_path.is_file() else ''
    oom = ('CUDA out of memory' in text or 'OutOfMemoryError' in text
           or 'torch.cuda.OutOfMemoryError' in text)
    error_lines = [line for line in text.splitlines()
                   if 'Error' in line or 'error' in line or 'Traceback' in line]
    last = last_log_iteration(log_path)
    exit_record = {
        'schema': 'ext-g1-guard-exit-v1',
        'name': name,
        'exit_code': int(code),
        'wall_sec': wall,
        'peak_gpu_used_mib_monitor': int(monitor.peak),
        'gpu_monitor_samples': int(monitor.samples),
        'last_log_row': last,
        'last_iteration': int(last['iteration']) if last else 0,
        'oom': bool(oom),
        'error_excerpt': '\n'.join(error_lines[-20:]),
        'stdout_stderr': str(stdout_path),
        'finished_utc': utc_now(),
    }
    write_json(guard_dir / 'exit.json', exit_record)
    record.update({
        'state': 'completed' if code == 0 and not oom else 'failed',
        'finished_utc': utc_now(),
        'exit_code': int(code),
        'wall_sec': wall,
        'oom': bool(oom),
    })
    write_json(launch, record)
    return code, exit_record


def run_eval(model_dir):
    eval_root = common.EVAL_ROOT
    eval_root.mkdir(parents=True, exist_ok=True)
    started = time.time()
    render_cmd = [str(VENV), '-m', 'external_baselines.render_3dgs',
                  '--model', str(model_dir), '--eval-root', str(eval_root)]
    score_cmd = [str(VENV), '-m', 'external_baselines.score_renders',
                 '--eval-root', str(eval_root)]
    log1 = LOG_ROOT / 'render.log'
    log2 = LOG_ROOT / 'score.log'
    deadline = started + EVAL_BUDGET_SEC
    with open(log1, 'w') as s1:
        r1 = subprocess.run(render_cmd, cwd=str(common.ROOT), stdout=s1,
                            stderr=subprocess.STDOUT,
                            timeout=max(1.0, deadline - time.time()))
    with open(log2, 'w') as s2:
        r2 = subprocess.run(score_cmd, cwd=str(common.ROOT), stdout=s2,
                            stderr=subprocess.STDOUT,
                            timeout=max(1.0, deadline - time.time()))
    return {
        'render_exit': int(r1.returncode),
        'score_exit': int(r2.returncode),
        'wall_sec': time.time() - started,
        'render_log': str(log1),
        'score_log': str(log2),
    }


def main(argv=None):
    RUN_ROOT.mkdir(parents=True, exist_ok=True)
    LOG_ROOT.mkdir(parents=True, exist_ok=True)
    summary_path = RUN_ROOT / 'run_ext_g1_summary.json'
    summary = {
        'schema': 'ext-g1-run-summary-v1',
        'started_utc': utc_now(),
        'gpu_baseline_used_mib': gpu_used_mib(),
        'attempts': [],
        'cap_policy': 'one 400000 net-increase cap only after real CUDA OOM',
        'seed': 1,
        'iterations': 30000,
        'snapshots': [5000, 10000, 20000, 30000],
    }

    code_a, exit_a = run_attempt('ext_g1_seed1_nocap', cap=0)
    summary['attempts'].append({'name': 'ext_g1_seed1_nocap', 'cap': 0,
                                'exit': exit_a})
    success_dir = None
    if code_a == 0 and not exit_a['oom']:
        success_dir = RUN_ROOT / 'ext_g1_seed1_nocap' / 'model'
        summary['official_nocap_result'] = 'completed'
    else:
        summary['official_nocap_result'] = 'failed'
        if exit_a['oom']:
            # Approved one-time fallback, within the shared 2 h training budget.
            remaining = TRAIN_BUDGET_SEC - float(exit_a.get('wall_sec', 0.0))
            if remaining <= 0:
                summary['resource_limited_result'] = 'not_started_training_budget_exhausted'
            else:
                code_b, exit_b = run_attempt('ext_g1_seed1_cap400k', cap=CAP,
                                             timeout=remaining)
                summary['attempts'].append({'name': 'ext_g1_seed1_cap400k',
                                            'cap': CAP, 'exit': exit_b})
                if code_b == 0:
                    success_dir = RUN_ROOT / 'ext_g1_seed1_cap400k' / 'model'
                    summary['resource_limited_result'] = 'completed'
                else:
                    summary['resource_limited_result'] = 'failed'
        else:
            summary['stopped'] = 'non-OOM failure; no cap fallback and no rerun'

    if success_dir is not None:
        summary['eval'] = run_eval(success_dir)
        summary['selected_model'] = str(success_dir)
        summary['note'] = ('official uncapped run' if code_a == 0
                           else 'resource-limited cap=400000 fallback; not the original default run')
    else:
        summary['eval'] = None
    summary['finished_utc'] = utc_now()
    write_json(summary_path, summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if success_dir is not None else 5


if __name__ == '__main__':
    raise SystemExit(main())
