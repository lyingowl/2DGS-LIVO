"""Pair fixed40 metrics from two completed D02 training arms."""
import csv
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.slam_pose_r3.run_batch import write_json
from scripts.slam_pose_r4.paired import publication_count
from scripts.slam_pose_r5.evaluate import identities, table


def compare(base_dir, edge_dir):
    publications = publication_count(base_dir, edge_dir)
    views = identities()
    arms = {}
    scores = []
    pixel_counts = []
    for key, arm in (("base", base_dir), ("edge", edge_dir)):
        directory = arm / "eval_stage2_m3dgr"
        metrics = table(directory, views)
        with (directory / "per_image.csv").open() as f:
            rows = sorted(csv.DictReader(f), key=lambda r: int(r["fixed_ordinal"]))
        outside = [float(row["psnr_outside_box"]) for row in rows]
        pixels = [int(row["outside_box_valid_pixels"]) for row in rows]
        assert all(math.isfinite(x) for x in outside) and all(x > 0 for x in pixels)
        pixel_counts.append(pixels)
        m = json.loads((directory / "stage2_m3dgr_arm_summary.json").read_text())
        scores.append({"full": metrics["psnr"], "outside": outside})
        arms[key] = {"full_mean_db": statistics.mean(metrics["psnr"]), "outside_mean_db": statistics.mean(outside),
                     "ssim": statistics.mean(metrics["ssim"]), "lpips": statistics.mean(metrics["lpips"]),
                     "median_iter_s": m["throughput"]["median_iter_s"], "iteration": m["terminal_iteration"]}
    if pixel_counts[0] != pixel_counts[1]:
        raise ValueError("outside-box masks have different denominators")
    deltas = {}
    for metric in ("full","outside"):
        d = [b-a for a,b in zip(scores[0][metric],scores[1][metric])]
        deltas[metric] = {"mean_db": statistics.mean(d), "median_db": statistics.median(d),
                          "wins": sum(x>0 for x in d), "ties": d.count(0), "per_ordinal_db": d}
    return {"frames": len(views), "matched_publications": publications, "arms": arms, "delta": deltas,
            "met": deltas["outside"]["mean_db"] > 0 and deltas["full"]["mean_db"] >= 0}


if __name__ == "__main__":
    base, edge, out = map(Path, sys.argv[1:])
    write_json(out, compare(base, edge))
