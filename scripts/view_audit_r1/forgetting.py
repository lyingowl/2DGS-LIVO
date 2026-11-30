"""Join archived training lifecycle, replay selections, and leaving-view PSNR."""

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/graduation"
RUNS = {
    "d02": ROOT / "output/graduation/edge_map_r1/d02_base",
    "oxford": ROOT / "output/graduation/slam_pose_r1/oxf_fix_bdg_pose",
}


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def index(rows, key):
    result = {}
    for row in rows:
        value = key(row)
        check(value not in result, f"Duplicate key {value}")
        result[value] = row
    return result


def event_key(row):
    return int(row["iteration"]), int(row["frame_uid"])


def analyze(run):
    # These files share one runtime UID namespace. Hash and source time verify
    # the independent ingestion and snapshot ledgers before correlating metrics.
    frames = index(
        [row for row in read_csv(run / "model/frame_lifecycle.csv") if row["split"] == "train"],
        lambda row: int(row["frame_uid"]),
    )
    probes = index(
        [row for row in read_jsonl(run / "frame_identity_probe.jsonl")
         if row["event"] == "frame" and row["split"] == "train"],
        lambda row: row["uid"],
    )
    events = read_csv(run / "model/frame_lifecycle_events.csv")
    selected = index([row for row in events if row["event"] == "selected"], event_key)
    optimized = index([row for row in events if row["event"] == "optimized"], event_key)
    exits = index([row for row in events if row["event"] == "exit"], lambda row: int(row["frame_uid"]))
    snapshots = index(read_jsonl(run / "model/sched_b2_leave_snapshots.jsonl"), lambda row: row["uid"])
    draws = index(read_csv(run / "history_replay_log.csv"), lambda row: (int(row["iteration"]), int(row["uid"])))
    paired_path = run / "eval_stage2_m3dgr/forgetting_per_frame.csv"
    pairs = index(read_csv(paired_path), lambda row: int(row["uid"])) if paired_path.exists() else {}
    check(frames.keys() == probes.keys(), "Lifecycle and identity probe frame sets differ")
    check(exits.keys() == snapshots.keys() and pairs.keys() <= snapshots.keys(), "Eviction frame sets differ")
    if paired_path.exists():
        check(pairs.keys() == snapshots.keys(), "Incomplete paired forgetting data")
    check(draws.keys() == selected.keys() and optimized.keys() <= selected.keys(), "Selection keys differ")

    picks_by_uid = defaultdict(list)
    updates_by_uid = defaultdict(list)
    replay_picks_by_uid = defaultdict(list)
    for (iteration, uid), row in draws.items():
        check(float(row["source_ts"]) == float(frames[uid]["header_ts"]), f"Replay source timestamp differs for {uid}")
        picks_by_uid[uid].append(iteration)
        if (iteration, uid) in optimized:
            updates_by_uid[uid].append(optimized[iteration, uid])
        if row["replay"] == "True":
            check(uid in exits and row["in_provider_window"] == "False", f"Unexpected replay for {uid}")
            replay_picks_by_uid[uid].append(iteration)

    endpoint_iteration = max(iteration for iteration, _ in draws)
    result = []
    for uid, frame in sorted(frames.items()):
        probe = probes[uid]
        check(frame["image_md5"] == probe["image_md5"] and frame["run_id"] == probe["run_id"]
              and float(frame["header_ts"]) == probe["header_ts"], f"Frame identity differs for {uid}")
        replay_picks = sorted(replay_picks_by_uid[uid])
        replay_updates = [iteration for iteration in replay_picks if (iteration, uid) in optimized]
        n_updates = len(updates_by_uid[uid])
        check(n_updates == int(frame["n_updates"]) and len(picks_by_uid[uid]) == int(frame["n_selections"]),
              f"Lifecycle counts differ for {uid}")
        row = {
            "run_id": frame["run_id"], "uid": uid, "image_md5": frame["image_md5"],
            "source_ts": frame["header_ts"], "exit_reason": frame["exit_reason"],
            "entry_iteration": frame["entry_iter"], "first_selection_iteration": frame["first_sel_iter"],
            "last_selection_iteration": max(picks_by_uid[uid], default=None),
            "last_update_iteration": max((int(event["iteration"]) for event in updates_by_uid[uid]), default=None),
            "total_selections": len(picks_by_uid[uid]), "total_updates": n_updates,
            "exit_iteration": None, "updates_at_lifecycle_exit": None, "updates_after_lifecycle_exit": None,
            "leave_snapshot_iteration": None, "snapshot_offer_updates": None,
            "eviction_seq": None, "oxford_source_uid": None, "in_replay_pool_at_offer": None,
            "first_replay_pick_iteration": min(replay_picks, default=None),
            "last_replay_update_iteration": max(replay_updates, default=None),
            "replay_selections": len(replay_picks), "replay_updates": len(replay_updates),
            "psnr_leave_db": None, "terminal_iteration": endpoint_iteration,
            "psnr_final_db": None, "forgetting_db": None, "paired_psnr_status": "still_in_window",
        }
        if uid in snapshots:
            snap = snapshots[uid]
            exit_event = exits[uid]
            exit_updates = int(exit_event["n_updates_at_exit"])
            check(snap["image_md5"] == frame["image_md5"]
                  and snap["source_ts"] == float(frame["header_ts"]), f"Snapshot identity differs for {uid}")
            after_exit = [int(event["iteration"]) for event in updates_by_uid[uid]
                          if int(event["event_seq"]) > int(exit_event["event_seq"])]
            check(sorted(after_exit) == replay_updates and len(after_exit) == n_updates - exit_updates,
                  f"Post-exit updates differ from optimized replay draws for {uid}")
            check(all(iteration > snap["leave_iteration"] for iteration in replay_picks),
                  f"Replay selection predates the leave measurement for {uid}")
            row.update(
                exit_iteration=int(exit_event["iteration"]), updates_at_lifecycle_exit=exit_updates,
                updates_after_lifecycle_exit=len(after_exit), leave_snapshot_iteration=snap["leave_iteration"],
                snapshot_offer_updates=snap["updates_at_leave"], eviction_seq=snap["eviction_seq"],
                oxford_source_uid=snap["oxford_source_uid"], in_replay_pool_at_offer=snap["in_pool_at_leave"],
                psnr_leave_db=snap["psnr_leave"], paired_psnr_status="terminal_per_frame_unavailable",
            )
        if uid in pairs:
            pair = pairs[uid]
            check(int(pair["eviction_seq"]) == row["eviction_seq"]
                  and int(pair["leave_iteration"]) == row["leave_snapshot_iteration"]
                  and int(pair["terminal_iteration"]) == endpoint_iteration
                  and float(pair["psnr_leave"]) == row["psnr_leave_db"]
                  and int(pair["replays_after_leave"]) == len(replay_picks),
                  f"Archived evaluation identity differs for {uid}")
            final = float(pair["psnr_final"])
            delta = row["psnr_leave_db"] - final
            check(abs(delta - float(pair["delta_forget_db"])) < 1e-9, f"Archived delta differs for {uid}")
            row.update(psnr_final_db=final, forgetting_db=delta, paired_psnr_status="paired")
        result.append(row)
    return result


