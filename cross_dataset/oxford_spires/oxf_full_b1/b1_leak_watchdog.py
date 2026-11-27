#!/usr/bin/env python3
"""OXF-FULL-B1-R1 real-time runtime leak watchdog and immediate-stop wrapper.

Runs inside the single oxford_guard.py private process group as the direct
parent of train_slam.py (pure CPU, zero CUDA imports). Continuously polls the
real-time streaming logs written during training:
  * frame_identity_probe.jsonl (line-buffered per admitted frame)
  * r4/events.sqlite3 (per-event WAL commits: rgb_replayed, accept_test,
    accept_train, selected, optimizer_step_verified, optimizer_completed,
    cloud_sampled, cloud_outcome)
  * model/frame_lifecycle_events.csv
  * model/gs_a5_observations.csv
  * model/gs_a6_observations.csv

If ANY held-out (in23/out105) or unknown/non-train identity leaks into camera
admission, observation caches, optimization, or active cloud ingestion, this
watchdog writes LEAK_STOP_ABORT.json, immediately terminates train_slam.py
(SIGTERM -> 0.5s -> SIGKILL), and exits with code 86 so post-training
evaluation is blocked.
"""
import argparse
import bisect
import csv
import json
import math
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

CAM0_UID_RE = re.compile(r'^cam0:\d+\.\d{9}$')
HELD_TS_TOL_SEC = 1e-6
CLOUD_IGNORED_OUTCOMES = {
    'tiny', 'empty', 'extend_disabled', 'loss_gate_skip', 'dropped_full',
}


