"""Summarize existing wall-clock samples. Run from the repository root."""
import csv
from pathlib import Path
from statistics import mean

RUNS = {
    "D02": "edge_map_r1/d02_base",
    "Oxford": "slam_pose_r1/oxf_fix_bdg_pose",
}
FIELDS = (
    "data_wait_sec", "render_loss_sec", "backward_sec", "densify_merge_sec",
    "optimizer_step_sec", "dynamic_prune_sec", "iter_total_sec", "sub_raster_sec",
)


def main():
    for scene, run in RUNS.items():
        model = Path("output/graduation") / run / "model"
        with (model / "loss_log.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        selected = [r for r in rows if int(r["skipped"]) == 0]
        print(scene, len(selected), "completed samples /", len(rows), "logged")
        for field in FIELDS:
            values = [float(row[field]) for row in selected]
            print(field, round(1000 * mean(values), 3), "ms, nonzero", sum(v != 0 for v in values))
        with (model / "fps_log.csv").open() as stream:
            windows = list(csv.DictReader(stream))
        print("window wait ms range", min(float(r["data_wait_ms_mean"]) for r in windows),
              max(float(r["data_wait_ms_mean"]) for r in windows), "windows", len(windows))


if __name__ == "__main__":
    main()