def report(label, rows):
    evicted = [row for row in rows if row["eviction_seq"] is not None]
    paired = [row for row in evicted if row["forgetting_db"] is not None]
    median_replay = statistics.median(row["replay_updates"] for row in evicted)
    print(f"{label}: training {len(rows)}, evicted {len(evicted)}, paired {len(paired)}")
    print(f"  selections {sum(r['total_selections'] for r in rows)}, updates {sum(r['total_updates'] for r in rows)}")
    print(f"  replay selections {sum(r['replay_selections'] for r in evicted)}, "
          f"replay updates {sum(r['replay_updates'] for r in evicted)}")
    for group_name, group in (
        ("all", evicted),
        ("zero replay updates", [row for row in evicted if row["replay_updates"] == 0]),
        (f"positive replay updates up to median ({median_replay})",
         [row for row in evicted if 0 < row["replay_updates"] <= median_replay]),
        (f"replay updates above median ({median_replay})",
         [row for row in evicted if row["replay_updates"] > median_replay]),
    ):
        if not group:
            print(f"  {group_name}: n=0")
            continue
        values = [row["forgetting_db"] for row in group if row["forgetting_db"] is not None]
        print(f"  {group_name}: n={len(group)}, "
              f"leave PSNR mean={statistics.mean(r['psnr_leave_db'] for r in group):.3f} dB, "
              f"exit updates median={statistics.median(r['updates_at_lifecycle_exit'] for r in group):g}")
        if values:
            print(f"    delta mean={statistics.mean(values):.3f}, median={statistics.median(values):.3f}, "
                  f"worsened={sum(value > 0 for value in values)}, range={min(values):.3f} to {max(values):.3f}")


def report_oxford_endpoint(run, rows):
    path = run / "eval_oxf_pose_r1/oxf_pose_r1_summary.json"
    with path.open(encoding="utf-8") as stream:
        summary = json.load(stream)["forgetting"]
    evicted = [row for row in rows if row["eviction_seq"] is not None]
    delta = summary["delta_forget_db"]
    check(summary["status"] == "ok"
          and summary["n_snapshots_logged"] == summary["n_snapshots_evaluated"] == delta["count"] == len(evicted)
          and all(row["terminal_iteration"] == summary["terminal_iteration"] for row in evicted)
          and abs(summary["psnr_leave_mean"] - statistics.mean(row["psnr_leave_db"] for row in evicted)) < 1e-9,
          "Oxford archive summary does not match the leave snapshot cohort")
    print(f"  Archived paired aggregate for {len(evicted)} frames: "
          f"delta mean={delta['mean']:.3f}, median={delta['median']:.3f}, p90={delta['p90']:.3f} dB")


def main():
    for label, run in RUNS.items():
        rows = analyze(run)
        path = OUTPUT / f"view_audit_r1_forgetting_{label}.csv"
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        report(label, rows)
        if label == "oxford":
            report_oxford_endpoint(run, rows)


if __name__ == "__main__":
    main()
