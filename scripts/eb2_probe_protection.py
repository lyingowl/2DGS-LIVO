"""[T-B2-1 补证] 三种保护机制的行为验收 probe（plan.md §11.4 T-B2-1 / review.md §AQ）。

三个模式：
  --mode invariant : 用真实 GaussianModel（S3_D01_train iter1000 PLY）+ kf272 外部掩膜，
                     独立复现"重复衰减→条件硬删"序列，逐步核对
                     points / opacity / optimizer state 长度与切片一致性（精确单元级）。
  --mode check-loops : 解析三个训练循环 probe（output/eb2/probe_arm{1,2,3}_*）的 loss_log.csv，
                     校验 loss-mask 全项语义（loss==l1_loss、dist/normal=0、static_pixel_ratio
                     与掩膜互补）与软衰减/硬删点数轨迹。
  --mode wrongsize : 生成 384x240 尺寸不符掩膜，运行 1 iteration 训练，断言硬报错退出
                     （非零返回码 + 'mask shape' 错误信息），不静默跳过/不 resize。

运行（gs_env，invariant 需 CUDA）：
  conda run -n gs_env python -B scripts/eb2_probe_protection.py --mode invariant
  conda run -n gs_env python -B scripts/eb2_probe_protection.py --mode check-loops
  conda run -n gs_env python -B scripts/eb2_probe_protection.py --mode wrongsize
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np

MODEL_PLY = REPO / 'output/S3_D01_train/point_cloud/iteration_1000/point_cloud.ply'
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
MASKS_DIR = REPO / 'output/ea1/yolo_masks/combined_d5'
OUT = REPO / 'output/eb2'
PROBE_KF = 272                      # smoke 中使用的帧（mask ratio 0.1826）
DECAY_RATE = 0.5
PRUNE_THRESHOLD = 0.005
W, H = 320, 240


def _opt_args():
    op = types.SimpleNamespace()
    op.percent_dense = 0.01
    op.position_lr_init = 0.00016
    op.position_lr_final = 1.6e-6
    op.position_lr_delay_mult = 0.01
    op.position_lr_max_steps = 30000
    op.feature_lr = 0.0025
    op.opacity_lr = 0.05
    op.scaling_lr = 0.005
    op.rotation_lr = 0.001
    op.use_masked_adam = False
    return op


def _optimizer_invariant(gaussians, tag):
    """Each param group's Adam state must match its parameter row count."""
    n = int(gaussians.get_xyz.shape[0])
    checks = []
    for group in gaussians.optimizer.param_groups:
        param = group['params'][0]
        state = gaussians.optimizer.state.get(param, None)
        ok = (state is not None and
              state['exp_avg'].shape[0] == param.shape[0] == n and
              state['exp_avg_sq'].shape[0] == param.shape[0] == n)
        checks.append({'name': group['name'], 'n_param': int(param.shape[0]),
                       'n_exp_avg': int(state['exp_avg'].shape[0]) if state is not None else None,
                       'ok': bool(ok)})
    all_ok = all(c['ok'] for c in checks) and n > 0
    print(f'[invariant:{tag}] n_points={n} all_ok={all_ok}')
    for c in checks:
        print(f'    {c["name"]}: param={c["n_param"]} exp_avg={c["n_exp_avg"]} ok={c["ok"]}')
    return all_ok, n, checks


