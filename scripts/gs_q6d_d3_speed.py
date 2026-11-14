#!/usr/bin/env python3
"""GS-Q6-D3: one online production-config speed comparison.

Uses the same S4 publisher/train argv shape and normalized bag index, with
R4 tracing OFF and the reviewed lock-free + exact vectorized dedup ON.  Budget
is the S4 production budget: 140 s source, ready+160 s, hard 170 s, margin
0.5 s.

The old 60 s probe is not reused.  This entry adds only:

* an explicit publisher ready timeout (startup, not training budget);
* CPU preflight of the R4-off wiring, priority flag, stop gate and the
  ``R3Probe.ready_monotonic_ns`` attribute path;
* a 1 Hz read-only GPU memory monitor outside the training loop.

No per-step CUDA synchronisation is added and R4 event taps are not restored.
"""
import argparse
import csv
import json
import math
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_s4_probe as probe  # noqa: E402
import tm_budget_runner as base  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_n5_runner as n5  # noqa: E402

TARGET_SEC = 140.0
BUDGET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
STOP_MARGIN_SEC = 0.5
READY_TIMEOUT_SEC = 120.0
SUBSCRIBER_TIMEOUT_SEC = 60.0
RUN_ID = 'ctl_s0'
PACKAGE = ROOT / 'output/s6/gs_quality_speed_d/d3'
S4_EFFECTIVE_ITER_S = 14.6805039773


def _utc_now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _sha256_file(path):
    import hashlib
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _flag_value(argv, flag):
    if flag not in argv:
        return None
    return argv[argv.index(flag) + 1]


def _append_flag(argv, flag, value):
    argv = list(argv)
    if flag in argv:
        argv[argv.index(flag) + 1] = str(value)
    else:
        argv += [flag, str(value)]
    return argv


def _prepare_with_timeout(attempt_root):
    """Materialize the S4-shaped attempt, then add startup timeouts."""
    probe.TARGET_SEC = TARGET_SEC
    probe.BUDGET_SEC = BUDGET_SEC
    probe.HARD_LIMIT_SEC = HARD_LIMIT_SEC
    probe.STOP_MARGIN_SEC = STOP_MARGIN_SEC
    report = probe._materialize(Path(attempt_root))
    commands = _read(Path(attempt_root) / 'commands.json')
    publisher = list(commands['publisher'][RUN_ID])
    publisher = _append_flag(publisher, '--ready-timeout', '%.1f' % READY_TIMEOUT_SEC)
    publisher = _append_flag(publisher, '--subscriber-timeout', '%.1f' % SUBSCRIBER_TIMEOUT_SEC)
    commands['publisher'][RUN_ID] = publisher
    commands['d3'] = dict(
        target_progress_sec=TARGET_SEC, deadline_offset_sec=BUDGET_SEC,
        hard_limit_sec=HARD_LIMIT_SEC, stop_margin_sec=STOP_MARGIN_SEC,
        ready_timeout_sec=READY_TIMEOUT_SEC,
        subscriber_timeout_sec=SUBSCRIBER_TIMEOUT_SEC,
        r4=False, lockfree_dedup=True, use_exact_vectorized_dedup=True,
    )
    _write(Path(attempt_root) / 'commands.json', commands)
    report['commands'] = commands
    report['d3'] = commands['d3']
    _write(Path(attempt_root) / 'prepare.json', report)
    lines = ['# publisher', ' '.join(publisher), '', '# train', ' '.join(commands['train'][RUN_ID]), '']
    (Path(attempt_root) / 'actual_commands.txt').write_text('\n'.join(lines))
    return report, commands


