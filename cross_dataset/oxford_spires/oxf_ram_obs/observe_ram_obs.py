#!/usr/bin/env python3
"""External 1 Hz read-only /proc numerical memory observer for OXF-RAM-OBS.

Launches oxford_run_controller.py as a direct child process, records pre-launch
baseline /proc/meminfo, samples at 1 Hz across the controller's own recursive
process tree (/proc/<pid>/task/*/children) until exit, plus post-exit /proc/meminfo.

Privacy & scope invariants:
- Never reads /proc/<pid>/mem or any unrelated host PID outside the controller subtree.
- Never modifies or disables oxford_run_controller.py's MemAvailable < 1 GiB stop.
- Enforces a hard <= 10 MiB cap on ram_obs_samples.jsonl.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time

MEMINFO_KEYS = (
    "MemTotal",
    "MemAvailable",
    "MemFree",
    "Buffers",
    "Cached",
    "Dirty",
    "Writeback",
    "Shmem",
    "SReclaimable",
    "SUnreclaim",
    "PageTables",
    "SwapTotal",
    "SwapFree",
)

SMAPS_KEYS = (
    "Rss",
    "Pss",
    "Pss_Anon",
    "Pss_File",
    "Pss_Shmem",
    "Private_Dirty",
    "Anonymous",
    "Swap",
    "SwapPss",
)

STATUS_KEYS = ("VmRSS", "VmSwap", "RssAnon", "RssFile", "RssShmem")

MAX_LOG_BYTES = 10 * 1024 * 1024
SOFT_STOP_LOG_BYTES = MAX_LOG_BYTES - 16384

HDR_RE = re.compile(r"Get image, its header time:\s*([0-9]+(?:\.[0-9]+)?)")
SPARSE_RE = re.compile(r"\|\s*Sparse Map Size\s*\|\s*(\d+)\s*\|")


def read_meminfo():
    """Read target numerical KiB fields from /proc/meminfo."""
    want = set(MEMINFO_KEYS)
    out = {}
    with open("/proc/meminfo", "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if ":" not in line:
                continue
            k, rest = line.split(":", 1)
            if k in want:
                parts = rest.strip().split()
                if parts:
                    out[k] = int(parts[0])
    if "SwapTotal" in out and "SwapFree" in out:
        out["SwapUsed"] = out["SwapTotal"] - out["SwapFree"]
    return out


def discover_subtree_pids(root_pid):
    """Recursively collect PIDs under root_pid via /proc/<pid>/task/*/children."""
    seen = set()
    stack = [root_pid]
    ordered = []
    while stack:
        pid = stack.pop(0)
        if pid in seen:
            continue
        if not os.path.isdir("/proc/%d" % pid):
            continue
        seen.add(pid)
        ordered.append(pid)
        for cpath in glob.glob("/proc/%d/task/*/children" % pid):
            try:
                raw = open(cpath, "r", encoding="utf-8").read().strip()
            except OSError:
                continue
            for tok in raw.split():
                try:
                    cpid = int(tok)
                except ValueError:
                    continue
                if cpid not in seen:
                    stack.append(cpid)
    return ordered


def classify_pid(pid, root_pid):
    """Classify a process inside our own controller subtree using comm and argv0..3."""
    if pid == root_pid:
        return "controller", "oxford_run_controller.py"
    comm = ""
    try:
        comm = open("/proc/%d/comm" % pid, "r", encoding="utf-8", errors="replace").read().strip()
    except OSError:
        return "exited", ""
    argv = []
    try:
        raw = open("/proc/%d/cmdline" % pid, "rb").read()
        argv = [x.decode("utf-8", errors="replace") for x in raw.split(b"\x00") if x][:4]
    except OSError:
        argv = []
    joined = " ".join(argv)
    if comm == "fastlivo_mapping" or "fastlivo_mapping" in joined:
        return "fast_livo", comm
    if comm == "republish" or "republish_cam0" in joined:
        return "republish_cam0", comm
    if comm == "rosout":
        return "rosout", comm
    if comm == "play" or "rosbag" in joined:
        return "rosbag", comm
    if "oxford_bridge_consume.py" in joined:
        return "consumer", comm
    if "roslaunch" in joined or comm == "roslaunch":
        return "roslaunch", comm
    if "rosmaster" in joined or comm == "rosmaster":
        return "rosmaster", comm
    if "roscore" in joined or comm == "roscore":
        return "roscore", comm
    if "oxford_run_controller.py" in joined:
        return "controller", comm
    return "other_child", comm


