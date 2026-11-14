#!/usr/bin/env python3
"""GS-Q5 CPU-only, read-only trace of where a 2DGS surfel's in-plane scale
comes from.

This script never imports the CUDA rasterizer, never calls ``torch.cuda``,
never loads the checkpoint into a model and never replays a point cloud.  It
only:

* hashes the source files that own scale initialisation / extension /
  densification,
* extracts the exact function bodies (line ranges + hashes + verbatim text)
  so the report can quote them without transcription drift,
* reads the frozen S4 run configuration (``slam_cfg.json`` / ``cfg_args``),
* records the answers to the Q5 questions with explicit code contact points.

The single question this answers is structural: **is the k-NN neighbourhood
used to initialise the scale of newly extended points built from the new
batch alone, or from the new batch plus the existing map?**  It does not
claim which checkpoint surfel came from which code path; that is explicitly
out of reach of a static trace.
"""
import argparse
import ast
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SOURCE_FILES = {
    'gaussian_model': 'scene/gaussian_model.py',
    'scene_provider': 'scene/__init__.py',
    'simple_knn': 'submodules/simple-knn/simple_knn.cu',
}
GAUSSIAN_FUNCS = (
    'create_from_pcd',
    'extend_xyz',
    'densification_postfix',
    'densify_and_split',
    'densify_and_clone',
    'densify_and_prune',
)
PROVIDER_FUNCS = (
    '_bootstrap',
    '_extend',
    '_process_cloud_lockfree',
    '_deduplicate',
    '_sample_pointcloud',
)
PROVIDER_MODULE_FUNCS = ('_neighbourhood_novel_mask',)


def _sha256_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _function_spans(path, names, *, class_name=None):
    """Return {name: {lineno, end_lineno, sha256, source}} for a source file."""
    text = Path(path).read_text()
    tree = ast.parse(text)
    lines = text.splitlines()

    def visit(node):
        found = {}
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if child.name in names:
                    body = '\n'.join(lines[child.lineno - 1:child.end_lineno]) + '\n'
                    found[child.name] = dict(
                        lineno=child.lineno, end_lineno=child.end_lineno,
                        sha256=_sha256_text(body), source=body)
            elif isinstance(child, ast.ClassDef):
                if class_name is None or child.name == class_name:
                    found.update(visit(child))
            else:
                found.update(visit(child))
        return found

    return visit(tree)


def _grep(pattern, path):
    hits = []
    for number, line in enumerate(Path(path).read_text().splitlines(), 1):
        if re.search(pattern, line):
            hits.append(dict(line=number, text=line.strip()))
    return hits