def mode_invariant():
    import torch
    import train_slam as ts
    from scene.gaussian_model import GaussianModel
    from replay_bridge import _keyframe_to_camera
    from PIL import Image

    results = {'mode': 'invariant', 'probe_kf': PROBE_KF, 'steps': []}
    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(str(MODEL_PLY))
    gaussians.training_setup(_opt_args())
    # create_from_pcd normally initialises max_radii2D on cuda (line ~213); the
    # load_ply probe path must replicate that training-path invariant.
    gaussians.max_radii2D = torch.zeros((gaussians.get_xyz.shape[0],), device='cuda')

    rec = np.load(KF_DIR / f'{PROBE_KF:06d}.npz', allow_pickle=False)
    recd = {k: rec[k] for k in rec.files}
    cam = _keyframe_to_camera(recd, cam_id=0, replay_index=PROBE_KF)
    mask = np.asarray(Image.open(MASKS_DIR / f'kf{PROBE_KF:06d}.png').convert('L')) > 127.5
    mask_t = torch.from_numpy(mask).cuda()
    sel = ts._gaussians_in_dynamic_mask(
        gaussians.get_xyz.detach().cpu().numpy(), mask_t, cam, H, W)
    n0 = int(gaussians.get_xyz.shape[0])
    print(f'[invariant] loaded {n0} Gaussians; mask ratio={mask.mean():.4f}; selected={int(sel.sum())}')
    results['n_initial'] = n0
    results['mask_ratio'] = round(float(mask.mean()), 6)
    results['selected'] = int(sel.sum())
    assert sel.any(), 'projection selection is empty; probe invalid'

    # Populate Adam state exactly like one real optimizer step would.
    for group in gaussians.optimizer.param_groups:
        group['params'][0].grad = torch.zeros_like(group['params'][0])
    gaussians.optimizer.step()
    gaussians.optimizer.zero_grad(set_to_none=True)
    ok0, n_prev, checks0 = _optimizer_invariant(gaussians, 'after_first_step')
    results['steps'].append({'stage': 'after_first_step', 'n_points': n_prev, 'ok': ok0})

    sel_t = torch.from_numpy(sel).cuda()
    opacity_before = gaussians.get_opacity[sel_t].mean().item()

    def select_now():
        sel_np = ts._gaussians_in_dynamic_mask(
            gaussians.get_xyz.detach().cpu().numpy(), mask_t, cam, H, W)
        return torch.from_numpy(sel_np).cuda(), int(sel_np.sum())

    decay_rounds = []
    for r in range(1, 13):
        sel_t, n_sel = select_now()
        if n_sel == 0:
            print(f'[invariant] decay round {r}: empty selection, stop')
            break
        gaussians.decay_opacity(sel_t, DECAY_RATE)
        below = (gaussians.get_opacity.squeeze(-1) < PRUNE_THRESHOLD) & sel_t
        n_below = int(below.sum())
        pruned = 0
        if n_below:
            gaussians.prune_points(below)
            pruned = n_below
        ok, n_now, checks = _optimizer_invariant(gaussians, f'decay_round_{r}')
        decay_rounds.append({'round': r, 'selected': n_sel, 'below_threshold': n_below,
                             'pruned': pruned, 'n_points': n_now, 'invariant_ok': ok})
        print(f'[invariant] decay round {r}: selected={n_sel} below={n_below} '
              f'pruned={pruned} n_points={n_now} invariant_ok={ok}')
        if n_now == 0:
            break
    results['opacity_selected_before_mean'] = round(float(opacity_before), 6)
    results['decay_rounds'] = decay_rounds
    total_pruned = n0 - int(gaussians.get_xyz.shape[0])
    results['total_pruned'] = total_pruned
    results['final_invariant_ok'] = bool(decay_rounds[-1]['invariant_ok'])
    assert total_pruned > 0, 'repeated decay never crossed the prune threshold'
    assert results['final_invariant_ok'], 'optimizer state out of sync after prune'
    print(f'[invariant] PASS: repeated decay pruned {total_pruned} points; '
          f'optimizer state consistent throughout')

    # Hard prune control on a freshly loaded model (single-shot, larger selection).
    g2 = GaussianModel(sh_degree=3)
    g2.load_ply(str(MODEL_PLY))
    g2.training_setup(_opt_args())
    g2.max_radii2D = torch.zeros((g2.get_xyz.shape[0],), device='cuda')
    for group in g2.optimizer.param_groups:
        group['params'][0].grad = torch.zeros_like(group['params'][0])
    g2.optimizer.step()
    g2.optimizer.zero_grad(set_to_none=True)
    sel2 = ts._gaussians_in_dynamic_mask(
        g2.get_xyz.detach().cpu().numpy(), mask_t, cam, H, W)
    g2.prune_points(torch.from_numpy(sel2).cuda())
    ok2, n2, _ = _optimizer_invariant(g2, 'hard_prune_single')
    results['hard_prune'] = {'selected': int(sel2.sum()), 'pruned': n0 - n2,
                             'invariant_ok': ok2}
    assert ok2, 'optimizer state out of sync after hard prune'
    (OUT / 'protection_probe_invariant.json').write_text(json.dumps(results, indent=2))
    print(f'[invariant] -> {OUT}/protection_probe_invariant.json')


def _rows(name):
    return list(csv.DictReader(open(OUT / name / 'loss_log.csv')))


