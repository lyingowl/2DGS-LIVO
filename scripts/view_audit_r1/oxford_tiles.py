"""Explore terminal map support on official Oxford in23, using archived depth on CPU."""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cross_dataset.oxford_spires import oxford_eval_run as evaluator

EVAL = ROOT / "output/graduation/slam_pose_r1/oxf_fix_bdg_pose/eval_oxf_pose_r1"
DATA = EVAL / "nvs_and_depth"
RESULT = ROOT / "docs/graduation/view_audit_r1_oxford_tiles.csv"
TILE = 8
WIDTH, HEIGHT = evaluator.VIRTUAL_WIDTH, evaluator.VIRTUAL_HEIGHT
COLS, ROWS = WIDTH // TILE, HEIGHT // TILE


def training_points(path):
    with np.load(path) as camera:
        depth = camera["depth"][2::4, 2::4]
        alpha = camera["alpha"][2::4, 2::4]
        y, x = np.nonzero(np.isfinite(depth) & (depth > 0) & (alpha >= 0.5))
        z = depth[y, x]
        k, pose = camera["K"], camera["Twc"]
        rays = np.column_stack(((4*x+2-k[0, 2])/k[0, 0], (4*y+2-k[1, 2])/k[1, 1], np.ones_like(z)))
        return (rays * z[:, None]) @ pose[:3, :3].T + pose[:3, 3]


def tile_depth(points, w2c):
    local = points @ w2c[:3, :3].T + w2c[:3, 3]
    x, y, z = local[local[:, 2] > 0.01].T
    u = evaluator.VIRTUAL_FX*x/z + evaluator.VIRTUAL_CX
    v = evaluator.VIRTUAL_FY*y/z + evaluator.VIRTUAL_CY
    inside = (u >= 0) & (u < WIDTH) & (v >= 0) & (v < HEIGHT)
    index = v[inside].astype(int)//TILE*COLS + u[inside].astype(int)//TILE
    depths = np.full(ROWS*COLS, np.inf)
    np.minimum.at(depths, index, z[inside])
    return depths


def main():
    summary = json.loads((DATA / "summary.json").read_text())
    manifest = json.loads(Path(summary["manifest"]).read_text())
    references = json.loads((EVAL / "references_360s.json").read_text())
    training = summary["admitted_export"]["entries"]
    assert len({item["uid"] for item in training}) == len(training) == 248
    assert {item["uid"] for item in training}.isdisjoint(e["uid"] for e in manifest["entries"])
    points = [training_points(row["npz"]) for row in training]
    rows = []
    for entry in manifest["entries"]:
        if entry["split"] != "in":
            continue
        w2c = evaluator._pose_w2c(entry["c2w_official_cv"], references)
        depths = np.array([tile_depth(p, w2c) for p in points])
        nearest = depths.min(axis=0)
        counts = (np.isfinite(depths) & (depths <= 1.10 * nearest)).sum(axis=0)
        gt, _ = evaluator._resample_official_to_virtual(entry)
        pred = np.asarray(Image.open(DATA / "renders" / ('in_' + entry["uid"] + '.png')).convert("RGB")) / 255.
        error = ((pred - gt.numpy().transpose(1, 2, 0))**2).reshape(ROWS,TILE,COLS,TILE,3).mean(axis=(1,3,4)).ravel()
        record = {"source_uid": entry["uid"]}
        for name, mask in (("0", counts == 0), ("1", counts == 1), ("2plus", counts >= 2)):
            record["tiles_" + name] = int(mask.sum())
            record["sum_tile_mse_" + name] = float(error[mask].sum())
        rows.append(record)
    assert len(rows) == 23
    with RESULT.open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for name in ("0", "1", "2plus"):
        n = sum(r["tiles_" + name] for r in rows)
        print(name, n, sum(r["sum_tile_mse_" + name] for r in rows)/n)


if __name__ == "__main__":
    main()