def read_pid_memory(pid):
    """Read numerical memory metrics for a PID: smaps_rollup preferred, status fallback."""
    rec = {"pid": pid, "source": None, "smaps_readable": False}
    try:
        with open("/proc/%d/smaps_rollup" % pid, "r", encoding="utf-8", errors="replace") as fh:
            want = set(SMAPS_KEYS)
            for line in fh:
                if ":" not in line:
                    continue
                k, rest = line.split(":", 1)
                if k in want:
                    parts = rest.strip().split()
                    if parts:
                        rec[k] = int(parts[0])
        rec["source"] = "smaps_rollup"
        rec["smaps_readable"] = True
        return rec, "ok"
    except FileNotFoundError:
        return rec, "exited"
    except PermissionError:
        status_flag = "smaps_permission_denied"
    except OSError:
        status_flag = "smaps_oserror"

    try:
        with open("/proc/%d/status" % pid, "r", encoding="utf-8", errors="replace") as fh:
            want = set(STATUS_KEYS)
            for line in fh:
                if ":" not in line:
                    continue
                k, rest = line.split(":", 1)
                if k in want:
                    parts = rest.strip().split()
                    if parts:
                        rec[k] = int(parts[0])
        rec["source"] = "status_fallback"
        return rec, status_flag
    except FileNotFoundError:
        return rec, "exited"
    except OSError:
        return rec, "unreadable"