def _cpu_checks(attempt_root, report, commands):
    attempt_root = Path(attempt_root)
    checks = []
    plan = _read(Path(report['release_plan']))
    r3 = _read(Path(report['r3_manifest']))
    cfg = _read(Path(report['config']))
    pub = commands['publisher'][RUN_ID]
    train = commands['train'][RUN_ID]
    for field, actual, expected in (
            ('release_plan.target_progress_sec', plan.get('target_progress_sec'), TARGET_SEC),
            ('release_plan.deadline_offset_sec', plan.get('deadline_offset_sec'), BUDGET_SEC),
            ('release_plan.hard_limit_sec', plan.get('hard_limit_sec'), HARD_LIMIT_SEC),
            ('r3.target_progress_sec', r3.get('target_progress_sec'), TARGET_SEC),
            ('r3.wall_budget_sec', r3.get('wall_budget_sec'), BUDGET_SEC),
            ('r3.deadline_offset_sec', r3.get('deadline_offset_sec'), BUDGET_SEC)):
        ok = abs(float(actual) - float(expected)) <= 1e-9
        checks.append(dict(field=field, actual=actual, expected=expected, ok=ok))
        if not ok:
            raise SystemExit('budget mismatch %s: %r != %r' % (field, actual, expected))
    argv_checks = dict(
        no_r4_tracing='--tmr_r4_dir' not in train,
        lockfree_dedup='--lockfree_dedup' in train,
        no_loop_dedup='--loop_dedup' not in train,
        no_epoch_dedup='--use_epoch_dedup' not in train,
        exact_dedup_config=cfg.get('use_exact_vectorized_dedup') is True,
        lockfree_config=cfg.get('lockfree_dedup') is True,
        stop_gate='--tmr_stop_gate' in train,
        stop_gate_r3_only='--tmr_stop_gate_r3_only' in train,
        submit_ledger='--tmr_submit_ledger' in train,
        margin=_flag_value(train, '--tmr_stop_margin_sec') == '0.500000000',
        priority=_flag_value(train, '--provider_new_frame_priority_n') == '1',
        priority_without_r4='--tmr_provider_priority_without_r4' in train,
        bag_index_normalized=(
            _flag_value(train, '--pair_live_bag_index') == str(
                ROOT / 'output/s6/tmr_preflight/kf_submit_pilot/inputs/bag_index_normalized.json')),
        ready_timeout=_flag_value(pub, '--ready-timeout') == '%.1f' % READY_TIMEOUT_SEC,
        subscriber_timeout=_flag_value(pub, '--subscriber-timeout') == '%.1f' % SUBSCRIBER_TIMEOUT_SEC,
        target=_flag_value(pub, '--target-progress') == '140.0',
        hard=_flag_value(pub, '--hard-limit') == '170.0',
        deadline=_flag_value(pub, '--deadline-offset-sec') == '160.0',
    )
    for key, value in argv_checks.items():
        checks.append(dict(field='argv.' + key, actual=bool(value), expected=True, ok=bool(value)))
        if not value:
            raise SystemExit('startup assertion failed: %s' % key)

    # Exercise the exact attribute path that failed in the old probe.
    r3_check = dict(skipped=False)
    try:
        from utils.tmr_boundary import R3Probe
        from utils.stop_gate import StopGate
        check_dir = attempt_root / 'cpu_check' / ('r3probe_%d' % int(time.time()))
        check_dir.mkdir(parents=True, exist_ok=True)
        class _Dummy:
            pass
        dummy = _Dummy()
        r3_cfg = dict(r3)
        r3_probe = R3Probe(str(check_dir), r3_cfg, dummy, threading.RLock(),
                           None, None, [0])
        had_attr = hasattr(r3_probe, 'ready_monotonic_ns')
        ready_ns = 10 ** 15
        r3_probe.bind_common_deadline(
            ready_ns, first_remaining_progress_sec=0.13, target_progress_sec=TARGET_SEC,
            rate=1.0, hard_limit_sec=HARD_LIMIT_SEC,
            release_plan=plan, deadline_offset_sec=BUDGET_SEC)
        has_attr = hasattr(r3_probe, 'ready_monotonic_ns')
        gate = StopGate(enabled=True, margin_ns=int(STOP_MARGIN_SEC * 1e9),
                        directory=str(check_dir / 'stop_gate'))
        gate.bind(r3_probe.ready_monotonic_ns, r3_probe.common_deadline_ns)
        r3_check = dict(
            skipped=False, had_attribute_before_bind=had_attr,
            ready_monotonic_ns=int(r3_probe.ready_monotonic_ns),
            common_deadline_ns=int(r3_probe.common_deadline_ns),
            deadline_offset_ns=int(r3_probe.common_deadline_ns - ready_ns),
            stop_gate_bound=bool(gate.bound),
            ok=bool(has_attr and r3_probe.ready_monotonic_ns == ready_ns
                    and r3_probe.common_deadline_ns - ready_ns == int(BUDGET_SEC * 1e9)
                    and gate.bound),
        )
        try:
            r3_probe.close()
        except Exception:
            pass
    except Exception as exc:
        r3_check = dict(skipped=False, ok=False,
                        error='%s: %s' % (type(exc).__name__, exc))
    checks.append(dict(field='r3probe_ready_attribute', actual=r3_check,
                       expected='bind sets ready_monotonic_ns and stop gate binds',
                       ok=bool(r3_check.get('ok'))))
    if not r3_check.get('ok'):
        raise SystemExit('R3Probe/stop-gate CPU check failed: %r' % r3_check)

    payload = dict(schema='gs-q6d-d3-cpu-check-v1', generated_utc=_utc_now(),
                   checks=checks, r3_probe=r3_check, ok=all(c['ok'] for c in checks))
    _write(attempt_root / 'cpu_check.json', payload)
    return payload


