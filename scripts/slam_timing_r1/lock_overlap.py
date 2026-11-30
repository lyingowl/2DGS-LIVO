"""Descriptive overlap of the profiled lock requests and recorded cloud writes."""
import argparse
import csv
import json
from pathlib import Path


def overlap(folder):
    with (folder / "profile/profile_attempts.csv").open() as stream:
        iterations = {int(row["iteration"]) for row in csv.DictReader(stream)
                      if row["valid_completion"] in ("True", "1")}
    with (folder / "model/stop_gate/stop_gate.jsonl").open() as stream:
        events = [row for line in stream if (row := json.loads(line))["kind"] == "pointcloud_extend"]
    starts = {row["token"]: row["monotonic_ns"] for row in events if row["stage"] == "started"}
    ends = {row["token"]: row["monotonic_ns"] for row in events if row["stage"] == "completed"}
    assert starts.keys() == ends.keys()
    spans = sorted((start, ends[token]) for token, start in starts.items())
    assert all(start <= end for start, end in spans)
    assert all(left[1] <= right[0] for left, right in zip(spans, spans[1:]))
    waits, overlaps = {}, {}
    with (folder / "r4/events.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            if row["stage"] != "optimizer_sync_completed" or row["iteration"] not in iterations:
                continue
            i = row["iteration"]
            assert i not in waits and not row["contaminated"]
            waits[i] = row["lock_request_to_acquire_ns"]
            begin = row["completion_monotonic_ns"] - row["lock_request_to_completion_ns"]
            end = begin + waits[i]
            overlaps[i] = sum(max(0, min(end, stop) - max(begin, start)) for start, stop in spans)
    assert waits.keys() == iterations
    return {"profile_updates": len(waits), "updates_with_overlap": sum(n > 0 for n in overlaps.values()),
            "wait_sum_ms": sum(waits.values()) / 1e6, "overlap_sum_ms": sum(overlaps.values()) / 1e6}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile_arm", type=Path)
    print(json.dumps(overlap(parser.parse_args().profile_arm), indent=2))
