"""Audit the R5 lower PSNR quintile using saved CPU-side evidence only."""
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import sobel
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.slam_pose_r5.evaluate import OUT, OFF, SCORES, identities, table
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import SEQUENCES
from scripts.stage2_m3dgr.eval_stage2_m3dgr import _dilate_box_mask
from utils.traj_bridge import w2c_to_world_body


def totals(rows):
    inside = sum(r["inside_sse"] for r in rows)
    total = inside + sum(r["outside_sse"] for r in rows)
    return {"frames": len(rows), "inside_sse": inside, "total_sse": total,
            "inside_share": inside / total,
            "area_share": sum(r["box_px"] for r in rows) / sum(r["pixels"] for r in rows),
            "median_time_to_train_s": float(np.median([r["nearest_dt_s"] for r in rows])),
            "median_distance_to_time_neighbor_m": float(np.median([r["neighbor_m"] for r in rows]))}


def background_edges(boxes, gt_dir):
    """Measure outside-box edge error on all eight saved, quantized panel renders."""
    results = []
    for path in sorted((SCORES["off"] / "panels").glob("rep_*_fixed_*.png")):
        i = int(path.stem.split("_")[-1])
        gt = np.load(gt_dir / f"fixed_{i:02d}.npy")
        h, w = gt.shape[:2]
        canvas = np.asarray(Image.open(path).convert("RGB"))
        assert np.array_equal(canvas[:, :w], gt)
        pred = canvas[:, w+6:2*w+6]
        err = np.mean((gt.astype(float) - pred.astype(float))**2, axis=2)
        gray = gt @ np.array([0.299, 0.587, 0.114])
        grad = np.hypot(sobel(gray, axis=0), sobel(gray, axis=1))
        outside = ~_dilate_box_mask(h, w, boxes[i])
        indices = np.flatnonzero(outside)
        n = len(indices) // 5
        strongest = indices[np.argsort(grad.ravel()[indices], kind="stable")[-n:]]
        results.append({"ordinal": i, "n_edge": n, "n_outside": len(indices),
                        "edge_sse": err.ravel()[strongest].sum(), "outside_sse": err[outside].sum()})
    assert len(results) == 8
    return {"panels": results, "area_share": sum(r["n_edge"] for r in results)/sum(r["n_outside"] for r in results),
            "error_share": sum(r["edge_sse"] for r in results)/sum(r["outside_sse"] for r in results)}


def main():
    views = identities()
    table(SCORES["off"], views)
    seq = SEQUENCES["d02"]
    manifest = json.loads((seq["input_dir"] / "fixed40_eval_manifest.json").read_text())
    boxes = {r["fixed_ordinal"]: r["boxes"] for r in json.loads(seq["eval_boxes"].read_text())["rows"]}
    with (SCORES["off"] / "per_image.csv").open() as f:
        metrics = {int(r["fixed_ordinal"]): r for r in csv.DictReader(f)}
    train = np.loadtxt(OFF / "model/trajectory_raw_odom.tum")
    with (OFF / "model/frame_lifecycle.csv").open() as f:
        train_ts = {float(r["header_ts"]) for r in csv.DictReader(f)
                    if r["split"] == "train" and int(r["n_updates"]) > 0}
    assert len(train) == len(train_ts) and set(train[:, 0]) == train_ts
    rows = []
    for v in views:
        i = v["fixed_ordinal"]
        r = metrics[i]
        pos, quat = w2c_to_world_body(np.array(v["w2c"])[:3,:3].T, np.array(v["w2c"])[:3,3],
                                     np.array(manifest["T_lidar_camera"]), "imu_fastlivo",
                                     np.array(manifest["T_imu_lidar"]))
        neighbor = train[np.argmin(abs(train[:,0] - v["derived_header_sec"]))]
        angle = (Rotation.from_quat(quat).inv() * Rotation.from_quat(neighbor[4:])).magnitude()
        pixels = v["height"] * v["width"]
        n = int(r["box_pixels"])
        mask = _dilate_box_mask(v["height"], v["width"], boxes[i])
        assert int(mask.sum()) == n and pixels - n == int(r["outside_box_valid_pixels"])
        inside = n * 10**(-float(r["psnr_inside_box"]) / 10) if n else 0.0
        outside = (pixels - n) * 10**(-float(r["psnr_outside_box"]) / 10)
        assert math.isclose(inside + outside, pixels * 10**(-float(r["psnr"]) / 10), rel_tol=2e-5)
        rows.append(dict(ordinal=i, psnr=float(r["psnr"]), box_px=n, pixels=pixels,
                         inside_sse=inside, outside_sse=outside, inside_share=inside/(inside+outside),
                         nearest_dt_s=abs(neighbor[0]-v["derived_header_sec"]),
                         neighbor_m=float(np.linalg.norm(pos-neighbor[1:4])), neighbor_deg=float(np.degrees(angle))))
    rows.sort(key=lambda r: (r["psnr"], r["ordinal"]))
    groups = {k:totals(g) for k,g in (("worst8",rows[:8]),("other32",rows[8:]),("all40",rows))}
    (OUT / "worst_frame_audit.json").write_text(json.dumps({"groups":groups, "per_frame":rows, "outside_edges":background_edges(boxes, seq["gt_dir"])},indent=2))
    # Show the ground truth for every selected frame; archived renders exist for only some.
    sheet = Image.new("RGB",(4*320,2*284),"white")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",16)
    for rank, r in enumerate(rows[:8]):
        i=r["ordinal"]
        im=Image.fromarray(np.load(seq["gt_dir"] / f"fixed_{i:02d}.npy"))
        panel=ImageDraw.Draw(im)
        for box in boxes[i]:
            panel.rectangle(tuple(box[:4]),outline="#ffc400",width=2)
        x,y=(rank%4)*320,(rank//4)*284
        sheet.paste(im,(x,y+42))
        draw.text((x+5,y+4), f"第 {i:02d} 帧   {r['psnr']:.2f} dB", fill="black",font=font)
        draw.text((x+5,y+22), f"框区面积 {r['box_px']/r['pixels']:.0%}，平方误差占比 {r['inside_share']:.0%}", fill="black",font=font)
    sheet.save(OUT/"worst8_gt.png")
    print(json.dumps(groups,indent=2))


if __name__ == "__main__":
    main()
