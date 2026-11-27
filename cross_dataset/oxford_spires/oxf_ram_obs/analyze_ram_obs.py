#!/usr/bin/env python3
"""Offline analysis for OXF-RAM-OBS 1 Hz numerical /proc memory logs."""
import argparse
import csv
import json
import os

ROLES = (
    "fast_livo",
    "consumer",
    "rosbag",
    "republish_cam0",
    "roslaunch",
    "roscore",
    "rosmaster",
    "rosout",
    "controller",
    "other_child",
)

LAST_OUT_TS = 1710257019.724817184


def kib_to_mib(v):
    return None if v is None else round(v / 1024.0, 3)


def linear_slope(xs, ys):
    """Ordinary least squares slope dy/dx over valid pairs."""
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 2:
        return None
    n = len(pairs)
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    denom = sum((x - mx) ** 2 for x, _ in pairs)
    if denom <= 1e-12:
        return None
    return (sum((x - mx) * (y - my) for x, y in pairs)) / denom


def role_metric(row, role, key):
    r = row.get("roles", {}).get(role)
    if not r:
        return 0
    return int(r.get(key, 0))


def tree_sum(row, key):
    return sum(role_metric(row, role, key) for role in ROLES)


def extract_series(running_rows):
    """Build aligned per-tick dict series for running phase."""
    out = []
    for r in running_rows:
        mi = r.get("meminfo", {})
        lp = r.get("log_progress", {})
        item = {
            "idx": r["idx"],
            "utc": r["utc"],
            "wall_sec": r.get("since_launch_sec"),
            "source_sec": lp.get("source_elapsed_sec"),
            "latest_hdr_ts": lp.get("latest_hdr_ts"),
            "sparse_map_size": lp.get("sparse_map_size"),
            "manifest_lines": lp.get("manifest_lines"),
            "MemAvailable_mib": kib_to_mib(mi.get("MemAvailable")),
            "MemFree_mib": kib_to_mib(mi.get("MemFree")),
            "Cached_mib": kib_to_mib(mi.get("Cached")),
            "Buffers_mib": kib_to_mib(mi.get("Buffers")),
            "Dirty_mib": kib_to_mib(mi.get("Dirty")),
            "Writeback_mib": kib_to_mib(mi.get("Writeback")),
            "Shmem_mib": kib_to_mib(mi.get("Shmem")),
            "SReclaimable_mib": kib_to_mib(mi.get("SReclaimable")),
            "SUnreclaim_mib": kib_to_mib(mi.get("SUnreclaim")),
            "PageTables_mib": kib_to_mib(mi.get("PageTables")),
            "SwapUsed_mib": kib_to_mib(mi.get("SwapUsed")),
            "tree_Pss_mib": kib_to_mib(tree_sum(r, "Pss")),
            "tree_Pss_Anon_mib": kib_to_mib(tree_sum(r, "Pss_Anon")),
            "tree_Private_Dirty_mib": kib_to_mib(tree_sum(r, "Private_Dirty")),
            "tree_Anonymous_mib": kib_to_mib(tree_sum(r, "Anonymous")),
            "tree_Swap_mib": kib_to_mib(tree_sum(r, "Swap")),
        }
        for role in ROLES:
            item[f"{role}_Pss_mib"] = kib_to_mib(role_metric(r, role, "Pss"))
            item[f"{role}_Anon_mib"] = kib_to_mib(role_metric(r, role, "Anonymous"))
            item[f"{role}_PrivDirty_mib"] = kib_to_mib(role_metric(r, role, "Private_Dirty"))
            item[f"{role}_Swap_mib"] = kib_to_mib(role_metric(r, role, "Swap"))
            item[f"{role}_Rss_mib"] = kib_to_mib(role_metric(r, role, "Rss"))
        out.append(item)
    return out