def _atomic_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f'.tmp.{os.getpid()}')
    with open(tmp, 'w') as fh:
        json.dump(payload, fh, indent=2, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


class SplitChecker:
    def __init__(self, split_manifest_path: str):
        data = json.loads(Path(split_manifest_path).read_text())
        self.in_set = {str(u) for u in data.get('in', [])}
        self.out_set = {str(u) for u in data.get('out', [])}
        self.heldout = self.in_set | self.out_set
        ts_list = []
        for uid in self.heldout:
            if ':' in uid:
                ts_list.append(float(uid.split(':', 1)[1]))
        self.heldout_ts = sorted(ts_list)

    def classify(self, uid):
        if not uid or not isinstance(uid, str):
            return 'unknown'
        if not CAM0_UID_RE.match(uid):
            return 'unknown'
        if uid in self.heldout:
            return 'test'
        return 'train'

    def matches_heldout_ts(self, ts_val) -> bool:
        if ts_val is None:
            return False
        try:
            t = float(ts_val)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(t) or not self.heldout_ts:
            return False
        i = bisect.bisect_left(self.heldout_ts, t)
        if i < len(self.heldout_ts) and abs(self.heldout_ts[i] - t) <= HELD_TS_TOL_SEC:
            return True
        if i > 0 and abs(self.heldout_ts[i - 1] - t) <= HELD_TS_TOL_SEC:
            return True
        return False


class LineTailer:
    def __init__(self, path: Path):
        self.path = path
        self.offset = 0
        self.buf = ''

    def read_new_lines(self):
        if not self.path.is_file():
            return []
        try:
            size = self.path.stat().st_size
            if size <= self.offset:
                return []
            with open(self.path, 'r', errors='replace') as fh:
                fh.seek(self.offset)
                chunk = fh.read()
                self.offset = fh.tell()
        except OSError:
            return []
        if not chunk:
            return []
        data = self.buf + chunk
        lines = data.splitlines(keepends=True)
        out = []
        new_buf = ''
        for ln in lines:
            if ln.endswith('\n') or ln.endswith('\r'):
                s = ln.strip()
                if s:
                    out.append(s)
            else:
                new_buf = ln
        self.buf = new_buf
        return out


class CsvTailer(LineTailer):
    def __init__(self, path: Path):
        super().__init__(path)
        self.header = None

    def read_new_rows(self):
        lines = self.read_new_lines()
        rows = []
        for ln in lines:
            parsed = next(csv.reader([ln]))
            if self.header is None:
                self.header = parsed
                continue
            if len(parsed) == len(self.header):
                rows.append(dict(zip(self.header, parsed)))
        return rows


class LeakWatchdog:
    def __init__(self, run_dir: Path, split_manifest: str):
        self.run_dir = run_dir
        self.checker = SplitChecker(split_manifest)
        self.probe_tail = LineTailer(run_dir / 'frame_identity_probe.jsonl')
        self.lifecycle_tail = CsvTailer(run_dir / 'model' / 'frame_lifecycle_events.csv')
        self.a5_obs_tail = CsvTailer(run_dir / 'model' / 'gs_a5_observations.csv')
        self.a6_obs_tail = CsvTailer(run_dir / 'model' / 'gs_a6_observations.csv')
        self.r4_db_path = run_dir / 'r4' / 'events.sqlite3'
        self.last_r4_eid = 0
        self.rgb_occ = {}
        self.cloud_occ = {}
        self.counts = {
            'probe_lines': 0,
            'r4_events': 0,
            'lifecycle_rows': 0,
            'a5_obs_rows': 0,
            'a6_obs_rows': 0,
        }

    def _scan_probe(self):
        for ln in self.probe_tail.read_new_lines():
            self.counts['probe_lines'] += 1
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if rec.get('event') == 'frame':
                if str(rec.get('split', '')) != 'train':
                    return ('frame_identity_probe', 'non_train_admitted_frame', rec)
                if self.checker.matches_heldout_ts(rec.get('header_ts')):
                    return ('frame_identity_probe', 'heldout_timestamp_admitted', rec)
        return None

    def _scan_csv(self, tailer: CsvTailer, key: str, ts_field: str):
        for row in tailer.read_new_rows():
            self.counts[key] += 1
            sp = str(row.get('split', '') or '')
            if sp != 'train':
                return (key, 'non_train_row_observed', row)
            if self.checker.matches_heldout_ts(row.get(ts_field)):
                return (key, 'heldout_timestamp_observed', row)
        return None

    def _scan_r4(self):
        if not self.r4_db_path.is_file():
            return None
        uri = f'file:{self.r4_db_path}?mode=ro'
        conn = None
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=0.05)
            rows = conn.execute(
                'SELECT event_id, stage, occurrence_id, payload '
                'FROM events WHERE event_id > ? ORDER BY event_id',
                (self.last_r4_eid,),
            ).fetchall()
        except sqlite3.Error:
            return None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass

        for eid, stage, occ_id, payload_text in rows:
            self.last_r4_eid = int(eid)
            self.counts['r4_events'] += 1
            try:
                payload = json.loads(payload_text)
            except ValueError:
                continue

            if stage == 'rgb_replayed' and occ_id:
                self.rgb_occ[occ_id] = (payload.get('source_uid'), payload.get('source_time'))
            elif stage == 'cloud_replayed' and occ_id:
                self.cloud_occ[occ_id] = (payload.get('source_uid'), payload.get('source_time'))
            elif stage == 'accept_test':
                return ('r4_events', 'accept_test_emitted', payload)
            elif stage in ('accept_train', 'selected', 'optimizer_step_verified', 'optimizer_completed'):
                oids = []
                if occ_id:
                    oids.append(occ_id)
                for p in (payload.get('participant_occurrence_ids') or []):
                    if p:
                        oids.append(p)
                for oid in oids:
                    info = self.rgb_occ.get(oid)
                    if info is not None:
                        suid, st = info
                        if self.checker.classify(suid) != 'train':
                            return ('r4_events', f'{stage}_non_train_source_uid',
                                    {'event': payload, 'source_uid': suid})
                        if self.checker.matches_heldout_ts(st):
                            return ('r4_events', f'{stage}_heldout_source_time',
                                    {'event': payload, 'source_uid': suid, 'source_time': st})
            elif stage in ('cloud_sampled', 'cloud_outcome'):
                reason = str(payload.get('reason') or '')
                if reason.startswith('oxford_bypass_') or reason in CLOUD_IGNORED_OUTCOMES:
                    continue
                if self.checker.matches_heldout_ts(payload.get('source_time')):
                    return ('r4_events', f'{stage}_heldout_source_time', payload)
                if occ_id and occ_id in self.cloud_occ:
                    _, st = self.cloud_occ[occ_id]
                    if self.checker.matches_heldout_ts(st):
                        return ('r4_events', f'{stage}_cloud_replayed_heldout_time', payload)
        return None

    def scan_once(self):
        for fn in (
            self._scan_probe,
            self._scan_r4,
            lambda: self._scan_csv(self.lifecycle_tail, 'lifecycle_rows', 'header_ts'),
            lambda: self._scan_csv(self.a5_obs_tail, 'a5_obs_rows', 'source_ts'),
            lambda: self._scan_csv(self.a6_obs_tail, 'a6_obs_rows', 'source_ts'),
        ):
            leak = fn()
            if leak is not None:
                return leak
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--split-manifest', required=True)
    ap.add_argument('--poll-sec', type=float, default=0.10)
    ap.add_argument('--status-path', default='')
    ap.add_argument('command', nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)
    cmd = list(args.command)
    if cmd and cmd[0] == '--':
        cmd = cmd[1:]
    if not cmd:
        ap.error('missing child command after --')

    run_dir = Path(args.run_dir)
    status_path = (Path(args.status_path) if args.status_path
                   else run_dir / 'governance' / 'leak_watchdog_status.json')
    abort_path = run_dir / 'LEAK_STOP_ABORT.json'
    watchdog = LeakWatchdog(run_dir, args.split_manifest)

    proc = subprocess.Popen(cmd)

    def _forward(signum, _frame):
        if proc.poll() is None:
            try:
                proc.send_signal(signum)
            except OSError:
                pass

    signal.signal(signal.SIGTERM, _forward)
    signal.signal(signal.SIGINT, _forward)

    leak_hit = None
    while True:
        leak_hit = watchdog.scan_once()
        if leak_hit is not None:
            source, reason, detail = leak_hit
            _atomic_json(abort_path, {
                'schema': 'oxf-b1-runtime-leak-abort-v1',
                'status': 'ABORTED_RUNTIME_LEAK_DETECTED',
                'detected_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                'detected_monotonic_ns': time.monotonic_ns(),
                'leak_source': source,
                'leak_reason': reason,
                'offending_record': detail,
                'counts': watchdog.counts,
            })
            print(f'[LEAK-WATCHDOG] ABORTING IMMEDIATELY: source={source} reason={reason}',
                  file=sys.stderr, flush=True)
            if proc.poll() is None:
                proc.terminate()
                deadline = time.monotonic() + 0.5
                while proc.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            break

        rc = proc.poll()
        if rc is not None:
            # Final flush scan right after child exit.
            leak_hit = watchdog.scan_once()
            if leak_hit is not None:
                source, reason, detail = leak_hit
                _atomic_json(abort_path, {
                    'schema': 'oxf-b1-runtime-leak-abort-v1',
                    'status': 'ABORTED_RUNTIME_LEAK_DETECTED',
                    'detected_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                    'detected_monotonic_ns': time.monotonic_ns(),
                    'leak_source': source,
                    'leak_reason': reason,
                    'offending_record': detail,
                    'counts': watchdog.counts,
                })
                print(f'[LEAK-WATCHDOG] LEAK DETECTED ON FINAL SCAN: source={source} reason={reason}',
                      file=sys.stderr, flush=True)
            break
        time.sleep(max(0.02, float(args.poll_sec)))

    exit_code = 86 if leak_hit is not None else int(proc.returncode or 0)
    _atomic_json(status_path, {
        'schema': 'oxf-b1-leak-watchdog-status-v1',
        'status': 'aborted_on_leak' if leak_hit is not None else 'clean',
        'leaks_detected': 1 if leak_hit is not None else 0,
        'abort_path': str(abort_path) if leak_hit is not None else None,
        'child_exit_code': proc.returncode,
        'watchdog_exit_code': exit_code,
        'counts': watchdog.counts,
        'finished_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    })
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