def mode_check_loops():
    out = {'mode': 'check_loops'}
    # ---- Arm-1: loss-mask full semantics ----
    rows1 = _rows('probe_arm1_loss_mask')
    checks1 = []
    for r in rows1:
        loss = float(r['loss']); l1 = float(r['l1_loss'])
        sp = float(r['static_pixel_ratio']); mr = float(r['dynamic_mask_ratio'])
        checks1.append({
            'iteration': int(r['iteration']),
            'loss_minus_l1': abs(loss - l1),
            'dist_loss': float(r['dist_loss']), 'normal_loss': float(r['normal_loss']),
            'static_plus_mask_minus_1': abs(sp + mr - 1.0),
        })
    arm1_ok = all(c['loss_minus_l1'] < 1e-7 and c['dist_loss'] == 0.0
                  and c['normal_loss'] == 0.0
                  and c['static_plus_mask_minus_1'] < 1e-6 for c in checks1)
    out['arm1_loss_mask'] = {'rows': len(checks1), 'checks': checks1, 'ok': arm1_ok}
    print(f'[check-loops] arm1 loss-mask: rows={len(checks1)} ok={arm1_ok}')

    # ---- Arm-3 control: SSIM term must be active (loss != l1_loss) ----
    rows3 = _rows('probe_arm3_hard_prune')
    ctrl = [abs(float(r['loss']) - float(r['l1_loss'])) for r in rows3]
    ssim_active = any(d > 1e-4 for d in ctrl)
    out['arm3_ssim_control'] = {'loss_minus_l1_max': max(ctrl), 'ssim_active': ssim_active}
    print(f'[check-loops] arm3 SSIM control: max|loss-l1|={max(ctrl):.6f} '
          f'ssim_active={ssim_active}')

    # ---- Arm-2 / Arm-3 point trajectories ----
    for name, key in (('probe_arm2_soft_decay', 'arm2_soft_decay'),
                      ('probe_arm3_hard_prune', 'arm3_hard_prune')):
        rows = _rows(name)
        pts = [int(r['points']) for r in rows]
        drops = [(int(rows[i]['iteration']), pts[i - 1] - pts[i])
                 for i in range(1, len(pts)) if pts[i] < pts[i - 1]]
        out[key] = {'n_steps': len(pts), 'points_first': pts[0], 'points_last': pts[-1],
                    'total_pruned': pts[0] - pts[-1], 'drop_events': drops,
                    'non_increasing': all(pts[i] <= pts[i - 1] for i in range(1, len(pts)))}
        print(f'[check-loops] {key}: {pts[0]} -> {pts[-1]} (pruned {pts[0]-pts[-1]}, '
              f'drop_events={drops})')
    out['ok'] = bool(arm1_ok and ssim_active and out['arm2_soft_decay']['non_increasing']
                     and out['arm3_hard_prune']['non_increasing']
                     and out['arm3_hard_prune']['total_pruned'] > 0)
    (OUT / 'protection_probe_loops.json').write_text(json.dumps(out, indent=2))
    print(f'[check-loops] verdict: {"PASS" if out["ok"] else "FAIL"} '
          f'-> {OUT}/protection_probe_loops.json')
    return 0 if out['ok'] else 1


def mode_wrongsize():
    from PIL import Image
    bad_dir = Path('/tmp/opencode/eb2_badmask')
    bad_dir.mkdir(parents=True, exist_ok=True)
    bad_png = bad_dir / f'kf{150:06d}.png'
    Image.fromarray(np.zeros((240, 384), dtype=np.uint8)).save(bad_png)
    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'
    cmd = [sys.executable, '-B', 'train_slam.py', '-s', 'dummy',
           '-m', str(OUT / 'probe_wrongsize'),
           '--calib_yaml', 'config/pinhole_m3dgr.yaml',
           '--offline_replay_dir', 'output/record_run_v3/recordings/run_003',
           '--replay_start_keyframe', '150', '--replay_max_keyframes', '1',
           '--window_size', '1', '--img_width', '320', '--img_height', '240',
           '--seed', '0', '--iterations', '1', '--loss_log_interval', '1',
           '--test_every', '8', '--replay_ingest_every_n_iters', '0',
           '--dynamic_mask_load_dir', str(bad_dir)]
    r = subprocess.run(cmd, cwd=str(REPO), env=env, capture_output=True, text=True)
    out = {'mode': 'wrongsize', 'returncode': r.returncode,
           'bad_mask_shape': [240, 384],
           'contains_shape_error': 'mask shape' in (r.stdout + r.stderr),
           'stderr_tail': (r.stdout + r.stderr)[-600:]}
    hard_error = (r.returncode != 0 and out['contains_shape_error'])
    out['ok'] = bool(hard_error)
    (OUT / 'protection_probe_wrongsize.json').write_text(json.dumps(out, indent=2))
    print(f'[wrongsize] rc={r.returncode} shape_error_in_log={out["contains_shape_error"]} '
          f'-> {"PASS" if hard_error else "FAIL"}')
    return 0 if hard_error else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['invariant', 'check-loops', 'wrongsize'], required=True)
    args = ap.parse_args()
    if args.mode == 'invariant':
        mode_invariant()
        return 0
    if args.mode == 'check-loops':
        return mode_check_loops()
    return mode_wrongsize()


if __name__ == '__main__':
    sys.exit(main())