def _load_json(path):
    return json.loads(Path(path).read_text())


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--slam-cfg', required=True,
        help='S4 main-run ctl_s0/model/slam_cfg.json (read-only)')
    parser.add_argument(
        '--cfg-args', required=True,
        help='S4 main-run ctl_s0/model/cfg_args (read-only)')
    parser.add_argument('--out-json', required=True)
    parser.add_argument('--out-md', required=True)
    args = parser.parse_args(argv)

    files = {key: ROOT / rel for key, rel in SOURCE_FILES.items()}
    for key, path in files.items():
        if not path.is_file():
            raise SystemExit('missing source file %s: %s' % (key, path))

    gaussian = _function_spans(files['gaussian_model'], GAUSSIAN_FUNCS)
    provider = _function_spans(files['scene_provider'], PROVIDER_FUNCS,
                               class_name='PointCloudProvider')
    provider_module = _function_spans(files['scene_provider'],
                                      PROVIDER_MODULE_FUNCS)
    missing = (set(GAUSSIAN_FUNCS) - set(gaussian)) | \
        (set(PROVIDER_FUNCS) - set(provider)) | \
        (set(PROVIDER_MODULE_FUNCS) - set(provider_module))
    if missing:
        raise SystemExit('could not locate functions: %s' % sorted(missing))

    knn_lines = _grep(r'dists\[indices\[idx\]\]|SimpleKNN::knn|boxMeanDist', 
                      files['simple_knn'])
    knn_mean = _grep(r'\(best\[0\] \+ best\[1\] \+ best\[2\]\) / 3\.0f', 
                     files['simple_knn'])
    if not knn_mean:
        raise SystemExit('could not locate the 3-NN mean-distance formula')

    slam_cfg = _load_json(args.slam_cfg)
    cfg_args_text = Path(args.cfg_args).read_text().strip()
    cfg_keys = ('sh_degree', 'source_path', 'model_path', 'white_background',
                'data_device', 'eval', 'resolution')

    config = {
        'slam_cfg': {
            key: slam_cfg.get(key) for key in (
                'pointcloud_voxel_size', 'disable_pointcloud_sampling',
                'pointcloud_near_keep_prob', 'pointcloud_mid_keep_prob',
                'pointcloud_far_keep_prob', 'pointcloud_gray_keep_prob',
                'pointcloud_gray_std_thresh', 'use_vectorized_dedup',
                'use_exact_vectorized_dedup', 'opacity_reset_value',
                'opacity_reset_interval', 'densification_interval',
                'densify_from_iter', 'densify_until_iter',
                'densify_grad_threshold', 'percent_dense', 'scaling_lr',
                'window_size', 'seed', 'iterations', 'sh_degree',
                'enable_online_extend', 'freeze_map_after_bootstrap',
                'merge_every', 'use_fov_merge', 'min_visible_points',
                'slam_densify_defaults') if key in slam_cfg
        },
        'cfg_args_raw': cfg_args_text,
        'slam_cfg_note': 'Values are read from the frozen S4 main run; they are '
                         'the configuration that produced the checkpoint, not '
                         'a new setting chosen by Q5.',
        'config_notes': [
            'create_from_pcd scale_multiplier defaults to 1.0; '
            'PointCloudProvider._bootstrap calls create_from_pcd(pcd, extent) '
            'without a third argument.',
            'slam_densify_defaults is recorded from the frozen S4 config; this '
            'static trace does not reinterpret it as a new setting.',
        ],
    }

    def _span(bucket, name):
        item = bucket[name]
        return dict(file=SOURCE_FILES['gaussian_model'
                                     if bucket is gaussian else 'scene_provider'],
                    function=name, lineno=item['lineno'],
                    end_lineno=item['end_lineno'], sha256=item['sha256'],
                    source=item['source'])

    contact_points = [
        dict(
            stage='bootstrap',
            file='scene/gaussian_model.py',
            function='create_from_pcd',
            span=_span(gaussian, 'create_from_pcd'),
            formula='dist2 = clamp_min(distCUDA2(all bootstrap points), 1e-7); '
                    'scales = log(sqrt(dist2) * scale_multiplier) repeated on both '
                    'in-plane axes; opacity = inverse_sigmoid(0.1). '
                    'create_from_pcd defaults scale_multiplier to 1.0 and '
                    'PointCloudProvider._bootstrap passes only (pcd, extent).',
            neighbourhood='the whole bootstrap cloud passed to create_from_pcd '
                          '(i.e. the first point cloud after sampling), no '
                          'pre-existing map exists at that moment'),
        dict(
            stage='online extend',
            file='scene/gaussian_model.py',
            function='extend_xyz',
            span=_span(gaussian, 'extend_xyz'),
            formula='n_new >= 4: dist2 = clamp_min(distCUDA2(pcd.points), 1e-7); '
                    'new_scales = log(sqrt(dist2)) on both axes. '
                    '1 < n_new < 4: mean of the nearest 1..2 pairwise squared '
                    'distances inside the batch. n_new == 1: '
                    'log(clamp_min(median of the existing finite get_scaling '
                    'values, 1e-6)); the clamp is a separate fallback bound. '
                    'new_opacities = inverse_sigmoid(0.1)',
            neighbourhood='the new batch only. pcd.points is the batch handed to '
                          'extend_xyz; distCUDA2 builds its 3-NN structure over '
                          'that array alone. Existing Gaussians are consulted '
                          'only through dedup (and through the n_new == 1 '
                          'median fallback), never inside the k-NN distance.',
            caller='scene/__init__.py::PointCloudProvider._process_cloud_lockfree '
                   'passes BasicPointCloud(points=new_xyz, ...) after dedup; '
                   '_extend keeps the legacy batched path.'),
        dict(
            stage='online dedup (before extend)',
            file='scene/__init__.py',
            function='_deduplicate',
            span=_span(provider, '_deduplicate'),
            formula='voxel key = (point / dedup_radius).astype(int32), i.e. '
                    'truncation toward zero; keep incoming points whose key is '
                    'not occupied by any existing key (and, when '
                    'use_exact_vectorized_dedup, not by any key in the 3x3x3 '
                    'neighbourhood)',
            neighbourhood='existing map snapshot vs incoming batch. This decides '
                          'which points are added; it does not set their scale. '
                          'It can make a surviving batch sparser, which may '
                          'indirectly increase that batch kNN distance.',
        ),
        dict(
            stage='sampling (before dedup/extend)',
            file='scene/__init__.py',
            function='_sample_pointcloud',
            span=_span(provider, '_sample_pointcloud'),
            formula='voxel_size = pointcloud_voxel_size (0.05 m in S4); keep first '
                    'point per floor(xyz/voxel_size) voxel, then distance-bucket '
                    'and gray-point keep probabilities',
            neighbourhood='incoming cloud only. Keeping one point per 0.05 m '
                          'voxel does not bound spacing across voxel boundaries: '
                          'points in adjacent cells can be arbitrarily close. '
                          'It is not a spacing or scale floor; it can make the '
                          'surviving batch sparser and thereby increase its kNN '
                          'distance.',
        ),
        dict(
            stage='densify split',
            file='scene/gaussian_model.py',
            function='densify_and_split',
            span=_span(gaussian, 'densify_and_split'),
            formula='new_scaling = inverse_activation(get_scaling / (0.8 * N)); '
                    'child sampled from N(0, diag(scaling,0)) around the parent; '
                    'parent is pruned',
            neighbourhood='parent surfel only; no k-NN and no global map distance',
        ),
        dict(
            stage='densify clone',
            file='scene/gaussian_model.py',
            function='densify_and_clone',
            span=_span(gaussian, 'densify_and_clone'),
            formula='new_scaling = parent _scaling (exact copy); new_opacity = '
                    'parent _opacity',
            neighbourhood='parent surfel only; no k-NN',
        ),
        dict(
            stage='densify/prune gate',
            file='scene/gaussian_model.py',
            function='densify_and_prune',
            span=_span(gaussian, 'densify_and_prune'),
            formula='clone if max(get_scaling) <= percent_dense * extent and grad >= '
                    'threshold; split if max(get_scaling) > percent_dense * extent '
                    'and grad >= threshold; prune mask uses opacity min_opacity, '
                    'max_radii2D screen size and max(get_scaling) > extent * '
                    'max_screen_size',
            neighbourhood='parent statistics only',
        ),
        dict(
            stage='optimizer',
            file='scene/gaussian_model.py',
            function='training_setup',
            span=None,
            formula='_scaling is a free log-scale parameter updated by Adam with '
                    'scaling_lr for every render that participates in a valid '
                    'update',
            neighbourhood='not a source term; recorded because a checkpoint scale '
                          'is the initial value plus the accumulated optimizer '
                          'trajectory, which a static trace cannot separate.',
        ),
    ]

    answers = {
        'new_point_knn_neighborhood': {
            'answer': 'new batch only',
            'evidence': 'scene/gaussian_model.py::extend_xyz calls '
                        'distCUDA2(torch.from_numpy(np.asarray(pcd.points))) where '
                        'pcd.points is exactly the batch passed by the caller; the '
                        'existing map is not concatenated. simple_knn computes the '
                        'mean squared distance to the 3 nearest neighbours inside '
                        'the given array only.',
            'qualification': 'Existing Gaussians influence the batch through '
                             'dedup (which points survive) and through the n_new == 1 '
                             'median fallback, but not through the 3-NN distance.',
        },
        'bootstrap_knn_neighborhood': {
            'answer': 'the bootstrap cloud itself',
            'evidence': 'create_from_pcd computes distCUDA2 over all sampled points '
                        'of the first cloud; there is no earlier map at bootstrap.',
        },
        'min_initial_scale_before_optimizer': {
            'answer': 'only the hard clamp floor; the 0.05 m grid is not a '
                      'spacing or scale floor',
            'evidence': 'The main kNN branches (create_from_pcd, extend_xyz '
                        'n_new >= 4, and extend_xyz 1 < n_new < 4) use '
                        'clamp_min(dist2, 1e-7) followed by sqrt, so the hard '
                        'geometric floor is sqrt(1e-7) = 3.16e-4 m. The '
                        'n_new == 1 fallback is a separate clamp: '
                        'log(clamp_min(fallback, 1e-6)), i.e. 1e-6 m before the '
                        'log; the inherited median is normally larger. The '
                        '0.05 m voxel size in _sample_pointcloud and the 0.05 m '
                        'dedup grid are sampling/grid sizes, not metric spacing '
                        'or scale floors: adjacent voxels can contain points '
                        'arbitrarily close across the boundary, and dedup only '
                        'selects which points are added. This trace does not '
                        'infer a typical initial scale from the grid size.',
        },
        'large_scale_attribution': {
            'answer': 'underdetermined from source alone; no probability ranking',
            'evidence': 'A checkpoint scale can come from (a) a sparse bootstrap or '
                        'extend batch whose within-batch 3-NN distance is large, '
                        '(b) the n_new == 1 median fallback, which inherits the '
                        'current map median and can itself be large, (c) '
                        'accumulation of Adam steps on the free log-scale '
                        'parameter, or (d) split/clone lineage. The checkpoint '
                        'stores only the final value and the densify/merge logs '
                        'do not index individual surfels, so the per-surfel origin '
                        'cannot be recovered or ranked here. This is a '
                        'missing-evidence statement, not evidence that '
                        'initialisation is wrong and not evidence that '
                        'optimisation is more likely.',
        },
    }

    payload = dict(
        schema='gs-q5-scale-source-trace-v1',
        generated_utc=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        scope='CPU-only static trace; no CUDA, no rasterizer import, no model, '
              'no checkpoint tensors, no point-cloud replay, no training.',
        source_files={
            key: dict(path=SOURCE_FILES[key], sha256=_sha256_file(path))
            for key, path in files.items()
        },
        functions=dict(
            gaussian_model={name: dict(
                lineno=item['lineno'], end_lineno=item['end_lineno'],
                sha256=item['sha256'], source=item['source'])
                for name, item in gaussian.items()},
            scene_provider={name: dict(
                lineno=item['lineno'], end_lineno=item['end_lineno'],
                sha256=item['sha256'], source=item['source'])
                for name, item in list(provider.items()) + list(provider_module.items())},
            simple_knn=dict(
                hits=knn_lines,
                mean_distance_formula=knn_mean,
            ),
        ),
        config=config,
        contact_points=contact_points,
        answers=answers,
    )

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')

    md = _render_markdown(payload, args)
    Path(args.out_md).write_text(md)
    print(json.dumps({k: payload[k] for k in ('schema', 'source_files')},
                     indent=2, sort_keys=True))
    print('wrote %s and %s' % (out_json, args.out_md))
    return 0


