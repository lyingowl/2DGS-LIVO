"""Check the pose attempt ledger against the SLAM counters and selected training frames."""
import csv
import json
from collections import Counter
from pathlib import Path


def summarize(run_dir: Path) -> dict:
    model = run_dir / "model"
    health = json.loads((model / "slam_health_summary.json").read_text())
    with (model / "frame_lifecycle_events.csv").open() as f:
        selected = {
            (int(row["iteration"]), int(row["frame_uid"])): float(row["header_ts"])
            for row in csv.DictReader(f) if row["event"] == "selected" and row["split"] == "train"
        }

    seen = set()
    accepted = Counter()
    reasons = Counter()
    errors = 0
    with (run_dir / "pose_attempts.jsonl").open() as f:
        for line in f:
            row = json.loads(line)
            uid = row["uid"]
            key = (row["iteration"], uid)
            if key in seen or key not in selected or selected[key] != row["source_ts"]:
                raise ValueError(f"duplicate or unmatched training attempt: {key}")
            seen.add(key)
            reason = row["reject_reason"]
            if row["accepted"] is True and reason is None:
                accepted[uid] += 1
            elif row["accepted"] is False and reason == "refiner_error":
                errors += 1
            elif row["accepted"] is False and reason:
                reasons[reason] += 1
            else:
                raise ValueError(f"inconsistent attempt result at {key}")
    counts = {"attempts": len(seen), "accepted": sum(accepted.values()),
              "rejected": sum(reasons.values()), "errors": errors}
    expected = {k: health["refine_" + k] for k in counts}
    if not seen or counts != expected:
        raise ValueError(f"trace counts {counts} differ from training summary {expected} or trace empty")
    return {**counts, "attempted_frames": len({uid for _, uid in seen}),
            "accepted_frames": len(accepted), "accepts_by_uid": dict(sorted(accepted.items())),
            "reject_reasons": dict(reasons)}
