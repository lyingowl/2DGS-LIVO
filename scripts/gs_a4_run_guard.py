#!/usr/bin/env python3
"""GS-A4 run guard: detach the training attempt from the CLI/model connection.

Reuses the existing runner as the child command; this file adds only the
process-lifecycle protection required by plan §16 A4-0:

* ``start`` preflights the attempt (no live guard, no prior optimization
  evidence) and then launches ``supervise`` in a **new session** (setsid) with
  stdout/stderr to a file, so a dropped model connection/CLI cannot kill it.
* ``supervise`` runs the attempt command, and always writes ``state.json`` and
  ``exit.json`` (rc/status/finished/wall) independently of the parent.
* ``status`` is the standalone health/result entry (state, exit, pid liveness,
  terminal checkpoint/iteration evidence, log tail).

It is not a scheduler: one attempt per invocation, no retries.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

GUARD_SCHEMA = 'gs-a4-guard-v1'


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _read(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    tmp.replace(path)


def _pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def optimization_evidence(attempt_root):
    """Return the list of on-disk optimization/commit evidence paths."""
    attempt_root = Path(attempt_root)
    found = []
    if not attempt_root.exists():
        return found
    for pattern in ('**/terminal_checkpoint/*.pth', '**/point_cloud/*.pth',
                    '**/point_cloud/*.ply'):
        found.extend(str(p) for p in attempt_root.glob(pattern))
    for loss in attempt_root.glob('**/model/loss_log.csv'):
        try:
            rows = [ln for ln in loss.read_text().splitlines()[1:] if ln.strip()]
        except Exception:
            rows = []
        if rows:
            found.append('%s (%d rows)' % (loss, len(rows)))
    return sorted(found)


def preflight(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    guard = attempt_root / 'guard'
    state = _read(guard / 'state.json', {}) or {}
    exit_info = _read(guard / 'exit.json', None)
    evidence = optimization_evidence(attempt_root)
    live = (state.get('phase') in ('launched', 'running')
            and _pid_alive(state.get('pid')))
    problems = []
    if live:
        problems.append('guard pid %s is still alive' % state.get('pid'))
    if exit_info and exit_info.get('rc') is not None:
        problems.append('attempt already finished with rc=%s' % exit_info.get('rc'))
    if evidence:
        problems.append('existing optimization/commit evidence: %s'
                        % ', '.join(evidence[:5]))
    return dict(ok=not problems, problems=problems, evidence=evidence,
                live_pid=(state.get('pid') if live else None),
                attempt_root=str(attempt_root))


def start(name, attempt_root, cmd, cwd=None, env_extra=None):
    attempt_root = Path(attempt_root).resolve()
    guard = attempt_root / 'guard'
    guard.mkdir(parents=True, exist_ok=True)
    pre = preflight(attempt_root)
    if not pre['ok']:
        _write(guard / 'refused.json', dict(schema=GUARD_SCHEMA, name=name,
                                            refused_utc=_now(), preflight=pre,
                                            cmd=cmd))
        print(json.dumps(dict(ok=False, refused=True, preflight=pre), indent=2))
        return 3
    log_path = guard / 'supervise.log'
    env = dict(os.environ)
    for key, value in (env_extra or {}).items():
        env[str(key)] = str(value)
    handle = open(log_path, 'ab', buffering=0)
    child = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), 'supervise',
         '--name', name, '--attempt-root', str(attempt_root),
         '--cmd', cmd, '--cwd', str(cwd or Path.cwd())],
        stdout=handle, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        start_new_session=True, close_fds=True, env=env, cwd=str(cwd or Path.cwd()))
    payload = dict(schema=GUARD_SCHEMA, name=name, phase='launched',
                   pid=child.pid, sid=child.pid, cmd=cmd,
                   attempt_root=str(attempt_root), log=str(log_path),
                   launched_utc=_now())
    _write(guard / 'state.json', payload)
    _write(guard / 'launch.json', dict(payload, preflight=pre))
    print(json.dumps(dict(ok=True, name=name, pid=child.pid,
                          state=str(guard / 'state.json'),
                          log=str(log_path)), indent=2))
    return 0


def supervise(name, attempt_root, cmd, cwd):
    attempt_root = Path(attempt_root).resolve()
    guard = attempt_root / 'guard'
    _write(guard / 'state.json', dict(
        schema=GUARD_SCHEMA, name=name, phase='running', pid=os.getpid(),
        sid=os.getsid(0), cmd=cmd, attempt_root=str(attempt_root),
        started_utc=_now()))
    started = time.time()
    rc = None
    error = None
    try:
        proc = subprocess.run(['/bin/bash', '-lc', cmd], cwd=cwd)
        rc = int(proc.returncode)
    except Exception as exc:  # pragma: no cover - defensive
        error = repr(exc)
        rc = -1
    finally:
        payload = dict(schema=GUARD_SCHEMA, name=name, rc=rc,
                       status=('ok' if rc == 0 else 'failed'),
                       finished_utc=_now(),
                       wall_sec=round(time.time() - started, 3),
                       error=error, cmd=cmd,
                       attempt_root=str(attempt_root))
        _write(guard / 'exit.json', payload)
        _write(guard / 'state.json', dict(
            schema=GUARD_SCHEMA, name=name, phase='finished',
            pid=os.getpid(), sid=os.getsid(0), rc=rc,
            finished_utc=payload['finished_utc'], cmd=cmd,
            attempt_root=str(attempt_root)))
    return 0 if rc == 0 else 1


def status(attempt_root, tail=6):
    attempt_root = Path(attempt_root).resolve()
    guard = attempt_root / 'guard'
    state = _read(guard / 'state.json', {}) or {}
    exit_info = _read(guard / 'exit.json', None)
    log = guard / 'supervise.log'
    lines = []
    if log.is_file():
        lines = log.read_text(errors='replace').splitlines()[-tail:]
    payload = dict(schema=GUARD_SCHEMA, attempt_root=str(attempt_root),
                   state=state, exit=exit_info,
                   pid_alive=_pid_alive(state.get('pid')),
                   optimization_evidence=optimization_evidence(attempt_root),
                   log_tail=lines)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('start', 'supervise', 'status', 'preflight'))
    parser.add_argument('--name', default='a4')
    parser.add_argument('--attempt-root', required=True)
    parser.add_argument('--cmd')
    parser.add_argument('--cwd')
    parser.add_argument('--tail', type=int, default=6)
    args = parser.parse_args(argv)
    if args.mode == 'preflight':
        print(json.dumps(preflight(args.attempt_root), indent=2, sort_keys=True))
        return 0
    if args.mode == 'status':
        return status(args.attempt_root, args.tail)
    if not args.cmd:
        raise SystemExit('--cmd is required')
    if args.mode == 'start':
        return start(args.name, args.attempt_root, args.cmd, args.cwd)
    return supervise(args.name, args.attempt_root, args.cmd,
                     args.cwd or str(Path.cwd()))


if __name__ == '__main__':
    raise SystemExit(main())