class IncrementalLogTracker:
    """Incrementally tails launch.log & manifest.jsonl without rereading full files."""

    def __init__(self, run_dir):
        self.launch_log = os.path.join(run_dir, "launch.log")
        self.manifest_path = os.path.join(run_dir, "replay", "manifest.jsonl")
        self.launch_offset = 0
        self.launch_tail_buf = ""
        self.first_hdr_ts = None
        self.latest_hdr_ts = None
        self.latest_sparse_map_size = None
        self.sparse_readings = 0
        self.manifest_offset = 0
        self.manifest_lines = 0

    def poll(self):
        if os.path.exists(self.launch_log):
            try:
                with open(self.launch_log, "r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(self.launch_offset)
                    chunk = fh.read()
                    self.launch_offset = fh.tell()
                if chunk:
                    text = self.launch_tail_buf + chunk
                    last_nl = text.rfind("\n")
                    if last_nl == -1:
                        self.launch_tail_buf = text
                    else:
                        complete = text[: last_nl + 1]
                        self.launch_tail_buf = text[last_nl + 1 :]
                        for m in HDR_RE.finditer(complete):
                            ts = float(m.group(1))
                            if self.first_hdr_ts is None:
                                self.first_hdr_ts = ts
                            self.latest_hdr_ts = ts
                        for m in SPARSE_RE.finditer(complete):
                            self.latest_sparse_map_size = int(m.group(1))
                            self.sparse_readings += 1
            except OSError:
                pass

        if os.path.exists(self.manifest_path):
            try:
                with open(self.manifest_path, "rb") as fh:
                    fh.seek(self.manifest_offset)
                    chunk = fh.read()
                    self.manifest_offset = fh.tell()
                if chunk:
                    self.manifest_lines += chunk.count(b"\n")
            except OSError:
                pass

        src_elapsed = None
        if self.first_hdr_ts is not None and self.latest_hdr_ts is not None:
            src_elapsed = self.latest_hdr_ts - self.first_hdr_ts
        return {
            "first_hdr_ts": self.first_hdr_ts,
            "latest_hdr_ts": self.latest_hdr_ts,
            "source_elapsed_sec": src_elapsed,
            "sparse_map_size": self.latest_sparse_map_size,
            "sparse_readings_seen": self.sparse_readings,
            "manifest_lines": self.manifest_lines,
        }


def collect_tree_snapshot(root_pid):
    """Collect numerical memory records across the controller's experimental subtree."""
    pids = discover_subtree_pids(root_pid)
    procs = []
    role_summary = {}
    counts = {"total_pids": 0, "smaps_ok": 0, "status_fallback": 0, "exited_mid_read": 0, "unreadable": 0}
    for pid in pids:
        role, comm = classify_pid(pid, root_pid)
        if role == "exited":
            counts["exited_mid_read"] += 1
            continue
        mem, flag = read_pid_memory(pid)
        if flag == "exited":
            counts["exited_mid_read"] += 1
            continue
        counts["total_pids"] += 1
        if mem.get("smaps_readable"):
            counts["smaps_ok"] += 1
        elif mem.get("source") == "status_fallback":
            counts["status_fallback"] += 1
        else:
            counts["unreadable"] += 1
        mem["role"] = role
        mem["comm"] = comm
        mem["read_flag"] = flag
        procs.append(mem)

        agg = role_summary.setdefault(role, {"pids": 0, "smaps_ok": 0})
        agg["pids"] += 1
        if mem.get("smaps_readable"):
            agg["smaps_ok"] += 1
            for k in SMAPS_KEYS:
                if k in mem:
                    agg[k] = agg.get(k, 0) + mem[k]
        elif mem.get("source") == "status_fallback":
            for k in STATUS_KEYS:
                if k in mem:
                    agg[k] = agg.get(k, 0) + mem[k]
    return procs, role_summary, counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--pre-samples", type=int, default=3)
    ap.add_argument("--post-samples", type=int, default=2)
    ap.add_argument("--interval-sec", type=float, default=1.0)
    ap.add_argument("controller_cmd", nargs=argparse.REMAINDER)
    args = ap.parse_args()

    cmd = list(args.controller_cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        raise SystemExit("controller_cmd is required after --")

    os.makedirs(args.run_dir, exist_ok=True)
    samples_path = os.path.join(args.run_dir, "ram_obs_samples.jsonl")
    meta_path = os.path.join(args.run_dir, "ram_obs_meta.json")
    stdout_log_path = os.path.join(args.run_dir, "controller_stdout.log")
    if os.path.exists(samples_path):
        raise SystemExit("refusing to overwrite existing samples file: %s" % samples_path)

    tracker = IncrementalLogTracker(args.run_dir)
    bytes_written = 0
    log_cap_hit = False
    sample_idx = 0
    stats = {
        "pre_samples": 0,
        "during_samples": 0,
        "post_samples": 0,
        "missed_ticks": 0,
        "smaps_ok_reads": 0,
        "status_fallback_reads": 0,
        "exited_mid_read": 0,
        "unreadable_reads": 0,
    }

    t_origin = time.monotonic()

    def write_row(fh, row):
        nonlocal bytes_written, log_cap_hit
        if log_cap_hit:
            return
        line = json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
        encoded = line.encode("utf-8")
        if bytes_written + len(encoded) > SOFT_STOP_LOG_BYTES:
            log_cap_hit = True
            return
        fh.write(line)
        fh.flush()
        bytes_written += len(encoded)

    with open(samples_path, "w", encoding="utf-8") as sf:
        # 1. Pre-launch baseline ticks
        next_tick = time.monotonic()
        for i in range(args.pre_samples):
            row = {
                "idx": sample_idx,
                "phase": "pre_launch",
                "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "wall_elapsed_sec": round(time.monotonic() - t_origin, 3),
                "meminfo": read_meminfo(),
                "log_progress": tracker.poll(),
                "roles": {},
                "procs": [],
            }
            write_row(sf, row)
            sample_idx += 1
            stats["pre_samples"] += 1
            next_tick += args.interval_sec
            sleep_for = next_tick - time.monotonic()
            if sleep_for > 0:
                time.sleep(sleep_for)

        # 2. Launch controller as direct child
        launch_wall = time.monotonic()
        launch_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(stdout_log_path, "wb") as c_out:
            proc = subprocess.Popen(cmd, stdout=c_out, stderr=subprocess.STDOUT)
            root_pid = proc.pid
            next_tick = time.monotonic()
            while proc.poll() is None:
                now_mono = time.monotonic()
                procs, roles, pcounts = collect_tree_snapshot(root_pid)
                stats["smaps_ok_reads"] += pcounts["smaps_ok"]
                stats["status_fallback_reads"] += pcounts["status_fallback"]
                stats["exited_mid_read"] += pcounts["exited_mid_read"]
                stats["unreadable_reads"] += pcounts["unreadable"]
                row = {
                    "idx": sample_idx,
                    "phase": "running",
                    "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "wall_elapsed_sec": round(now_mono - t_origin, 3),
                    "since_launch_sec": round(now_mono - launch_wall, 3),
                    "meminfo": read_meminfo(),
                    "log_progress": tracker.poll(),
                    "tree_counts": pcounts,
                    "roles": roles,
                    "procs": procs,
                }
                write_row(sf, row)
                sample_idx += 1
                stats["during_samples"] += 1

                next_tick += args.interval_sec
                after = time.monotonic()
                if after > next_tick:
                    missed = int((after - next_tick) // args.interval_sec)
                    if missed > 0:
                        stats["missed_ticks"] += missed
                    next_tick = after + args.interval_sec
                else:
                    time.sleep(next_tick - after)

            rc = proc.wait()

        exit_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        exit_wall = time.monotonic()

        # 3. Post-exit ticks
        next_tick = time.monotonic()
        for i in range(args.post_samples):
            row = {
                "idx": sample_idx,
                "phase": "post_exit",
                "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "wall_elapsed_sec": round(time.monotonic() - t_origin, 3),
                "since_launch_sec": round(time.monotonic() - launch_wall, 3),
                "meminfo": read_meminfo(),
                "log_progress": tracker.poll(),
                "roles": {},
                "procs": [],
            }
            write_row(sf, row)
            sample_idx += 1
            stats["post_samples"] += 1
            if i + 1 < args.post_samples:
                next_tick += args.interval_sec
                sleep_for = next_tick - time.monotonic()
                if sleep_for > 0:
                    time.sleep(sleep_for)

    meta = {
        "schema": "oxf-ram-obs-meta-v1",
        "controller_cmd": cmd,
        "controller_exit_code": rc,
        "launch_utc": launch_utc,
        "exit_utc": exit_utc,
        "controller_wall_sec": round(exit_wall - launch_wall, 3),
        "total_wall_sec": round(time.monotonic() - t_origin, 3),
        "interval_sec": args.interval_sec,
        "samples_path": samples_path,
        "samples_bytes": bytes_written,
        "max_log_bytes": MAX_LOG_BYTES,
        "log_cap_hit": log_cap_hit,
        "sample_stats": stats,
    }
    with open(meta_path, "w", encoding="utf-8") as mf:
        json.dump(meta, mf, indent=2)
    print(json.dumps(meta, indent=2), flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
