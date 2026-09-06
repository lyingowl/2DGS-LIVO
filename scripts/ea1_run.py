"""E-A1（plan.md §9.15 阶段 2 + §9.13.1 裁判追加项）：语义路径完整实验 —— 单脚本主流水线。

步骤：
  1. YOLOv8n-pose 推理 run_003 kf150--299 全部 150 帧（conf=0.25, imgsz=640）
  2. bbox→mask（统一裁剪 [0,319]×[0,239] 含端点），两变体：dilate 5px（A）/ 0px（B）
  3. S3_D01_train iter1000 重渲染 → residual mask（S3.1 口径 q=0.7,dil=5,abs=0）
  4. combined = residual AND semantic（A/B），保存 150×4 掩码 PNG
  5. 评估：t3_eval_mask.py（2D P/R）+ eb1_eval_edge.py（edge R1）+ 汇总
  6. 强制项：a) 逐帧 semantic∩residual 比例 CSV（150 行，突出静止人帧）
     b) kf240 类 FN 放大/缓解（GT 框内 residual/semantic/combined 覆盖率）
     c) dilation A vs B 对照（与 2D/edge 评估同数据）
  7. ea1_summary.json

体素评估单独运行 scripts/ea1_run_voxel.py。

运行（gs_env, CUDA）：
  conda run --no-capture-output -n gs_env python -B scripts/ea1_run.py
"""
import csv
import json
import subprocess
import sys
import time
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np
import torch
import cv2
from PIL import Image

import train_slam as ts
from gaussian_renderer import render
from scene.gaussian_model import GaussianModel
from replay_bridge import _keyframe_to_camera

