#!/usr/bin/env python3
"""中期报告定性图素材渲染：同一窗口、同一随机种子下“无保护 / 损失屏蔽”两模型对比。

输入模型由以下命令训练（离线回放 run_003 第150帧起60帧，7000 次迭代，seed 0）：
  output/midterm_qual/w150_base  —— 不屏蔽
  output/midterm_qual/w150_mask  —— 额外 --exclude_dynamic_from_rgb_loss
输出：output/midterm_qual/renders/<kf>_{gt,base,mask,dmask}.png 及 per_frame.csv
用法：/home/zcyf/anaconda3/envs/gs_env/bin/python docs/midterm/figures/render_qual.py
"""
import csv
import os
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))
from eval_floater_montage import load_gaussians, camera_for_kf, make_pipeline, to_uint8  # noqa: E402
from gaussian_renderer import render  # noqa: E402

REPLAY = REPO / "output/record_run_v3/recordings/run_003"
MODELS = {"base": REPO / "output/midterm_qual/w150_base", "mask": REPO / "output/midterm_qual/w150_mask"}
MASKS = REPO / "output/ea1/yolo_masks/combined_d5"
OUT = REPO / "output/midterm_qual/renders"
START, N, TEST_EVERY = 150, 60, 8


def psnr(a, b, m=None):
    d = (a - b) ** 2
    if m is not None:
        if m.sum() == 0:
            return float("nan")
        d = d[m]
    mse = float(d.mean())
    return 10 * np.log10(1.0 / max(mse, 1e-10))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pipe = make_pipeline()
    bg = torch.zeros(3, device="cuda")
    gs = {k: load_gaussians(str(v), 7000)[0] for k, v in MODELS.items()}
    rows = []
    for i in range(N):
        kf = START + i
        split = "test" if (i + 1) % TEST_EVERY == 0 else "train"
        cam = camera_for_kf(str(REPLAY / "keyframes"), kf)
        gt = cam.image.permute(1, 2, 0).cpu().numpy()
        Image.fromarray(to_uint8(gt)).save(OUT / f"{kf}_gt.png")
        mp = MASKS / f"kf{kf:06d}.png"
        dm = (np.array(Image.open(mp)) > 0) if mp.exists() else np.zeros(gt.shape[:2], bool)
        if dm.ndim == 3:
            dm = dm[..., 0]
        Image.fromarray((dm * 255).astype(np.uint8)).save(OUT / f"{kf}_dmask.png")
        row = {"kf": kf, "split": split, "dyn_ratio": float(dm.mean())}
        for k, g in gs.items():
            with torch.no_grad():
                img = render(cam, g, pipe, bg)["render"].clamp(0, 1).permute(1, 2, 0).cpu().numpy()
            Image.fromarray(to_uint8(img)).save(OUT / f"{kf}_{k}.png")
            row[f"psnr_{k}"] = psnr(img, gt)
            row[f"psnr_static_{k}"] = psnr(img, gt, ~dm)
        rows.append(row)
    with open(OUT / "per_frame.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("done", len(rows))


if __name__ == "__main__":
    main()