def _render_markdown(payload, args):
    cfg = payload['config']['slam_cfg']
    answers = payload['answers']
    lines = [
        '# GS-Q5 尺度来源 CPU 只读追踪',
        '',
        '生成（UTC）：%s' % payload['generated_utc'],
        '',
        '范围：只读源码与冻结配置；未 import CUDA rasterizer、未初始化 CUDA、'
        '未读取 checkpoint 张量、未重放点云、未训练。',
        '',
        '## 1. 结论速览',
        '',
        '| 问题 | 答案 |',
        '|---|---|',
        '| 增量 `extend_xyz` 新点尺度的 kNN 邻域 | **仅新增批次**（`pcd.points`），'
        '不含已有地图 |',
        '| 去重是否使用已有地图 | 是，但只决定“哪些点被加入”，不参与尺度 kNN |',
        '| 初始化尺度下限 | 主 kNN 分支只有 `sqrt(clamp_min(dist2,1e-7))`≈3.16e-4 m '
        '硬 floor；`n_new==1` 回退分支另有 `clamp_min(fallback,1e-6)`；0.05 m 是'
        '采样/去重网格，不保证跨格间距或尺度下限 |',
        '| 检查点里单个大盘的逐点来源 | **无法追溯**（静态追踪不可证） |',
        '',
        '## 2. 代码接点',
        '',
        '| 阶段 | 位置 | 尺度/opacity 规则 | 邻域 |',
        '|---|---|---|---|',
    ]
    for item in payload['contact_points']:
        span = item.get('span')
        where = '%s::%s' % (item['file'], item['function'])
        if span:
            where += ' (L%d-L%d, sha256 %s…)' % (
                span['lineno'], span['end_lineno'], span['sha256'][:12])
        lines.append('| %s | %s | %s | %s |' % (
            item['stage'], where,
            item['formula'].replace('|', '\\|'),
            item['neighbourhood'].replace('|', '\\|')))
    lines.append('')

    lines += [
        '## 3. 关键调用链',
        '',
        '1. `PointCloudProvider._sample_pointcloud`：按体素 %s m 与距离/灰度概率'
        '抽样。' % cfg.get('pointcloud_voxel_size'),
        '2. `PointCloudProvider._deduplicate`：与已有 `gaussians.get_xyz` 快照按'
        '体素去重（`use_exact_vectorized_dedup=%s`），只保留新点。'
        % cfg.get('use_exact_vectorized_dedup'),
        '3. `PointCloudProvider._process_cloud_lockfree`（或 `_extend`）：把去重后'
        '的 `new_xyz` 包成 `BasicPointCloud(points=new_xyz, ...)`。',
        '4. `GaussianModel.extend_xyz(pcd_new, ...)`：对该批次单独调用 '
        '`distCUDA2(pcd.points)`，`new_scales = log(sqrt(dist2))`，'
        '`new_opacities = inverse_sigmoid(0.1)`。',
        '5. `simple_knn` 在给定数组内部取 3 近邻均方距离：'
        '`dists[idx] = (best[0]+best[1]+best[2])/3`。',
        '',
        '## 4. 公式与配置（冻结 S4 主运行）',
        '',
        '| 项 | 值 |',
        '|---|---|',
    ]
    for key in sorted(cfg):
        lines.append('| `%s` | `%s` |' % (key, cfg[key]))
    config_notes = payload['config'].get('config_notes', [])
    if config_notes:
        lines.append('')
        for note in config_notes:
            lines.append('- %s' % note)
    lines += [
        '',
        '`cfg_args` 原文：`%s`' % payload['config']['cfg_args_raw'].replace('|', '\\|'),
        '',
        '## 5. 为什么“大盘来源”仍缺证',
        '',
        '- 检查点只保存最终 `_scaling`。它是“初始值 + Adam 轨迹 + 分裂/克隆谱系”'
        '的叠加结果，源码追踪无法分离。',
        '- 初始化规则**不保证**一个小的典型尺度：稀疏 bootstrap/extend 批次、'
        '`n_new==1` 回退继承当前中位数、Adam 对自由 log-scale 的累积、'
        '`densify_and_split`/`densify_and_clone` 谱系均可能；没有逐点历史，'
        '不能排序或排除任一项。',
        '- `_sample_pointcloud` 的 0.05 m 体素只是“每格留 1 点”，跨格边界的两点'
        '可以任意接近；它既不是最近邻下限，也不是尺度下限。去重只决定哪些点'
        '被加入，可能让存活批次更稀疏，从而间接增大批内 kNN 距离。',
        '- 因此“>2 m”的大盘来源仍是**缺证**；这不是“初始化有错”的证据，'
        '也不是“优化期更可能”的证据。',
        '',
        '## 6. 复现',
        '',
        '```bash',
        'python scripts/gs_q5_scale_source_trace.py \\',
        '  --slam-cfg <S4 ctl_s0/model/slam_cfg.json> \\',
        '  --cfg-args <S4 ctl_s0/model/cfg_args> \\',
        '  --out-json output/s6/gs_quality_q5/inputs/scale_source_trace.json \\',
        '  --out-md output/s6/gs_quality_q5/SCALE_SOURCE_TRACE.md',
        '```',
        '',
        '源文件哈希：',
        '',
    ]
    for key, item in payload['source_files'].items():
        lines.append('- `%s` `%s`' % (item['path'], item['sha256']))
    lines.append('')
    return '\n'.join(lines)


if __name__ == '__main__':
    raise SystemExit(main())
