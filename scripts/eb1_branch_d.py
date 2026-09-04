"""[分支D] E-B1 边缘专项处理网格执行器（plan.md §9.11，协议见 docs/stage3/branch_d_protocol.md）。

在 E-B1 dense 训练模型（iter1000）上对 15 帧标注后置提取三种 mask，并对
8 个预注册配置逐一评估：
  bl_repro            基线复现（depth_thr=0.3）
  d1_k3 / d1_k5       D-1 erosion 3×3 / 5×5
  d2_g02/05/10        D-2 稠密深度梯度平滑度过滤 0.2 / 0.5 / 1.0 m/px
  d3_t05 / d3_t10     D-3 depth gate 阈值 0.5 / 1.0 m

每个配置输出：
  - masks/<cfg>/{residual,depth,combined}/kf*.png（t3_extract_masks.py）
  - eval_2d_<cfg>.json（t3_eval_mask.py，15 帧 pooled + per-frame）
  - eval_edge_<cfg>.json（eb1_eval_edge.py，C-B1-3-R1 环内口径，9 dyn 帧）
  - voxel_<cfg>_voxel_map.pkl / voxel_<cfg>_voxel_stats.json（eb1_run_voxel.py，150 帧）
  - voxel_pr_<cfg>.json（t4_eval_voxel_pr.py）
  - branch_d_summary.json（汇总 + 通过线/失败线逐条判定）

运行（gs_env, CUDA）：
  conda run --no-capture-output -n gs_env python -B scripts/eb1_branch_d.py --only bl_repro
  conda run --no-capture-output -n gs_env python -B scripts/eb1_branch_d.py
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

MODEL_DIR = str(REPO / 'output/eb1/training/model')
KF_DIR = str(REPO / 'output/record_run_v3/recordings/run_003/keyframes')
DENSE_DIR = str(REPO / 'output/eb1/dense_depth')
LABELS = str(REPO / 'output/stage3_annotation/frames')
OUT_ROOT = REPO / 'output/eb1/branch_d'

GRID = [
    # cfg, depth_thr, depth_grad_thr, erode_k, 任务
    ('bl_repro', 0.3, 0.0, 0, '基线复现（E-B1 C-B1-2 同参）'),
    ('d1_k3',    0.3, 0.0, 3, 'D-1 erosion 3×3'),
    ('d1_k5',    0.3, 0.0, 5, 'D-1 erosion 5×5'),
    ('d2_g02',   0.3, 0.2, 0, 'D-2 grad 0.2 m/px'),
    ('d2_g05',   0.3, 0.5, 0, 'D-2 grad 0.5 m/px'),
    ('d2_g10',   0.3, 1.0, 0, 'D-2 grad 1.0 m/px'),
    ('d3_t05',   0.5, 0.0, 0, 'D-3 depth_thr 0.5 m'),
    ('d3_t10',   1.0, 0.0, 0, 'D-3 depth_thr 1.0 m'),
]

# 通过线 / 失败线（plan §9.11 原文）
PASS_LINE = {'combined_2d_p': 0.25, 'edge_p': 0.15, 'voxel_p': 0.12}
PASS_LINE_ORIG = {'combined_2d_p': 0.3, 'edge_p': 0.2}
FAIL_LINE = {'combined_2d_p': 0.2, 'combined_2d_r': 0.3}


def run(cmd, cwd=None):
    print('CMD', ' '.join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=str(cwd or REPO))
    if r.returncode != 0:
        raise RuntimeError(f'CMD FAILED ({r.returncode}): {" ".join(cmd)}')
    return r


def eval_2d(cfg):
    out = OUT_ROOT / f'eval_2d_{cfg}.json'
    run([sys.executable, '-B', 'scripts/t3_eval_mask.py',
         '--pred_dir', str(OUT_ROOT / 'masks' / cfg / 'combined'),
         '--labels', LABELS, '--out', str(out)])
    return json.loads(out.read_text())


def eval_edge(cfg):
    out = OUT_ROOT / f'eval_edge_{cfg}.json'
    run([sys.executable, '-B', 'scripts/eb1_eval_edge.py',
         '--pred_dir', str(OUT_ROOT / 'masks' / cfg / 'combined'),
         '--labels', LABELS, '--out', str(out)])
    return json.loads(out.read_text())


def run_voxel(cfg, depth_thr, grad_thr, erode_k):
    run([sys.executable, '-B', 'scripts/eb1_run_voxel.py',
         '--model_dir', MODEL_DIR, '--iteration', '1000',
         '--kf_dir', KF_DIR, '--dense_depth_dir', DENSE_DIR,
         '--start_kf', '150', '--n_frames', '150',
         '--depth_thr', str(depth_thr),
         '--depth_grad_thr', str(grad_thr),
         '--erode_k', str(erode_k),
         '--out_dir', str(OUT_ROOT), '--out_prefix', f'voxel_{cfg}'])
    out = OUT_ROOT / f'voxel_pr_{cfg}.json'
    run([sys.executable, '-B', 'scripts/t4_eval_voxel_pr.py',
         '--voxel_map', str(OUT_ROOT / f'voxel_{cfg}_voxel_map.pkl'),
         '--labels', LABELS, '--out', str(out)])
    return json.loads(out.read_text())


def extract(cfg, depth_thr, grad_thr, erode_k):
    run([sys.executable, '-B', 'scripts/t3_extract_masks.py',
         '--model_dir', MODEL_DIR, '--kf_dir', KF_DIR,
         '--labels', LABELS, '--out_dir', str(OUT_ROOT / 'masks' / cfg),
         '--iteration', '1000',
         '--depth_source', 'dense_lrru', '--dense_depth_dir', DENSE_DIR,
         '--depth_thr', str(depth_thr),
         '--depth_grad_thr', str(grad_thr),
         '--erode_k', str(erode_k)])


def pass_fail_vote(p2d, edge, voxel):
    p = p2d['pooled']['precision']
    r = p2d['pooled']['recall']
    ep = edge['pooled_dynamic_only']['precision']
    vp = voxel['pooled']['precision']
    relaxed = (p >= PASS_LINE['combined_2d_p'] and ep >= PASS_LINE['edge_p']
               and vp >= PASS_LINE['voxel_p'])
    orig = (p >= PASS_LINE_ORIG['combined_2d_p']) and (ep < PASS_LINE_ORIG['edge_p'])
    fail_p = p < FAIL_LINE['combined_2d_p']
    fail_r = r < FAIL_LINE['combined_2d_r']
    return {
        'combined_2d_p': round(p, 4), 'combined_2d_r': round(r, 4),
        'edge_p': round(ep, 4), 'edge_r': round(edge['pooled_dynamic_only']['recall'], 4),
        'voxel_p': round(vp, 4), 'voxel_r': round(voxel['pooled']['recall'], 4),
        'voxel_high_hit': int(voxel['n_high_hit_voxels']),
        'pass_relaxed': bool(relaxed), 'pass_orig': bool(orig),
        'fail_precision': bool(fail_p), 'fail_recall': bool(fail_r),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='', help='run a single cfg (minimal test)')
    args = ap.parse_args()

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    grid = [g for g in GRID if not args.only or g[0] == args.only]
    if not grid:
        print(f'unknown cfg: {args.only} (grid={[g[0] for g in GRID]})', flush=True)
        return 1

    t0 = time.time()
    summary = {'script': 'eb1_branch_d', 'model_dir': MODEL_DIR,
               'depth_source': 'dense_lrru', 'window': 'kf150-299',
               'protocol': 'docs/stage3/branch_d_protocol.md',
               'configs': {}}
    for cfg, depth_thr, grad_thr, erode_k, desc in grid:
        ts = time.time()
        print(f'\n===== cfg {cfg} ({desc}) depth_thr={depth_thr} '
              f'grad_thr={grad_thr} erode_k={erode_k} =====', flush=True)
        extract(cfg, depth_thr, grad_thr, erode_k)
        p2d = eval_2d(cfg)
        edge = eval_edge(cfg)
        voxel = run_voxel(cfg, depth_thr, grad_thr, erode_k)
        vote = pass_fail_vote(p2d, edge, voxel)
        summary['configs'][cfg] = {
            'desc': desc, 'depth_thr': depth_thr,
            'depth_grad_thr': grad_thr, 'erode_k': erode_k,
            'metrics': vote, 'wall_time_s': round(time.time() - ts, 1),
            'static_frame_fp_2d': p2d['static_frame_fp_pixels'],
        }
        print(f'[cfg {cfg}] 2D P={vote["combined_2d_p"]:.4f} R={vote["combined_2d_r"]:.4f} | '
              f'edge P={vote["edge_p"]:.4f} R={vote["edge_r"]:.4f} | '
              f'voxel P={vote["voxel_p"]:.4f} R={vote["voxel_r"]:.4f} '
              f'(high_hit={vote["voxel_high_hit"]}) | pass_orig={vote["pass_orig"]} '
              f'pass_relaxed={vote["pass_relaxed"]} fail_P={vote["fail_precision"]} '
              f'fail_R={vote["fail_recall"]}', flush=True)

    summary['wall_time_s'] = round(time.time() - t0, 1)
    (OUT_ROOT / 'branch_d_summary.json').write_text(json.dumps(summary, indent=2, default=str))
    print(f'\n[branch_d] summary -> {OUT_ROOT}/branch_d_summary.json (wall {summary["wall_time_s"]}s)',
          flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