def prepare(attempt_root):
    attempt_root = Path(attempt_root)
    attempt_root.mkdir(parents=True, exist_ok=True)
    report, commands = _prepare_with_timeout(attempt_root)
    checks = _cpu_checks(attempt_root, report, commands)
    return dict(report=report, commands=commands, checks=checks)


class MemoryMonitor:
    def __init__(self, path):
        self.path = Path(path)
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._stream = open(self.path, 'w', newline='')
        self._writer = csv.writer(self._stream)
        self._writer.writerow(['wall_utc', 'monotonic_ns', 'memory_used_mb', 'utilization_gpu'])
        self._stream.flush()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        try:
            import pynvml
            pynvml.nvmlInit()
            handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        except Exception:
            pynvml = None
            handle = None
        while not self.stop_event.is_set():
            try:
                if handle is not None:
                    mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
                    util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                    self._writer.writerow([_utc_now(), time.monotonic_ns(),
                                           round(mem.used / 1e6, 3), int(util.gpu)])
                    self._stream.flush()
                else:
                    out = subprocess.check_output(
                        ['nvidia-smi', '--query-gpu=memory.used,utilization.gpu',
                         '--format=csv,noheader,nounits'], text=True).strip()
                    mem, util = [x.strip() for x in out.split(',')[:2]]
                    self._writer.writerow([_utc_now(), time.monotonic_ns(), mem, util])
                    self._stream.flush()
            except Exception:
                pass
            self.stop_event.wait(1.0)
        try:
            if pynvml is not None:
                pynvml.nvmlShutdown()
        except Exception:
            pass

    def stop(self):
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join(timeout=5.0)
        try:
            self._stream.close()
        except Exception:
            pass


def _supervise(publisher, train, grace_sec=10.0, poll_interval=0.05):
    polls = 0
    train_exit_ns = None
    while True:
        polls += 1
        pub_rc = publisher.poll()
        trn_rc = train.poll()
        if pub_rc is not None and pub_rc != 0:
            base._stop(train)
            return dict(publisher_rc=pub_rc, train_rc=train.returncode,
                        status='publisher_failed', polls=polls,
                        train_exit_monotonic_ns=train_exit_ns)
        if trn_rc is not None:
            if train_exit_ns is None:
                train_exit_ns = time.monotonic_ns()
            if trn_rc != 0:
                base._stop(publisher)
                return dict(publisher_rc=publisher.returncode, train_rc=trn_rc,
                            status='train_failed', polls=polls,
                            train_exit_monotonic_ns=train_exit_ns)
            if pub_rc == 0:
                return dict(publisher_rc=0, train_rc=0, status='ok', polls=polls,
                            train_exit_monotonic_ns=train_exit_ns)
            if (time.monotonic_ns() - train_exit_ns) / 1e9 >= float(grace_sec):
                base._stop(publisher)
                return dict(publisher_rc=publisher.returncode, train_rc=0,
                            status='publisher_incomplete', polls=polls,
                            grace_sec=float(grace_sec),
                            train_exit_monotonic_ns=train_exit_ns)
        time.sleep(poll_interval)


