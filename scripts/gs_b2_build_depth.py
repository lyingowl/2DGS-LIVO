#!/usr/bin/env python3
"""GS-B2/D2-A' step 3: recompute per-train LiDAR depth from the recorded binding.

Loads the S4 binding file (``bindings.jsonl``), the bag clouds dumped by
``gs_b2_dump_clouds.py`` and the *production* projection code, then writes one
depth map and a validity mask per train camera.  The projection functions are
extracted from ``ros_bridge.py`` with ``ast`` and executed verbatim, so the
coordinate convention, dtype path (float32 points/pose/K), integer pixel
truncation and z-buffer minimum are the same as the online run.

The depth values are recomputed, not restored: S4 never saved the tensors.  The
binding identity (exact cloud timestamp + w2c + intrinsics) is the recorded S4
value, so this is an exact-binding replay rather than a nearest-cloud
reconstruction; the limitation is reported.

If ``--loss-log`` is given, the recomputed valid-pixel counts are compared with
the S4 per-iteration ``lidar_valid_pixels`` records for the same run-local uid.
"""
import argparse
import ast
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ROS_BRIDGE = ROOT / 'ros_bridge.py'
PROJECTION_FUNCS = ('_zbuffer_min_depth', 'project_lidar_to_depth')


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _extract_projection_module(path, names):
    """Compile exactly the production function bodies from ``path``."""
    source = Path(path).read_text()
    tree = ast.parse(source)
    nodes = [node for node in tree.body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    found = {node.name for node in nodes}
    missing = sorted(set(names) - found)
    if missing:
        raise SystemExit('missing production functions: %s' % missing)
    module_src = 'import torch\n\n'
    for node in sorted(nodes, key=lambda n: (n.name != '_zbuffer_min_depth', n.name)):
        module_src += ast.get_source_segment(source, node) + '\n\n'
    namespace = {}
    exec(compile(module_src, str(path) + ':ast', 'exec'), namespace)
    func_sha = hashlib.sha256(''.join(sorted(
        ast.get_source_segment(source, node) for node in nodes)).encode()).hexdigest()
    return namespace['project_lidar_to_depth'], func_sha, source


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--bindings', required=True)
    parser.add_argument('--cloud-index', required=True)
    parser.add_argument('--cloud-dir', required=True)
    parser.add_argument('--loss-log', default='')
    parser.add_argument('--out-dir', required=True)
    args = parser.parse_args(argv)

    import torch

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bindings = [json.loads(line) for line in open(args.bindings)]
    cloud_index = json.loads(Path(args.cloud_index).read_text())
    project, func_sha, _source = _extract_projection_module(ROS_BRIDGE, PROJECTION_FUNCS)

    depths = []
    masks = []
    rows = []
    for row in bindings:
        key = str(int(row['lidar_cloud_ts_ns']))
        cloud = cloud_index['clouds'].get(key)
        if cloud is None:
            raise SystemExit('bound cloud missing from dump: %s' % key)
        data = np.load(Path(args.cloud_dir) / cloud['path'])
        points = torch.from_numpy(np.ascontiguousarray(data['xyz'])).float()
        pose = torch.from_numpy(np.asarray(row['w2c'], dtype=np.float32))
        cam = row['camera']
        K = np.array([[cam['fx'], 0.0, cam['cx']],
                      [0.0, cam['fy'], cam['cy']],
                      [0.0, 0.0, 1.0]], dtype=np.float32)
        K_t = torch.from_numpy(K)
        depth = project(points, pose, K_t, int(cam['height']), int(cam['width']))
        depth_np = depth.numpy().astype(np.float32)
        valid = np.isfinite(depth_np) & (depth_np < 1e6)
        finite = depth_np[valid]
        depths.append(depth_np)
        masks.append(valid)
        rows.append(dict(
            uid=int(row['uid']),
            train_index=int(row['train_index']),
            image_md5=row['image_md5'],
            source_time=float(row['source_time']),
            source_progress_sec=float(row['source_progress_sec']),
            lidar_cloud_ts=float(row['lidar_cloud_ts']),
            lidar_cloud_ts_ns=int(row['lidar_cloud_ts_ns']),
            lidar_depth_dt=float(row['lidar_depth_dt']),
            cloud_points=int(cloud['points']),
            cloud_topic_sequence=int(cloud['topic_sequence']),
            width=int(cam['width']), height=int(cam['height']),
            valid_pixels=int(valid.sum()),
            valid_ratio=float(valid.mean()),
            depth_min=float(finite.min()) if finite.size else None,
            depth_max=float(finite.max()) if finite.size else None,
            depth_median=float(np.median(finite)) if finite.size else None,
        ))

    np.savez_compressed(out / 'depth_maps.npz',
                        depth=np.stack(depths, axis=0),
                        valid=np.stack(masks, axis=0),
                        uid=np.array([r['uid'] for r in rows], dtype=np.int64))
    with open(out / 'per_frame.jsonl', 'w') as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True) + '\n')

    valid_counts = [r['valid_pixels'] for r in rows]
    summary = dict(
        schema='gs-b2-depth-build-v1',
        frames=len(rows),
        frames_zero_valid=int(sum(1 for v in valid_counts if v == 0)),
        valid_pixels=dict(n=len(valid_counts), min=min(valid_counts),
                          p10=float(np.percentile(valid_counts, 10)),
                          median=float(statistics.median(valid_counts)),
                          mean=float(statistics.mean(valid_counts)),
                          max=max(valid_counts)),
        resolution=dict(width=int(rows[0]['width']), height=int(rows[0]['height'])),
        projection=dict(
            source=str(ROS_BRIDGE), source_sha256=_sha256(ROS_BRIDGE),
            functions=list(PROJECTION_FUNCS), functions_sha256=func_sha,
            dtype_path='points/pose/K cast to float32; int() pixel truncation; '
                       'scatter_reduce amin z-buffer (production code executed verbatim)',
            query='recorded S4 lidar_cloud_ts only; no nearest-cloud substitution'),
        binding_summary=str(Path(args.bindings).with_name('binding_summary.json')),
        note=('Depth is recomputed from the exact S4-bound bag cloud, w2c and '
              'intrinsics.  It is not the saved online tensor, and it is not a '
              'nearest-cloud reconstruction.'),
    )

    if args.loss_log:
        import csv
        by_uid = {}
        with open(args.loss_log, newline='') as stream:
            reader = csv.DictReader(stream)
            for rec in reader:
                uid = rec.get('view_uid')
                if not uid:
                    continue
                try:
                    by_uid.setdefault(int(uid), []).append(rec)
                except ValueError:
                    continue
        comparisons = []
        for row in rows:
            recs = by_uid.get(row['uid'], [])
            if not recs:
                continue
            rec = recs[0]
            logged = int(float(rec['lidar_valid_pixels']))
            comparisons.append(dict(
                uid=row['uid'], iteration=int(rec['iteration']),
                logged_valid_pixels=logged,
                recomputed_valid_pixels=row['valid_pixels'],
                delta=row['valid_pixels'] - logged,
                logged_cloud_ts=float(rec['lidar_cloud_ts']),
                bound_cloud_ts=row['lidar_cloud_ts'],
                cloud_ts_equal=abs(float(rec['lidar_cloud_ts'])
                                   - row['lidar_cloud_ts']) < 1e-9,
            ))
        deltas = [c['delta'] for c in comparisons]
        summary['loss_log_validation'] = dict(
            loss_log=str(args.loss_log), loss_log_sha256=_sha256(args.loss_log),
            compared=len(comparisons),
            exact=int(sum(1 for d in deltas if d == 0)),
            max_abs_delta=max((abs(d) for d in deltas), default=None),
            cloud_ts_mismatch=int(sum(1 for c in comparisons if not c['cloud_ts_equal'])),
            rows=comparisons,
        )
        with open(out / 'loss_log_validation.json', 'w') as stream:
            json.dump(summary['loss_log_validation'], stream, indent=2, sort_keys=True)
            stream.write('\n')

    (out / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: summary[k] for k in
                      ('frames', 'frames_zero_valid', 'valid_pixels')}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
