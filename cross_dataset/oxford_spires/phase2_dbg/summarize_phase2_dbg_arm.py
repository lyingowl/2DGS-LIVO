#!/usr/bin/env python3
"""Post-arm hard-stop + interim metric summary for Phase 2 D+B+G arms (pure CPU, no CUDA).

Reads a finished run dir (after eval_sched_b2.py) and writes
``<run>/eval_sched_b2/phase2_dbg_arm_summary.json`` with the coordinator #51 hard-stop verdicts:
  leaks > 0; torch_reserved > 4.5 GB (4608 MiB) or OOM; median iter/s drop > 15% vs paired baseline;
  CRED-D2 adapter P95 > 20 ms; DENS-G2 terminal N > max_gaussians.
Exit code 0 = no hard stop, 3 = hard stop triggered.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

BASELINE_ITER_S = {
    "g1": 16.30, "bg": 15.70, "bd": 15.70, "bdg": 15.70,
    "g1_r2": 16.30, "bg_r2": 15.70, "bd_r2": 15.70, "bdg_r2": 15.70,
}
BASELINE_NAME = {
    "g1": "B0", "bg": "B3a", "bd": "B3a", "bdg": "B3a",
    "g1_r2": "B0", "bg_r2": "B3a", "bd_r2": "B3a", "bdg_r2": "B3a",
}
MAX_G = {
    "g1": 613056, "bg": 593098, "bd": None, "bdg": 593098,
    "g1_r2": 613056, "bg_r2": 593098, "bd_r2": None, "bdg_r2": 593098,
}
CRED_ARMS = {"bd", "bdg", "bd_r2", "bdg_r2"}
RESERVED_CAP_MIB = 4608.0
CRED_P95_CAP_MS = 20.0


def _jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def _terminal_n(run: Path):
    fps = run / "model" / "fps_log.csv"
    last = None
    if fps.is_file():
        with fps.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                for k in ("n_points", "points", "num_points", "n_gaussians"):
                    if r.get(k) and int(float(r[k])) > 0:
                        last = int(float(r[k]))
                        break
    return last


def _oom_seen(run: Path) -> bool:
    log = run / "train_console.log"
    if not log.is_file():
        return False
    txt = log.read_text(encoding="utf-8", errors="replace")
    return ("CUDA out of memory" in txt) or ("OutOfMemoryError" in txt)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--arm", required=True, choices=sorted(BASELINE_ITER_S))
    args = ap.parse_args(argv)
    run = Path(args.run_dir).resolve()
    ev = _jload(run / "eval_sched_b2" / "sched_b2_eval_summary.json") or {}
    wd = _jload(run / "governance" / "leak_watchdog_status.json") or {}
    cred = _jload(run / "model" / "cred_d2_summary.json")
    peaks = ev.get("r4_resource_peaks") or {}
    thr = ev.get("throughput") or {}
    nvs = ev.get("official_nvs_128") or {}
    fg = (ev.get("forgetting") or {}).get("all_evicted") or {}
    gpu = ev.get("gpu_telemetry") or {}

    leaks = wd.get("leaks_detected", wd.get("leaks", (ev.get("watchdog") or {}).get("leaks_detected")))
    if wd.get("status") not in (None, "clean"):
        leaks = leaks if leaks else f"watchdog_status={wd.get('status')}"
    reserved = peaks.get("torch_reserved_max_mb")
    if reserved is None:
        tcp = ev.get("torch_cuda_peaks_mib") or {}
        reserved = tcp.get("max_reserved_mib", tcp.get("reserved_peak_mib", tcp.get("reserved")))
    med = thr.get("median_iter_s")
    base = BASELINE_ITER_S[args.arm]
    drop = (None if med is None else (base - float(med)) / base)
    cred_p95 = None if cred is None else (cred.get("latency") or {}).get("p95_ms")
    n_term = _terminal_n(run)
    cap = MAX_G[args.arm]

    stops = []
    if leaks is None or not str(leaks).isdigit() or int(leaks) > 0:
        stops.append(f"leaks={leaks}")
    if _oom_seen(run):
        stops.append("cuda_oom")
    if reserved is not None and float(reserved) > RESERVED_CAP_MIB:
        stops.append(f"torch_reserved={reserved}MiB>4608")
    if drop is not None and drop > 0.15:
        stops.append(f"iter_s_drop={drop:.3f}>0.15 vs {BASELINE_NAME[args.arm]}")
    if args.arm in CRED_ARMS and (cred_p95 is None or float(cred_p95) > CRED_P95_CAP_MS):
        stops.append(f"cred_p95_ms={cred_p95}")
    cred_csv = run / "cred_d2_log.csv"
    cred_csv_rows = 0
    if cred_csv.is_file():
        with cred_csv.open(encoding="utf-8") as fh:
            cred_csv_rows = max(0, sum(1 for _ in fh) - 1)
    if cap is not None and n_term is not None and n_term > cap:
        stops.append(f"terminal_N={n_term}>{cap}")

    out = {
        "schema": "phase2-dbg-arm-summary-v1",
        "arm": args.arm,
        "run_dir": str(run),
        "hard_stops": stops,
        "hard_stop_triggered": bool(stops),
        "leaks": leaks,
        "in23": nvs.get("in"), "out105": nvs.get("out"), "all128": nvs.get("all"),
        "delta_forget": fg,
        "terminal_iteration": (ev.get("forgetting") or {}).get("terminal_iteration"),
        "terminal_N": n_term, "max_gaussians": cap,
        "throughput": thr, "baseline_iter_s": base, "iter_s_drop_frac": drop,
        "r4_resource_peaks": peaks,
        "torch_cuda_peaks_mib": ev.get("torch_cuda_peaks_mib"),
        "gpu_active_throttle_mode": gpu.get("active_throttle_mode"),
        "gpu_power_limit_w": gpu.get("power_limit_w"),
        "cred_d2": cred,
        "cred_d2_csv_rows": cred_csv_rows,
        "gradient_roster": ev.get("gradient_roster"),
        "sched_b2_adapter": ev.get("sched_b2_adapter"),
    }
    dst = run / "eval_sched_b2" / "phase2_dbg_arm_summary.json"
    dst.write_text(json.dumps(out, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("arm", "hard_stops", "leaks", "terminal_N", "iter_s_drop_frac")}, default=str))
    return 3 if stops else 0


if __name__ == "__main__":
    sys.exit(main())
