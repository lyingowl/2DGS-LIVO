"""E-A1 强制项 1（精确版）：逐静止人检测框验证"静止人不产生残差"。

在含静止人帧（kf240/250/260/270/280）上，对 R-A1 用户核验确认为"静止人"的
YOLO 检测框（未匹配 GT 的 dets），单独统计框内：
  mean_residual（平均绝对残差）、residual_frac（>threshold 像素占比）、
  res_mask_cov（S3.1 residual mask 覆盖率）、gt_inside（检测框与参考 GT 交集像素）
并将框内残差与"动态人 GT 框内残差"作对照（同帧）。

运行（gs_env, CUDA）：
  conda run -n gs_env python -B scripts/ea1_verify_static_human.py
"""
import csv
import json
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np
import torch

import train_slam as ts
from gaussian_renderer import render
from scene.gaussian_model import GaussianModel
from replay_bridge import _keyframe_to_camera

MODEL_DIR = REPO / 'output/S3_D01_train'
ITER = 1000
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
LABELS = REPO / 'output/stage3_annotation/frames'
BOXES_JSON = REPO / 'output/ea1/yolo_boxes_kf.json'
OUT = REPO / 'output/ea1'
W, H = 320, 240
RES_Q, RES_DIL, RES_ABS = 0.7, 5, 0.0

# 用户核验（ra1_user_audit_processed_20260904.csv）确认的静止人 det（index 0-基）：
# kf240: [0]=全det(静止人, GT=运动人)  kf250: [1]  kf260: [1] + [2](左缘静止人)
# kf270: [1] (+[2]嵌套uncertain)  kf280: [0]
STATIC_HUMAN_DETS = {
    240: [0], 250: [1], 260: [1, 2], 270: [1], 280: [0],
}

def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def main():
    boxes_all = json.loads(BOXES_JSON.read_text())
    ply = MODEL_DIR / 'point_cloud' / f'iteration_{ITER}' / 'point_cloud.ply'
    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(str(ply))
    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    from t3_eval_mask import rasterize_labelme

    rows = []
    for kf, idxs in STATIC_HUMAN_DETS.items():
        rec = np.load(KF_DIR / f'{kf:06d}.npz', allow_pickle=True)
        recd = {key: rec[key] for key in rec.files}
        cam = _keyframe_to_camera(recd, cam_id=0, replay_index=kf)
        cam.image = torch.from_numpy(np.asarray(recd['image'], dtype=np.float32) / 255.0
                                     ).permute(2, 0, 1).cuda()
        with torch.no_grad():
            out = render(cam, gaussians, pipe, bg)
        residual_map = torch.mean(torch.abs(out['render'] - cam.image), dim=0)
        res_mask, res_thr = ts._build_residual_dynamic_mask(
            residual_map, RES_Q, RES_DIL, RES_ABS)
        ref = rasterize_labelme(LABELS / f'kf{kf:06d}_rgb.json', W, H)

        dets = boxes_all[str(kf)]
        frame_rows = []
        for idx in idxs:
            x0, y0, x1, y1, conf = [float(v) for v in dets[idx]]
            x0c, y0c = int(max(0, np.floor(x0))), int(max(0, np.floor(y0)))
            x1c, y1c = int(min(W - 1, np.ceil(x1))), int(min(H - 1, np.ceil(y1)))
            arr = np.zeros((H, W), dtype=bool)
            arr[y0c:y1c + 1, x0c:x1c + 1] = True
            box = torch.from_numpy(arr).cuda()
            in_box = float(residual_map[box].mean().item())
            frac_above = float((residual_map[box] > res_thr).float().mean().item())
            cov = float((res_mask & box).sum() / box.sum())
            gt_mask = box & torch.from_numpy(ref).cuda()
            rows.append({'kf': kf, 'det_idx': idx, 'conf': round(conf, 3),
                         'box_px': int(box.sum()),
                         'mean_residual': round(in_box, 4),
                         'frac_above_thr': round(frac_above, 4),
                         'res_mask_cov': round(cov, 4),
                         'gt_inside_px': int(gt_mask.sum()),
                         'static_human': 1})
            frame_rows.append(rows[-1])
        # 对照：同帧动态人 GT 框内残差
        ref_t = torch.from_numpy(ref).cuda()
        gt_slice = res_mask & ref_t
        if int(ref.sum()) > 0:
            rows.append({'kf': kf, 'det_idx': 'GT', 'conf': 1.0,
                         'box_px': int(ref.sum()),
                         'mean_residual': round(float(residual_map[ref_t].mean()), 4),
                         'frac_above_thr': round(float((residual_map[ref_t] > res_thr).float().mean()), 4),
                         'res_mask_cov': round(float(gt_slice.sum() / max(1, int(ref.sum()))), 4),
                         'gt_inside_px': int(ref.sum()), 'static_human': 0})
        print(f'kf{kf}: ' + ' | '.join(
            f'box{idx}(c{r["conf"]}) meanR={r["mean_residual"]} fracR={r["frac_above_thr"]} '
            f'covR={r["res_mask_cov"]}' for r in frame_rows), flush=True)

    with open(OUT / 'mandate1_static_box_residual.csv', 'w', newline='') as f:
        wtr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wtr.writeheader()
        wtr.writerows(rows)
    print(f'[ea1-mandate1] -> {OUT}/mandate1_static_box_residual.csv', flush=True)


if __name__ == '__main__':
    main()