def run(attempt_root):
    attempt_root = Path(attempt_root)
    if (attempt_root / 'run_result.json').exists():
        raise SystemExit('refusing to rerun: %s/run_result.json exists' % attempt_root)
    import torch
    if not torch.cuda.is_available():
        raise SystemExit('CUDA is not available at D3 entry')
    prepared = prepare(attempt_root)
    commands = prepared['commands']
    expected_total = int(prepared['report']['input_window']['expected_published_total'])
    env = dict(
        schema='gs-q6d-d3-environment-v1', generated_utc=_utc_now(),
        user=subprocess.check_output(['whoami'], text=True).strip(),
        uid=os.getuid(), cwd=os.getcwd(),
        ros_master_uri=os.environ.get('ROS_MASTER_URI'),
        cuda=dict(available=bool(torch.cuda.is_available()),
                  name=torch.cuda.get_device_name(0),
                  version=torch.version.cuda),
        budget=dict(target_progress_sec=TARGET_SEC, deadline_offset_sec=BUDGET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC, stop_margin_sec=STOP_MARGIN_SEC),
        command_file=str(attempt_root / 'actual_commands.txt'),
        prepare_json=str(attempt_root / 'prepare.json'),
    )
    _write(attempt_root / 'environment.json', env)
    with open(attempt_root / 'execution.log', 'a') as log:
        log.write('%s START\n' % _utc_now())
        log.write((attempt_root / 'actual_commands.txt').read_text())
    monitor = MemoryMonitor(attempt_root / 'gpu_monitor.csv')
    monitor.start()
    master = runner._start_task_master(attempt_root)
    result = dict(schema='gs-q6d-d3-run-v1', execute=True,
                  attempt_root=str(attempt_root), started_utc=_utc_now(),
                  d3=commands['d3'], no_retry=True)
    try:
        publisher = probe._launch(commands['publisher'][RUN_ID],
                                  attempt_root / 'publisher.log')
        train = probe._launch(commands['train'][RUN_ID], attempt_root / 'train.log')
        outcome = _supervise(publisher, train)
        handshake = base.handshake_report_status(
            commands['paths'][RUN_ID], expected_total)
        result.update(outcome)
        result['handshake'] = handshake
        result['finished_utc'] = _utc_now()
        if result.get('status') == 'ok' and not handshake.get('ok'):
            result['status'] = 'handshake_invalid'
    finally:
        master.stop()
        monitor.stop()
        with open(attempt_root / 'execution.log', 'a') as log:
            log.write('%s END status=%s\n' % (_utc_now(), result.get('status')))
    _write(attempt_root / 'run_result.json', result)
    return result


def _load_csv(path):
    if not Path(path).is_file():
        return []
    return list(csv.DictReader(open(path)))



def _window_steps(model_root, release_plan_path):
    manifest = _read(Path(model_root) / 'tmr_r3' / 'manifest.json')
    deadline_ns = int(manifest['common_deadline_monotonic_ns'])
    ready_ns = manifest.get('ready_monotonic_ns')
    if ready_ns is None:
        terminal = manifest.get('terminal') or {}
        gate = terminal.get('stop_gate') or {}
        ready_ns = gate.get('ready_ns') if isinstance(gate, dict) else None
    if ready_ns is None:
        plan = _read(release_plan_path)
        ready_ns = deadline_ns - int(round(float(plan['deadline_offset_sec']) * 1e9))
    start_ns = int(ready_ns) + 5 * 10 ** 9
    events = [json.loads(line) for line in open(Path(model_root) / 'tmr_r3' / 'events.jsonl')]
    rows = [e for e in events if e.get('event') == 'optimizer_completed'
            and start_ns <= int(e['completion_monotonic_ns']) < deadline_ns]
    if not rows:
        return 0, -1
    return int(rows[0]['iteration']), int(rows[-1]['iteration'])


def _stage_means(model_root, release_plan_path, lo, hi):
    rows = [r for r in _load_csv(Path(model_root) / 'loss_log.csv')
            if lo <= int(r['iteration']) <= hi and r.get('skipped') == '0']
    stages = ['iter_total_sec', 'data_wait_sec', 'render_loss_sec', 'backward_sec',
              'densify_merge_sec', 'optimizer_step_sec', 'dynamic_prune_sec']
    out = {}
    for stage in stages:
        vals = [float(r[stage]) for r in rows if r.get(stage) not in ('', None)]
        out[stage] = dict(n=len(vals),
                          mean=statistics.mean(vals) if vals else None,
                          median=statistics.median(vals) if vals else None)
    return out

