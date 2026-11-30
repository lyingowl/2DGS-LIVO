"""Evaluate the effect of backend depth on D02 at common source timestamps."""
import csv
import json
import sys
from decimal import Decimal
from itertools import zip_longest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.slam_pose_r2.compare_pair import compare, read_rows
from scripts.slam_pose_r3.run_batch import write_json


def publication_count(depth, rgb):
    count = 0
    with (depth / "bag_provenance.jsonl").open() as a, (rgb / "bag_provenance.jsonl").open() as b:
        for count, (old, new) in enumerate(zip_longest(a, b), start=1):
            if old is None or new is None:
                raise ValueError(f"publication counts differ at row {count}")
            x, y = json.loads(old), json.loads(new)
            x.pop("run_id")
            y.pop("run_id")
            if x != y:
                raise ValueError(f"publication differs at row {count}")
    if not count:
        raise ValueError("missing bag publications")
    return count


def train_images(arm):
    with (arm / "model/frame_lifecycle.csv").open() as f:
        return {format(float(row["header_ts"]), ".9f"): row["image_md5"]
                for row in csv.DictReader(f) if row["split"] == "train"}


def score(depth, rgb, out):
    count = publication_count(depth, rgb)
    pair = compare("d02", depth, rgb)
    a, b = [read_rows(d / "model/trajectory_raw_odom.tum") for d in (depth, rgb)]
    images_a, images_b = train_images(depth), train_images(rgb)
    for stamp in pair["common_source_timestamps"]:
        ts = Decimal(stamp)
        if a[ts].split()[1:] != b[ts].split()[1:]:
            raise ValueError(f"raw poses differ at {stamp}")
        if not images_a.get(stamp) or images_a[stamp] != images_b.get(stamp):
            raise ValueError(f"training images differ at {stamp}")
    valid = pair["gt_matches"] >= 3
    rmse = {arm: value["on_common_source_timestamps"]["refined"]["ate_trans_m"]["rmse"]
            for arm, value in pair["arms"].items()}
    pair.update(matched_publications=count, reference_arm="depth_weight_0.1",
                candidate_arm="depth_weight_0", ate_status="measured" if valid else "not_measured",
                rgb_minus_depth_rmse_m=rmse["candidate"] - rmse["baseline"] if valid else None)
    write_json(out, pair)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: paired.py DEPTH_ARM RGB_ARM OUT_JSON")
    score(*map(Path, sys.argv[1:]))
