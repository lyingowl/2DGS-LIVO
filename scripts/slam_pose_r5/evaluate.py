"""Re-score the archived D02 map with pose refinement off, then pair three fixed40 tables."""
import csv
import hashlib
import json
import math
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.slam_qual_r1.run_slam_qual_r1 import _ros_env
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import SEQUENCES

BASE = ROOT / "output/graduation"
OFF = BASE / "slam_pose_r1/d02_fix_bdg"
OUT = BASE / "slam_pose_r5"
SCORES = {"off": OUT / "off", "depth": BASE / "slam_pose_r3/d02_fixed/eval_stage2_m3dgr",
          "rgb": BASE / "slam_pose_r4/d02_rgb/eval_stage2_m3dgr"}
METRICS = ("psnr", "ssim", "lpips")


def load(path):
    return json.loads(path.read_text())


def identities():
    directory = SEQUENCES["d02"]["input_dir"]
    manifest = load(directory / "fixed40_eval_manifest.json")
    split = load(directory / "identity_split.json")
    views = sorted(manifest["cameras"], key=lambda r: r["fixed_ordinal"])
    test = {r["source_ns"]: r for r in split["records"] if r["fixed40"] and r["split"] == "test"}
    if len(views) != 40 or len(test) != 40 or len({v["source_ns"] for v in views}) != 40:
        raise ValueError("incomplete fixed40 identities")
    for i, view in enumerate(views):
        rec = test[view["source_ns"]]
        if view["fixed_ordinal"] != i or any(
            rec[k] != view[k] for k in ("frame_index", "fixed_ordinal", "record_index", "w2c")
        ) or any(view[k] != manifest["calibration"][k] for k in ("width", "height", "cx", "cy", "fx", "fy")):
            raise ValueError(f"fixed40 camera mismatch at {i}")
    return views


def table(folder, views):
    with (folder / "per_image.csv").open() as f:
        rows = sorted(csv.DictReader(f), key=lambda r: int(r["fixed_ordinal"]))
    if len(rows) != 40:
        raise ValueError(f"incomplete results in {folder}")
    for row, view in zip(rows, views):
        if any(int(row[k]) != view[k] for k in ("frame_index", "record_index", "fixed_ordinal")):
            raise ValueError(f"mismatched fixed40 frame in {folder}")
    summary = load(folder / "stage2_m3dgr_arm_summary.json")
    if summary["hard_stops"] or summary["leak_audit"]["leaks_detected"] or summary["leak_audit"]["status"] != "clean":
        raise ValueError(f"failed arm gates in {folder}")
    scores = {k: [float(r[k]) for r in rows] for k in METRICS}
    for k, values in scores.items():
        if not all(map(math.isfinite, values)) or not math.isclose(statistics.mean(values), summary["fixed40"][k+"_mean"]):
            raise ValueError(f"inconsistent {k} scores in {folder}")
    return scores


def main():
    t0 = time.monotonic()
    views = identities()
    OUT.mkdir(exist_ok=False, parents=True)
    cmd = [sys.executable, str(ROOT / "scripts/stage2_m3dgr/eval_stage2_m3dgr.py"), "--arm", "d02_fix_bdg",
           "--run-dir", str(OFF), "--max-gaussians", "183206", "--out-dir", str(SCORES["off"])]
    (OUT / "command.json").write_text(json.dumps(cmd, indent=2))
    with (OUT / "eval.log").open("x") as log:
        subprocess.run(cmd, cwd=ROOT, env=_ros_env(), stdout=log, stderr=subprocess.STDOUT, check=True)
    scores = {a: table(d, views) for a, d in SCORES.items()}
    result = {"denominator": len(views), "means": {a: {k: statistics.mean(v) for k, v in s.items()}
               for a, s in scores.items()}, "paired_off_minus_on": {}}
    for arm in ("depth", "rgb"):
        delta = [a-b for a, b in zip(scores["off"]["psnr"], scores[arm]["psnr"])]
        result["paired_off_minus_on"][arm] = {"mean_db": statistics.mean(delta), "median_db": statistics.median(delta),
                                              "wins": sum(d>0 for d in delta), "ties": delta.count(0)}
    result["manifest_sha256"] = hashlib.sha256((SEQUENCES["d02"]["input_dir"] / "fixed40_eval_manifest.json").read_bytes()).hexdigest()
    result["elapsed_sec"] = round(time.monotonic()-t0, 3)
    (OUT / "comparison.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
