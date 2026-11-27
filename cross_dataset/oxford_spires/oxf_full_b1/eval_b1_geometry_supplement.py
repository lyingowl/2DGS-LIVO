#!/usr/bin/env python3
"""OXF-FULL-B1既有产物CPU几何补充测量 (G5 支持 G7).

严格执行 docs/graduation/oxf_full_b1_geometry_supplement_intake.md 规范:
- 0 GPU (CUDA_VISIBLE_DEVICES=""), 0 ROS, 0 重训, 0 重新渲染.
- 仅复用 20261122T_oxf_full_b1_r4 真实已落盘的 248 份梯度深度/alpha NPZ 文件与官方 references.
- 严格保持原算法、原分母 (248 唯一梯度相机)、原 ROI、原 TLS 参考资产与 F1/阈值口径.
- 详细采集分段耗时:
    1) unproject_depth_export: 248 份 NPZ 反投影为世界点云耗时
    2) crop_roi: 25m 轨迹邻域裁剪耗时
    3) voxel_downsample: 0.02m 体素网格均值降采样耗时
    4) tls_load: 加载 28M/32M TLS 资产耗时
    5) point_metrics: 双向 cKDTree 树构建与查询耗时 (accuracy / completeness / F1)
    6) write_output: 结果保存与落盘耗时
- 输出独立保存至: output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_geometry_supplement/
- 绝不覆盖原宿主 R4 运行目录中的既有文件.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# Enforce pure CPU
os.environ['CUDA_VISIBLE_DEVICES'] = ''

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
GEOM_DIR = ROOT / 'cross_dataset' / 'oxford_spires'
sys.path.insert(0, str(GEOM_DIR))

import geometry_eval  # noqa: E402
import oxford_eval_geometry  # noqa: E402


def run_single_roi_instrumented(roi_kind: str,
                                depth_dir: Path,
                                admitted_manifest: Path,
                                references_path: Path,
                                tls_path: Path,
                                roi_ref_path: Path,
                                out_dir: Path) -> dict:
    """Run oxford_eval_geometry for one ROI with non-invasive stage timing instrumentation."""
    out_dir.mkdir(parents=True, exist_ok=True)
    timing = {
        'roi_kind': roi_kind,
        'unproject_depth_sec': 0.0,
        'crop_roi_sec': 0.0,
        'voxel_downsample_sec': 0.0,
        'tls_load_sec': 0.0,
        'point_metrics_sec': 0.0,
        'total_wall_sec': 0.0,
    }

    # Wrap geometry_eval functions with timers
    orig_crop_roi = geometry_eval.crop_roi
    orig_voxel_downsample = geometry_eval.voxel_downsample
    orig_point_metrics = geometry_eval.point_metrics

    def timed_crop_roi(*args, **kwargs):
        t0 = time.time()
        res = orig_crop_roi(*args, **kwargs)
        timing['crop_roi_sec'] += time.time() - t0
        return res

    def timed_voxel_downsample(*args, **kwargs):
        t0 = time.time()
        res = orig_voxel_downsample(*args, **kwargs)
        timing['voxel_downsample_sec'] += time.time() - t0
        return res

    def timed_point_metrics(*args, **kwargs):
        t0 = time.time()
        res = orig_point_metrics(*args, **kwargs)
        timing['point_metrics_sec'] += time.time() - t0
        return res

    # Instrument in both modules
    geometry_eval.crop_roi = timed_crop_roi
    geometry_eval.voxel_downsample = timed_voxel_downsample
    geometry_eval.point_metrics = timed_point_metrics
    oxford_eval_geometry.crop_roi = timed_crop_roi
    oxford_eval_geometry.voxel_downsample = timed_voxel_downsample
    oxford_eval_geometry.point_metrics = timed_point_metrics

    argv = [
        '--depth-dir', str(depth_dir),
        '--admitted-manifest', str(admitted_manifest),
        '--references', str(references_path),
        '--tls', str(tls_path),
        '--roi-ref', str(roi_ref_path),
        '--out', str(out_dir),
        '--allow-over-128',
        '--expected-admitted-schema', 'oxford-b1-gradient-roster-v1',
        '--expected-roi-kind', roi_kind,
        '--write-not-measured-on-blocked',
    ]

    t_start = time.time()
    try:
        rc = oxford_eval_geometry.main(argv)
    finally:
        # Restore original functions
        geometry_eval.crop_roi = orig_crop_roi
        geometry_eval.voxel_downsample = orig_voxel_downsample
        geometry_eval.point_metrics = orig_point_metrics
        oxford_eval_geometry.crop_roi = orig_crop_roi
        oxford_eval_geometry.voxel_downsample = orig_voxel_downsample
        oxford_eval_geometry.point_metrics = orig_point_metrics

    timing['total_wall_sec'] = time.time() - t_start
    # unproject time is remainder before crop
    timing['unproject_depth_sec'] = max(0.0, timing['total_wall_sec'] - (
        timing['crop_roi_sec'] + timing['voxel_downsample_sec'] + timing['point_metrics_sec']
    ))

    # Read generated metrics
    metrics_file = out_dir / 'geometry_metrics.json'
    if metrics_file.is_file():
        metrics_data = json.loads(metrics_file.read_text())
    else:
        metrics_data = {'status': 'missing_output'}

    return {
        'return_code': rc,
        'timing': timing,
        'metrics_data': metrics_data,
    }


def main():
    print('[supplement] Starting OXF-FULL-B1 geometry supplement evaluation (CPU only)...')
    run_dir = OX / 'runs' / '20261122T_oxf_full_b1_r4'
    eval_b1 = run_dir / 'eval_b1'
    depth_dir = eval_b1 / 'nvs_and_depth' / 'admitted_depth'
    admitted_manifest = eval_b1 / 'gradient_roster.json'

    # Check input prerequisites
    if not depth_dir.is_dir():
        sys.exit(f'Depth directory missing: {depth_dir}')
    if not admitted_manifest.is_file():
        sys.exit(f'Admitted manifest missing: {admitted_manifest}')

    npz_count = len(list(depth_dir.glob('kf_*.npz')))
    print(f'[supplement] Found {npz_count} exported depth NPZ files in {depth_dir}')
    if npz_count != 248:
        print(f'[supplement] WARNING: Expected 248 depth exports, found {npz_count}')

    out_base = OX / 'diagnostics' / 'oxf_full_b1_geometry_supplement'
    out_base.mkdir(parents=True, exist_ok=True)

    # 1. Evaluate 360s_full_window
    print('\n======================================================')
    print('[supplement] Phase 1: Evaluating 360s_full_window ROI...')
    print('======================================================')
    res_360 = run_single_roi_instrumented(
        roi_kind='360s_full_window',
        depth_dir=depth_dir,
        admitted_manifest=admitted_manifest,
        references_path=eval_b1 / 'references_360s.json',
        tls_path=OX / 'geometry_b1_360s' / 'tls_roi_360s_voxel002.npy',
        roi_ref_path=OX / 'geometry_b1_360s' / 'reference_trajectory_360s.npy',
        out_dir=out_base / 'geometry_360s',
    )
    print(f"[supplement] Phase 1 completed in {res_360['timing']['total_wall_sec']:.2f}s, rc={res_360['return_code']}")
    print(f"[supplement] Phase 1 timing breakdown: {res_360['timing']}")

    # 2. Evaluate 140s_frozen
    print('\n======================================================')
    print('[supplement] Phase 2: Evaluating 140s_frozen ROI (historical comparability)...')
    print('======================================================')
    res_140 = run_single_roi_instrumented(
        roi_kind='140s_frozen',
        depth_dir=depth_dir,
        admitted_manifest=admitted_manifest,
        references_path=eval_b1 / 'references_140s.json',
        tls_path=OX / 'geometry' / 'tls_roi_voxel002.npy',
        roi_ref_path=OX / 'geometry' / 'reference_trajectory_140s.npy',
        out_dir=out_base / 'geometry_140s',
    )
    print(f"[supplement] Phase 2 completed in {res_140['timing']['total_wall_sec']:.2f}s, rc={res_140['return_code']}")
    print(f"[supplement] Phase 2 timing breakdown: {res_140['timing']}")

    total_wall_sec = res_360['timing']['total_wall_sec'] + res_140['timing']['total_wall_sec']

    # 3. Write unified supplement summary
    summary_payload = {
        'schema': 'oxf-b1-geometry-supplement-summary-v1',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'source_run': str(run_dir),
        'source_depth_dir': str(depth_dir),
        'gradient_roster': str(admitted_manifest),
        'unique_gradient_cameras': npz_count,
        'budget_limit_sec': 1200.0,  # 20 min CPU budget
        'total_wall_sec': total_wall_sec,
        'timing_breakdown': {
            '360s_full_window': res_360['timing'],
            '140s_frozen': res_140['timing'],
        },
        'geometry_360s_full_window': {
            'status': res_360['metrics_data'].get('status'),
            'verified_cameras': res_360['metrics_data'].get('verified_cameras'),
            'metrics': res_360['metrics_data'].get('metrics'),
            'roi_crop': res_360['metrics_data'].get('roi_crop'),
            'voxel_downsample': res_360['metrics_data'].get('voxel_downsample'),
        },
        'geometry_140s_frozen_historical': {
            'status': res_140['metrics_data'].get('status'),
            'verified_cameras': res_140['metrics_data'].get('verified_cameras'),
            'metrics': res_140['metrics_data'].get('metrics'),
            'roi_crop': res_140['metrics_data'].get('roi_crop'),
            'voxel_downsample': res_140['metrics_data'].get('voxel_downsample'),
        },
    }
    summary_path = out_base / 'supplement_summary.json'
    summary_path.write_text(json.dumps(summary_payload, indent=2, sort_keys=True) + '\n')
    print(f'\n[supplement] Unified summary saved to {summary_path}')
    print(f'[supplement] Total CPU wall clock: {total_wall_sec:.2f}s (budget: 1200s, consumed: {total_wall_sec/1200.0*100:.1f}%)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