def analyze(attempt_root):
    attempt_root = Path(attempt_root)
    run_result = _read(attempt_root / 'run_result.json')
    commands = _read(attempt_root / 'commands.json')
    paths = commands['paths'][RUN_ID]
    model = Path(paths['model_dir'])
    r3_dir = model / 'tmr_r3'
    manifest = _read(r3_dir / 'manifest.json')
    events = [json.loads(line) for line in open(r3_dir / 'events.jsonl')]
    release_plan = _read(Path(paths['release_plan']))
    origin_sec = float(release_plan.get('publication_origin_sec',
                                       release_plan.get('origin_sec')))
    deadline_ns = int(manifest['common_deadline_monotonic_ns'])
    hard_ns = int(manifest['hard_limit_monotonic_ns'])
    ready_ns = manifest.get('ready_monotonic_ns')
    if ready_ns is None:
        terminal = manifest.get('terminal') or {}
        stop_gate = terminal.get('stop_gate') or {}
        ready_ns = stop_gate.get('ready_ns')
    if ready_ns is None:
        ready_ns = deadline_ns - int(round(
            float(release_plan['deadline_offset_sec']) * 1e9))
    ready_ns = int(ready_ns)
    train_exit_ns = run_result.get('train_exit_monotonic_ns')
    if train_exit_ns is None:
        train_exit_ns = deadline_ns
    w_start_ns = ready_ns + 5 * 10 ** 9
    w_end_ns = min(deadline_ns, int(train_exit_ns))
    w_sec = max(0.0, (w_end_ns - w_start_ns) / 1e9)

    completions = [e for e in events if e.get('event') == 'optimizer_completed']
    in_w = [e for e in completions
            if w_start_ns <= int(e['completion_monotonic_ns']) < w_end_ns]
    unique_steps = []
    changed_or_topology = 0
    previous_epoch = None
    for event in completions:
        epoch = event.get('map_epoch')
        in_window = w_start_ns <= int(event['completion_monotonic_ns']) < w_end_ns
        if in_window and previous_epoch is not None and epoch != previous_epoch:
            changed_or_topology += 1
        previous_epoch = epoch
        if in_window and event.get('step_index') is not None:
            unique_steps.append(event['step_index'])
    unique_steps = list(dict.fromkeys(unique_steps))

    fps_rows = _load_csv(model / 'fps_log.csv')
    loop = None
    if len(fps_rows) >= 2:
        first, last = fps_rows[0], fps_rows[-1]
        dt = float(last['wall_time']) - float(first['wall_time'])
        dn = int(last['n_iters_total']) - int(first['n_iters_total'])
        loop = dict(first_wall_time=float(first['wall_time']),
                    last_wall_time=float(last['wall_time']),
                    elapsed_sec=dt, iterations=dn,
                    loop_iter_s=(dn / dt if dt > 0 else None),
                    last_reported_fps=float(last['fps']),
                    last_iter_ms_mean=float(last['iter_ms_mean']),
                    last_points=int(last['points']))
    loss_rows = _load_csv(model / 'loss_log.csv')
    loss_values = [float(r['loss']) for r in loss_rows if r.get('loss') not in ('', None)]
    finite_loss = [v for v in loss_values if math.isfinite(v)]
    loss_check = dict(n_rows=len(loss_values), n_finite=len(finite_loss),
                      all_finite=(len(finite_loss) == len(loss_values)),
                      min=min(finite_loss) if finite_loss else None,
                      max=max(finite_loss) if finite_loss else None,
                      nonfinite=len(loss_values) - len(finite_loss))

    def _watermark(path, event_name=None, key='header_ts'):
        rows = [json.loads(line) for line in open(path)]
        if event_name is not None:
            rows = [r for r in rows if r.get('event') == event_name]
        vals = [float(r[key]) for r in rows if r.get(key) is not None]
        return dict(n=len(vals), max_source_progress_sec=(max(vals) - origin_sec) if vals else None)

    identity = model / 'frame_identity_probe.jsonl'
    lifecycle_events = model / 'frame_lifecycle_events.csv'
    watermarks = dict(
        origin_sec=origin_sec,
        accepted_identity_frames=_watermark(identity, 'frame'),
        identity_dropped=_watermark(identity, 'drop'),
    )
    pair_summary_path = model.parent / 'pair_live.jsonl.summary.json'
    if pair_summary_path.is_file():
        pair = _read(pair_summary_path)
        watermarks['pair_live'] = dict(
            received_rgb=pair.get('received_rgb'),
            received_odom=pair.get('received_odom'),
            pairs=pair.get('pairs'),
            accepted=pair.get('decision_accepted'),
            rejected=pair.get('decision_rejected'),
            flushed=pair.get('decision_flushed'),
            source='pair_live.jsonl.summary.json')
    lc_rows = _load_csv(lifecycle_events)
    for name in ('entry', 'selected', 'optimized', 'exit'):
        vals = [float(r['header_ts']) for r in lc_rows if r.get('event') == name]
        watermarks['lifecycle_' + name] = dict(
            n=len(vals), max_source_progress_sec=(max(vals) - origin_sec) if vals else None)
    life = _load_csv(model / 'frame_lifecycle.csv')
    n_updates = sum(int(r['n_updates']) for r in life) if life else 0
    watermarks['lifecycle_final'] = dict(
        n_frames=len(life), total_n_updates=n_updates,
        train_frames=sum(1 for r in life if r.get('split') == 'train'))

    monitor = _load_csv(attempt_root / 'gpu_monitor.csv')
    mem = [float(r['memory_used_mb']) for r in monitor
           if r.get('memory_used_mb') not in ('', None)]
    util = [float(r['utilization_gpu']) for r in monitor
            if r.get('utilization_gpu') not in ('', None)]
    gpu = dict(samples=len(mem),
               memory_used_mb_max=max(mem) if mem else None,
               memory_used_mb_mean=statistics.mean(mem) if mem else None,
               utilization_max=max(util) if util else None,
               utilization_mean=statistics.mean(util) if util else None,
               source='1 Hz pynvml device-wide external sample',
               note='not an in-process peak; not directly comparable to D2 PyTorch max_memory_allocated')

    stage_compare = None
    s4_root = ROOT / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0'
    if (s4_root / 'model/loss_log.csv').is_file():
        d3_lo, d3_hi = _window_steps(model, Path(paths['release_plan']))
        s4_lo, s4_hi = _window_steps(
            s4_root / 'model', s4_root / 'release_plan.json')
        d3_stages = _stage_means(model, Path(paths['release_plan']), d3_lo, d3_hi)
        s4_stages = _stage_means(s4_root / 'model', s4_root / 'release_plan.json',
                                 s4_lo, s4_hi)
        stage_rows = []
        for stage in d3_stages:
            d3v, s4v = d3_stages[stage], s4_stages[stage]
            stage_rows.append(dict(
                stage=stage, d3_n=d3v['n'], d3_mean=d3v['mean'], d3_median=d3v['median'],
                s4_n=s4v['n'], s4_mean=s4v['mean'], s4_median=s4v['median'],
                delta_mean=(None if d3v['mean'] is None or s4v['mean'] is None
                            else d3v['mean'] - s4v['mean'])))
        stage_compare = dict(d3_iteration_window=[d3_lo, d3_hi],
                             s4_iteration_window=[s4_lo, s4_hi],
                             rows=stage_rows)
        out_stage = attempt_root / 'analysis'
        out_stage.mkdir(exist_ok=True)
        with open(out_stage / 'stage_compare.csv', 'w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(stage_rows[0].keys()))
            writer.writeheader()
            writer.writerows(stage_rows)

    cfg = _read(model / 'slam_cfg.json')
    actual = dict(
        lockfree_dedup=cfg.get('lockfree_dedup'),
        use_exact_vectorized_dedup=cfg.get('use_exact_vectorized_dedup'),
        use_vectorized_dedup=cfg.get('use_vectorized_dedup'),
        tmr_r4_dir=cfg.get('tmr_r4_dir'),
        provider_new_frame_priority_n=cfg.get('provider_new_frame_priority_n'),
        opacity_reset_value=cfg.get('opacity_reset_value'),
        size_prune_from_iter=cfg.get('size_prune_from_iter'),
        window_size=cfg.get('window_size'),
        tmr_stop_gate=cfg.get('tmr_stop_gate'),
        tmr_stop_gate_r3_only=cfg.get('tmr_stop_gate_r3_only'),
        tmr_stop_margin_sec=cfg.get('tmr_stop_margin_sec'),
        pair_live_bag_index=cfg.get('pair_live_bag_index'),
    )

    proxy_iter_s = (len(unique_steps) / w_sec) if w_sec > 0 else None
    completion_iter_s = (len(in_w) / w_sec) if w_sec > 0 else None
    summary = dict(
        schema='gs-q6d-d3-analysis-v1', generated_utc=_utc_now(),
        run_status=run_result.get('status'),
        publisher_rc=run_result.get('publisher_rc'),
        train_rc=run_result.get('train_rc'),
        handshake=run_result.get('handshake'),
        ready_ns=ready_ns, deadline_ns=deadline_ns, hard_limit_ns=hard_ns,
        train_exit_ns=int(train_exit_ns),
        window=dict(start_ns=w_start_ns, end_ns=w_end_ns, seconds=w_sec,
                    definition='ready+5s to min(common_deadline, train_exit); no R4 measurement_stop'),
        counts=dict(optimizer_completed_total=len(completions),
                    optimizer_completed_in_window=len(in_w),
                    unique_step_in_window=len(unique_steps),
                    changed_or_topology_in_window=changed_or_topology),
        throughput=dict(
            s4_effective_iter_s=S4_EFFECTIVE_ITER_S,
            r3_unique_step_proxy_iter_s=proxy_iter_s,
            r3_completed_proxy_iter_s=completion_iter_s,
            delta_vs_s4=(None if proxy_iter_s is None else proxy_iter_s - S4_EFFECTIVE_ITER_S),
            ratio_vs_s4=(None if proxy_iter_s is None or S4_EFFECTIVE_ITER_S == 0 else proxy_iter_s / S4_EFFECTIVE_ITER_S),
            loop=loop,
            evidence=(
                'R3 optimizer_completed events are emitted after the existing post-step '
                'torch.cuda.synchronize; unique step_index is counted in W. R4 is off, so '
                'the S4 effective-gradient check and per-step finite-loss flag are NOT '
                'reproduced. This proxy must not be called S4-equivalent effective iter/s.'
            ),
        ),
        loss_check=loss_check,
        stage_compare=stage_compare,
        watermarks=watermarks,
        gpu=gpu,
        actual_parameters=actual,
        argv=dict(publisher=commands['publisher'][RUN_ID],
                  train=commands['train'][RUN_ID]),
        limitations=[
            'R4 tracing and its effective-gradient completion receipt are off; throughput is a proxy plus loop-vs-loop, not S4-equivalent effective iter/s',
            'R4-off and lockfree change; exact dedup was already ON in S4; priority fallback N=1 lifetime cap is active; this run identifies only the production-config combination, not a single factor',
            'R3 per-event, stop gate, lifecycle, pair_live and submit ledger remain; this is an instrumented production-config run, not an uninstrumented ceiling',
            'no R4 NVML ledger; GPU memory is a 1 Hz device-wide external sample, not an in-process peak',
        ],
    )
    out = attempt_root / 'analysis'
    out.mkdir(exist_ok=True)
    _write(out / 'summary.json', summary)
    with open(out / 'events_window.csv', 'w', newline='') as stream:
        fields = ['event_seq', 'completion_monotonic_ns', 'in_window', 'step_index',
                  'iteration', 'frame_uid', 'map_epoch', 'completion_evidence']
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for e in completions:
            writer.writerow(dict(event_seq=e.get('event_seq'),
                                 completion_monotonic_ns=e.get('completion_monotonic_ns'),
                                 in_window=w_start_ns <= int(e['completion_monotonic_ns']) < w_end_ns,
                                 step_index=e.get('step_index'), iteration=e.get('iteration'),
                                 frame_uid=e.get('frame_uid'), map_epoch=e.get('map_epoch'),
                                 completion_evidence=e.get('completion_evidence')))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run', 'analyze', 'all'))
    parser.add_argument('--attempt-root', default='')
    args = parser.parse_args(argv)
    if args.attempt_root:
        attempt_root = Path(args.attempt_root).resolve()
    else:
        attempt_root = PACKAGE / ('attempt_' + time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()))
    if args.mode == 'prepare':
        result = prepare(attempt_root)
        print(json.dumps(result['checks'], indent=2, sort_keys=True))
        return 0
    if args.mode == 'run':
        result = run(attempt_root)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result.get('status') == 'ok' else 1
    if args.mode == 'analyze':
        result = analyze(attempt_root)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    result = run(attempt_root)
    analysis = analyze(attempt_root)
    print(json.dumps(dict(run=result, analysis=analysis), indent=2, sort_keys=True))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