MODEL_DIR = REPO / 'output/S3_D01_train'
ITER = 1000
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
LABELS = REPO / 'output/stage3_annotation/frames'
OUT = REPO / 'output/ea1'
WEIGHTS = REPO / 'output/ra1_pilot/yolov8n-pose.pt'
CONF, IMGSZ = 0.25, 640
START_KF, N_FRAMES = 150, 150
W, H = 320, 240
RES_Q, RES_DIL, RES_ABS = 0.7, 5, 0.0
STATIC_HUMAN_KFS = {240, 250, 260, 270, 280}


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def boxes_to_mask(boxes, w=W, h=H):
    """统一裁剪约定（强制项 4）：像素索引 clamp 到 [0, W-1]×[0, H-1] 含端点."""
    mask = np.zeros((h, w), dtype=np.uint8)
    for (x0, y0, x1, y1) in boxes:
        x0c, y0c = int(max(0.0, np.floor(x0))), int(max(0.0, np.floor(y0)))
        x1c, y1c = int(min(w - 1, np.ceil(x1))), int(min(h - 1, np.ceil(y1)))
        if x1c >= x0c and y1c >= y0c:
            cv2.rectangle(mask, (x0c, y0c), (x1c, y1c), 1, -1)
    return mask.astype(bool)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for sub in ('semantic_d5', 'semantic_d0', 'combined_d5', 'combined_d0'):
        (OUT / 'yolo_masks' / sub).mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # ---------- 1. YOLO 150 帧 ----------
    from ultralytics import YOLO
    model = YOLO(str(WEIGHTS))
    print(f'[ea1] model={model.__class__.__name__} conf={CONF} imgsz={IMGSZ}', flush=True)

    all_boxes = {}
    yolo_time = 0.0
    for kf in range(START_KF, START_KF + N_FRAMES):
        npz = KF_DIR / f'{kf:06d}.npz'
        if not npz.exists():
            print(f'[ea1] MISSING npz kf{kf}'); continue
        img = np.asarray(np.load(npz, allow_pickle=False)['image'], dtype=np.uint8)
        t = time.time()
        res = model.predict(img, conf=CONF, imgsz=IMGSZ, verbose=False)[0]
        yolo_time += time.time() - t
        dets = []
        for i in range(len(res.boxes)):
            x0, y0, x1, y1 = res.boxes.xyxy[i].cpu().numpy().tolist()
            dets.append([float(x0), float(y0), float(x1), float(y1),
                         float(res.boxes.conf[i])])
        all_boxes[kf] = dets
    print(f'[ea1] YOLO done: 150 frames, {yolo_time:.1f}s', flush=True)

    # ---------- 2. semantic masks (A=dil5, B=dil0) ----------
    sem_masks = {}
    for kf, dets in all_boxes.items():
        boxes = [d[:4] for d in dets]
        m = boxes_to_mask(boxes)
        sem_masks[kf] = m
        m5 = cv2.dilate(m.astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0
        Image.fromarray((m5.astype(np.float32) * 255).astype(np.uint8)).save(
            OUT / 'yolo_masks/semantic_d5' / f'kf{kf:06d}.png')
        Image.fromarray((m.astype(np.float32) * 255).astype(np.uint8)).save(
            OUT / 'yolo_masks/semantic_d0' / f'kf{kf:06d}.png')
    (OUT / 'yolo_boxes_kf.json').write_text(json.dumps(
        {str(k): v for k, v in all_boxes.items()}, indent=1))

    # ---------- 3. residual 150 帧 (S3.1 口径) + 4. combined ----------
    ply = MODEL_DIR / 'point_cloud' / f'iteration_{ITER}' / 'point_cloud.ply'
    assert ply.exists(), ply
    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(str(ply))
    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    print(f'[ea1] loaded {gaussians.get_xyz.shape[0]} Gaussians from {ply}', flush=True)

    rows = []
    kf240_detail = None
    for kf in range(START_KF, START_KF + N_FRAMES):
        rec = np.load(KF_DIR / f'{kf:06d}.npz', allow_pickle=True)
        recd = {k: rec[k] for k in rec.files}
        cam = _keyframe_to_camera(recd, cam_id=0, replay_index=kf)
        cam.image = torch.from_numpy(np.asarray(recd['image'], dtype=np.float32) / 255.0
                                     ).permute(2, 0, 1).cuda()
        with torch.no_grad():
            out = render(cam, gaussians, pipe, bg)
        residual_map = torch.mean(torch.abs(out['render'] - cam.image), dim=0)
        res_mask, res_thr = ts._build_residual_dynamic_mask(
            residual_map, RES_Q, RES_DIL, RES_ABS)
        res_np = res_mask.cpu().numpy()
        sem = sem_masks[kf]
        sem5 = cv2.dilate(sem.astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0
        comb5 = res_np & sem5
        comb0 = res_np & sem
        for key, arr in (('combined_d5', comb5), ('combined_d0', comb0)):
            Image.fromarray((arr.astype(np.float32) * 255).astype(np.uint8)).save(
                OUT / 'yolo_masks' / key / f'kf{kf:06d}.png')

        inter = res_np & sem
        in_box_residual_px = int(inter.sum())
        in_box_residual_mean = float(residual_map[sem].mean().item()) if sem.any() else None
        row = {'kf': kf, 'static_human': int(kf in STATIC_HUMAN_KFS),
               'residual_px': int(res_np.sum()), 'semantic_px': int(sem.sum()),
               'semantic_d5_px': int(sem5.sum()),
               'intersection_px': in_box_residual_px,
               'intersection_ratio_of_residual': round(
                   in_box_residual_px / max(1, int(res_np.sum())), 4),
               'intersection_ratio_of_semantic': round(
                   in_box_residual_px / max(1, int(sem.sum())), 4),
               'combined5_px': int(comb5.sum()), 'combined0_px': int(comb0.sum()),
               'mean_residual_in_semantic': (round(in_box_residual_mean, 4)
                                             if in_box_residual_mean is not None else None),
               'residual_threshold': round(float(res_thr), 4)}
        rows.append(row)

        # 强制项 b：kf240 类 FN 放大/缓解
        if kf == 240:
            import json as _json
            js = LABELS / 'kf000240_rgb.json'
            shapes = _json.loads(js.read_text())['shapes']
            pts = np.asarray(shapes[0]['points'], dtype=np.float32)
            x0, y0 = max(0, int(min(pts[:, 0]))), max(0, int(min(pts[:, 1])))
            x1, y1 = min(W - 1, int(max(pts[:, 0]))), min(H - 1, int(max(pts[:, 1])))
            gt = np.zeros((H, W), dtype=bool); gt[y0:y1 + 1, x0:x1 + 1] = True
            kf240_detail = {'kf': 240, 'gt_box': [int(x0), int(y0), int(x1), int(y1)],
                            'gt_px': int(gt.sum()),
                            'residual_cov': round(float((res_np & gt).sum()) / max(1, gt.sum()), 4),
                            'semantic_cov': round(float((sem_masks[240] & gt).sum()) / max(1, gt.sum()), 4),
                            'combined_cov': round(float((comb5 & gt).sum()) / max(1, gt.sum()), 4),
                            'gt_iou_residual': None, 'gt_iou_semantic': None,
                            'gt_iou_combined': None}
            def bbox_iou(m):
                ys, xs = np.where(m)
                if len(xs) == 0:
                    return 0.0
                x0m, y0m, x1m, y1m = xs.min(), ys.min(), xs.max(), ys.max()
                iw = max(0, min(x1, x1m) - max(x0, x0m) + 1)
                ih = max(0, min(y1, y1m) - max(y0, y0m) + 1)
                inter = iw * ih
                area_g = (x1 - x0 + 1) * (y1 - y0 + 1)
                area_m = (x1m - x0m + 1) * (y1m - y0m + 1)
                union = area_g + area_m - inter
                return round(inter / union, 4) if union else 0.0
            kf240_detail['gt_iou_residual'] = bbox_iou(res_np & gt)
            kf240_detail['gt_iou_semantic'] = bbox_iou(sem_masks[240] & gt)
            kf240_detail['gt_iou_combined'] = bbox_iou(comb5 & gt)
        if (kf - START_KF) % 25 == 0:
            print(f'[ea1] frame {kf - START_KF + 1}/{N_FRAMES} kf{kf}: '
                  f'res={row["residual_px"]} sem={row["semantic_px"]} '
                  f'inter={row["intersection_px"]}', flush=True)

    with open(OUT / 'semantic_residual_intersection.csv', 'w', newline='') as f:
        wtr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wtr.writeheader()
        for r in rows:
            wtr.writerow(r)

    # ---------- 5. 评估 2D + edge (A/B 两变体) ----------
    eval2d, evaledge = {}, {}
    for variant, comb_dir in (('d5', 'combined_d5'), ('d0', 'combined_d0')):
        o2 = OUT / f'eval_2d_ea1_{variant}.json'
        subprocess.run([sys.executable, '-B', 'scripts/t3_eval_mask.py',
                        '--pred_dir', str(OUT / 'yolo_masks' / comb_dir),
                        '--labels', str(LABELS), '--out', str(o2)], check=True)
        oe = OUT / f'eval_edge_ea1_{variant}.json'
        subprocess.run([sys.executable, '-B', 'scripts/eb1_eval_edge.py',
                        '--pred_dir', str(OUT / 'yolo_masks' / comb_dir),
                        '--labels', str(LABELS), '--out', str(oe)], check=True)
        eval2d[variant] = json.loads(o2.read_text())
        evaledge[variant] = json.loads(oe.read_text())

    summary = {
        'script': 'ea1_run', 'date': time.strftime('%Y-%m-%d'),
        'git_note': 'E-A1 protocol docs/stage3/ea1_protocol.md',
        'model': {'residual': f'{MODEL_DIR} iter{ITER}', 'yolo': str(WEIGHTS),
                  'residual_params': {'quantile': RES_Q, 'dilate': RES_DIL, 'abs': RES_ABS},
                  'conf': CONF, 'imgsz': IMGSZ},
        'clip_convention': 'pixel indices clamped to [0,319]x[0,239] inclusive (mandate #4)',
        'wall_time_s': round(time.time() - t0, 1),
        'eval_2d': {v: {'pooled': eval2d[v]['pooled'],
                        'pooled_dynamic_only': eval2d[v]['pooled_dynamic_only'],
                        'static_frame_fp_pixels': eval2d[v]['static_frame_fp_pixels']}
                    for v in eval2d},
        'eval_edge': {v: {'pooled_dynamic_only': evaledge[v]['pooled_dynamic_only'],
                          'pooled_all': evaledge[v]['pooled_all_frames']} for v in evaledge},
        'mandate_1_intersection': {'csv': str(OUT / 'semantic_residual_intersection.csv'),
                                   'static_human_rows': [r for r in rows
                                                         if r['static_human']]},
        'mandate_2_kf240': kf240_detail,
        'mandate_3_dilation': {'d5': eval2d['d5']['pooled'], 'd0': eval2d['d0']['pooled']},
    }
    (OUT / 'ea1_summary.json').write_text(json.dumps(summary, indent=2, default=str))
    print(f'[ea1] summary -> {OUT}/ea1_summary.json (wall {summary["wall_time_s"]}s)', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