def compute_stage_stats(series, filt_fn):
    sub = [x for x in series if filt_fn(x)]
    if len(sub) < 2:
        return {"status": "not_measured", "samples": len(sub)}
    ws = [x["wall_sec"] for x in sub]
    ss = [x["source_sec"] for x in sub]
    res = {
        "status": "measured",
        "samples": len(sub),
        "wall_span": [ws[0], ws[-1]],
        "source_span": [
            next((v for v in ss if v is not None), None),
            next((v for v in reversed(ss) if v is not None), None),
        ],
        "wall_slopes_per_s": {},
        "source_slopes_per_s": {},
    }
    cols = (
        "MemAvailable_mib",
        "Cached_mib",
        "Dirty_mib",
        "Shmem_mib",
        "SReclaimable_mib",
        "SUnreclaim_mib",
        "PageTables_mib",
        "SwapUsed_mib",
        "tree_Pss_mib",
        "tree_Pss_Anon_mib",
        "fast_livo_Pss_mib",
        "fast_livo_Anon_mib",
        "consumer_Pss_mib",
        "rosbag_Pss_mib",
        "republish_cam0_Pss_mib",
        "sparse_map_size",
    )
    for col in cols:
        ys = [x[col] for x in sub]
        sw = linear_slope(ws, ys)
        ss_val = linear_slope(ss, ys)
        res["wall_slopes_per_s"][col] = None if sw is None else round(sw, 4)
        res["source_slopes_per_s"][col] = None if ss_val is None else round(ss_val, 4)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--run-dir",
        default="/home/zcyf/Project/2d-gaussian-splatting/output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs",
    )
    args = ap.parse_args()

    run_dir = args.run_dir
    out_dir = os.path.join(run_dir, "ram_analysis")
    os.makedirs(out_dir, exist_ok=True)

    meta = json.load(open(os.path.join(run_dir, "ram_obs_meta.json"), encoding="utf-8"))
    preflight = json.load(open(os.path.join(run_dir, "host_preflight_snapshot.json"), encoding="utf-8"))
    ledger = json.load(open(os.path.join(run_dir, "global8_ledger.json"), encoding="utf-8"))
    bridge = json.load(open(os.path.join(run_dir, "bridge_status.json"), encoding="utf-8"))
    rows = [json.loads(line) for line in open(os.path.join(run_dir, "ram_obs_samples.jsonl"), encoding="utf-8")]

    pre = [r for r in rows if r["phase"] == "pre_launch"]
    running = [r for r in rows if r["phase"] == "running"]
    post = [r for r in rows if r["phase"] == "post_exit"]

    series = extract_series(running)
    active_series = [x for x in series if x["fast_livo_Pss_mib"] > 0 and x["consumer_Pss_mib"] > 0]
    teardown_series = [x for x in series if not (x["fast_livo_Pss_mib"] > 0 and x["consumer_Pss_mib"] > 0)]

    csv_path = os.path.join(out_dir, "ram_obs_timeseries.csv")
    if series:
        fieldnames = list(series[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8") as cf:
            w = csv.DictWriter(cf, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(series)

    min_avail_row = min(active_series, key=lambda x: x["MemAvailable_mib"]) if active_series else None
    max_tree_pss_row = max(active_series, key=lambda x: x["tree_Pss_mib"]) if active_series else None
    trigger_idx = min_avail_row["idx"] if min_avail_row else None

    base_mi = pre[-1]["meminfo"] if pre else running[0]["meminfo"]
    trig_mi = next(r["meminfo"] for r in running if r["idx"] == trigger_idx) if trigger_idx is not None else running[-1]["meminfo"]
    post_mi = post[-1]["meminfo"] if post else running[-1]["meminfo"]

    meminfo_summary = {}
    for k in (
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
        "SwapUsed",
    ):
        b = kib_to_mib(base_mi.get(k))
        t = kib_to_mib(trig_mi.get(k))
        p = kib_to_mib(post_mi.get(k))
        meminfo_summary[k] = {
            "baseline_mib": b,
            "at_trigger_mib": t,
            "post_exit_mib": p,
            "delta_base_to_trigger_mib": None if b is None or t is None else round(t - b, 3),
            "delta_trigger_to_post_mib": None if t is None or p is None else round(p - t, 3),
            "delta_base_to_post_mib": None if b is None or p is None else round(p - b, 3),
        }

    role_peaks = {}
    for role in ROLES:
        pss_vals = [x[f"{role}_Pss_mib"] for x in active_series]
        anon_vals = [x[f"{role}_Anon_mib"] for x in active_series]
        pd_vals = [x[f"{role}_PrivDirty_mib"] for x in active_series]
        sw_vals = [x[f"{role}_Swap_mib"] for x in active_series]
        rss_vals = [x[f"{role}_Rss_mib"] for x in active_series]
        role_peaks[role] = {
            "peak_pss_mib": max(pss_vals, default=0.0),
            "at_trigger_pss_mib": min_avail_row[f"{role}_Pss_mib"] if min_avail_row else 0.0,
            "peak_anon_mib": max(anon_vals, default=0.0),
            "at_trigger_anon_mib": min_avail_row[f"{role}_Anon_mib"] if min_avail_row else 0.0,
            "peak_private_dirty_mib": max(pd_vals, default=0.0),
            "at_trigger_private_dirty_mib": min_avail_row[f"{role}_PrivDirty_mib"] if min_avail_row else 0.0,
            "peak_swap_mib": max(sw_vals, default=0.0),
            "at_trigger_swap_mib": min_avail_row[f"{role}_Swap_mib"] if min_avail_row else 0.0,
            "peak_rss_mib_nonadditive": max(rss_vals, default=0.0),
        }

    b_st = bridge.get("bridge", {})
    rep = b_st.get("replay", {})
    last_src_ts = b_st.get("last_image_source_ts")
    src_elapsed = bridge.get("source_elapsed")

    early_stats = compute_stage_stats(active_series, lambda x: x["source_sec"] is not None and x["source_sec"] <= 150.0)
    late_stats = compute_stage_stats(active_series, lambda x: x["source_sec"] is not None and x["source_sec"] > 150.0)
    full_stats = compute_stage_stats(active_series, lambda x: True)

    trig_tree_pss = min_avail_row["tree_Pss_mib"] if min_avail_row else 0.0
    trig_tree_pss_anon = min_avail_row["tree_Pss_Anon_mib"] if min_avail_row else 0.0
    trig_tree_anon = min_avail_row["tree_Anonymous_mib"] if min_avail_row else 0.0
    trig_tree_swap = min_avail_row["tree_Swap_mib"] if min_avail_row else 0.0
    mem_avail_drop_mib = round(-meminfo_summary["MemAvailable"]["delta_base_to_trigger_mib"], 3)
    delta_dirty_wb = round(
        (meminfo_summary["Dirty"]["delta_base_to_trigger_mib"] or 0.0)
        + (meminfo_summary["Writeback"]["delta_base_to_trigger_mib"] or 0.0),
        3,
    )
    delta_shmem = meminfo_summary["Shmem"]["delta_base_to_trigger_mib"] or 0.0
    delta_sunreclaim = meminfo_summary["SUnreclaim"]["delta_base_to_trigger_mib"] or 0.0
    delta_pagetables = meminfo_summary["PageTables"]["delta_base_to_trigger_mib"] or 0.0
    delta_cached = meminfo_summary["Cached"]["delta_base_to_trigger_mib"] or 0.0
    delta_buffers = meminfo_summary["Buffers"]["delta_base_to_trigger_mib"] or 0.0
    delta_sreclaim = meminfo_summary["SReclaimable"]["delta_base_to_trigger_mib"] or 0.0
    delta_swap_used = meminfo_summary["SwapUsed"]["delta_base_to_trigger_mib"] or 0.0

    non_reclaimable_accounted_mib = round(
        trig_tree_pss_anon + delta_dirty_wb + delta_shmem + delta_sunreclaim + delta_pagetables,
        3,
    )

    summary = {
        "schema": "oxf-ram-obs-analysis-v2",
        "run_dir": run_dir,
        "preflight_all_passed": preflight.get("all_passed"),
        "ledger_status": ledger.get("status"),
        "ledger_fatal": ledger.get("fatal"),
        "bridge_phase": bridge.get("phase"),
        "bridge_fatal": bridge.get("fatal"),
        "source_elapsed_sec": src_elapsed,
        "last_image_source_ts": last_src_ts,
        "target_last_out_ts": LAST_OUT_TS,
        "reached_last_out": bool(last_src_ts is not None and last_src_ts >= LAST_OUT_TS),
        "covered_late_stage": bool(src_elapsed is not None and src_elapsed >= 250.0),
        "replay_keyframes": rep.get("keyframes"),
        "replay_clouds": rep.get("clouds"),
        "replay_bytes_written": rep.get("bytes_written"),
        "replay_max_bytes": rep.get("max_bytes"),
        "replay_incomplete": rep.get("incomplete"),
        "observer_meta": {
            "controller_exit_code": meta.get("controller_exit_code"),
            "controller_wall_sec": meta.get("controller_wall_sec"),
            "total_wall_sec": meta.get("total_wall_sec"),
            "samples_bytes": meta.get("samples_bytes"),
            "within_10mib_cap": meta.get("samples_bytes", 0) <= 10 * 1024 * 1024,
            "log_cap_hit": meta.get("log_cap_hit"),
            "sample_stats": meta.get("sample_stats"),
            "active_running_ticks": len(active_series),
            "teardown_ticks": [x["idx"] for x in teardown_series],
        },
        "extrema": {
            "trigger_min_mem_available": min_avail_row,
            "max_tree_pss": max_tree_pss_row,
            "first_sparse_map_size": next((x["sparse_map_size"] for x in active_series if x["sparse_map_size"] is not None), None),
            "last_sparse_map_size": next((x["sparse_map_size"] for x in reversed(active_series) if x["sparse_map_size"] is not None), None),
        },
        "meminfo_deltas_mib": meminfo_summary,
        "role_peaks_and_trigger_mib": role_peaks,
        "accounting_base_to_trigger_mib": {
            "mem_available_drop_mib": mem_avail_drop_mib,
            "at_trigger_tree_pss_mib": trig_tree_pss,
            "at_trigger_tree_pss_anon_mib": trig_tree_pss_anon,
            "at_trigger_tree_anonymous_mib": trig_tree_anon,
            "at_trigger_tree_swap_mib": trig_tree_swap,
            "delta_cached_mib": delta_cached,
            "delta_buffers_mib": delta_buffers,
            "delta_sreclaimable_mib": delta_sreclaim,
            "delta_dirty_plus_writeback_mib": delta_dirty_wb,
            "delta_shmem_mib": delta_shmem,
            "delta_sunreclaim_mib": delta_sunreclaim,
            "delta_pagetables_mib": delta_pagetables,
            "delta_swap_used_mib": delta_swap_used,
            "non_reclaimable_accounted_mib": non_reclaimable_accounted_mib,
            "residual_drop_minus_nonreclaimable_mib": round(mem_avail_drop_mib - non_reclaimable_accounted_mib, 3),
            "residual_drop_minus_tree_pss_mib": round(mem_avail_drop_mib - trig_tree_pss, 3),
            "post_exit_mem_available_recovery_mib": meminfo_summary["MemAvailable"]["delta_trigger_to_post_mib"],
            "post_exit_cached_delta_mib": meminfo_summary["Cached"]["delta_trigger_to_post_mib"],
        },
        "stages_active_only": {
            "early_0_150s": early_stats,
            "late_150s_plus": late_stats,
            "all_active": full_stats,
        },
    }

    summary_path = os.path.join(out_dir, "ram_obs_analysis.json")
    with open(summary_path, "w", encoding="utf-8") as sf:
        json.dump(summary, sf, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
