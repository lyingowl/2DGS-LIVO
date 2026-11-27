#!/usr/bin/env python3
"""Export the frozen OFF-Q1 train split as an official-3DGS COLMAP dataset.

Contract (plan.md section 25 / AUDIT-10):
* 2,429 legal train identities only; every test identity (all 387, not just
  fixed40) is excluded by construction because only train images are copied.
* fixed40 / fit40 cameras are *not* written into this dataset.
* full non-centred K is written to ``cameras.txt`` and to a sidecar
  ``init_points.npz``/``intrinsics.json`` used by the adapter patch.
* the 200k LiDAR seed xyz/colors are written in their original order.
* no new hashes are computed anywhere.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
import plyfile

from external_baselines import common


def validate(train, fixed, fit, excluded):
    problems = []
    if len(train) != 2429:
        problems.append('train count %d != 2429' % len(train))
    if len(fixed) != 40:
        problems.append('fixed40 count %d != 40' % len(fixed))
    if len(fit) != 40:
        problems.append('fit40 count %d != 40' % len(fit))

    train_md5 = [e['image_md5'] for e in train]
    train_rec = [int(e['record_index']) for e in train]
    fixed_md5 = [e['image_md5'] for e in fixed]
    fixed_rec = [int(e['record_index']) for e in fixed]
    fit_md5 = [e['image_md5'] for e in fit]
    fit_rec = [int(e['record_index']) for e in fit]

    if len(set(train_md5)) != len(train_md5):
        problems.append('duplicate train image_md5')
    if len(set(train_rec)) != len(train_rec):
        problems.append('duplicate train record_index')
    if set(train_md5) & set(fixed_md5):
        problems.append('train/fixed40 image_md5 overlap')
    if set(train_rec) & set(fixed_rec):
        problems.append('train/fixed40 record_index overlap')
    if not set(fit_md5) <= set(train_md5):
        problems.append('fit40 is not a train subset')
    if not set(fit_rec) <= set(train_rec):
        problems.append('fit40 record_index is not a train subset')

    test_md5 = set(excluded.get('test_under_140_image_md5', []))
    if set(train_md5) & test_md5:
        problems.append('train contains excluded test identities')
    if len(test_md5) != int(excluded['counts'].get('test_under_140_excluded', -1)):
        problems.append('excluded test identity count mismatch')

    for entry in train:
        if not common.entry_image_path(entry).is_file():
            problems.append('missing train image: %s' % entry['image_path'])
            break
    return problems


def write_ply(path, xyz, colors):
    normals = np.zeros_like(xyz)
    rgb = np.clip(np.rint(np.asarray(colors, dtype=np.float64) * 255.0), 0, 255).astype(np.uint8)
    dtype = [('x', 'f4'), ('y', 'f4'), ('z', 'f4'),
             ('nx', 'f4'), ('ny', 'f4'), ('nz', 'f4'),
             ('red', 'u1'), ('green', 'u1'), ('blue', 'u1')]
    elements = np.empty(xyz.shape[0], dtype=dtype)
    attributes = np.concatenate((xyz, normals, rgb), axis=1)
    elements[:] = list(map(tuple, attributes))
    vertex = plyfile.PlyElement.describe(elements, 'vertex')
    path.parent.mkdir(parents=True, exist_ok=True)
    plyfile.PlyData([vertex]).write(str(path))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Export OFF-Q1 train split for official 3DGS')
    parser.add_argument('--inputs', default=str(common.INPUTS))
    parser.add_argument('--out', default=str(common.DATASET_ROOT))
    args = parser.parse_args(argv)

    inputs = Path(args.inputs)
    out = Path(args.out)
    train = common.load_json(inputs / 'train_manifest.json')['entries']
    fixed = common.load_json(inputs / 'fixed40_manifest.json')['entries']
    fit = common.load_json(inputs / 'fit40_manifest.json')['entries']
    excluded = common.load_json(inputs / 'excluded_identities.json')

    problems = validate(train, fixed, fit, excluded)
    if problems:
        print('EXPORT_VALIDATION_FAILED', file=sys.stderr)
        for item in problems:
            print(' - ' + item, file=sys.stderr)
        return 2

    # ---- images -----------------------------------------------------------
    image_dir = out / 'images'
    if image_dir.exists():
        shutil.rmtree(image_dir)
    image_dir.mkdir(parents=True)
    for entry in train:
        src = common.entry_image_path(entry)
        dst = image_dir / Path(entry['image_path']).name
        shutil.copy2(src, dst)

    # ---- sparse/0 ---------------------------------------------------------
    sparse = out / 'sparse' / '0'
    sparse.mkdir(parents=True, exist_ok=True)

    K = common.intrinsics_of(train[0])
    for entry in train:
        if common.intrinsics_of(entry) != K:
            raise SystemExit('train intrinsics are not constant: %s' % entry['image_path'])

    with open(sparse / 'cameras.txt', 'w') as stream:
        stream.write('# Camera list with one line of data per camera:\n')
        stream.write('#   CAMERA_ID, MODEL, WIDTH, HEIGHT, PARAMS[]\n')
        stream.write('1 PINHOLE %d %d %.17g %.17g %.17g %.17g\n' % (
            K['width'], K['height'], K['fx'], K['fy'], K['cx'], K['cy']))

    # COLMAP stores world-to-camera qvec/tvec.  Every image has an empty
    # POINTS2D line; the official text reader consumes it.
    with open(sparse / 'images.txt', 'w') as stream:
        stream.write('# Image list with two lines of data per image:\n')
        stream.write('#   IMAGE_ID, QW, QX, QY, QZ, TX, TY, TZ, CAMERA_ID, NAME\n')
        stream.write('#   POINTS2D[] as (X, Y, POINT3D_ID)\n')
        for image_id, entry in enumerate(train, start=1):
            w2c = np.asarray(entry['w2c'], dtype=np.float64)
            qvec, tvec = common.w2c_to_qvec_tvec(w2c)
            name = Path(entry['image_path']).name
            stream.write('%d %.17g %.17g %.17g %.17g %.17g %.17g %.17g 1 %s\n' % (
                image_id, qvec[0], qvec[1], qvec[2], qvec[3],
                tvec[0], tvec[1], tvec[2], name))
            stream.write('\n')

    # ---- initial 200k points ---------------------------------------------
    lidar = np.load(inputs / 'lidar_union.npz')
    xyz = np.asarray(lidar['xyz_seed'], dtype=np.float32)
    colors = np.asarray(lidar['colors_seed'], dtype=np.float32)
    if xyz.shape != (200000, 3) or colors.shape != (200000, 3):
        raise SystemExit('unexpected seed shapes: %r %r' % (xyz.shape, colors.shape))
    if not np.isfinite(xyz).all() or not np.isfinite(colors).all():
        raise SystemExit('seed points contain non-finite values')
    if colors.min() < 0.0 or colors.max() > 1.0:
        raise SystemExit('seed colours outside [0,1]')

    # Official-compatible PLY (uint8 colours) plus the exact float sidecar.
    write_ply(sparse / 'points3D.ply', xyz, colors)
    np.savez(sparse / 'init_points.npz', xyz=xyz, colors=colors)

    # ---- provenance (identities only, no new hashes) ----------------------
    manifest = {
        'schema': 'ext-g1-colmap-export-v1',
        'source_inputs': str(inputs),
        'official_reader': 'COLMAP text (cameras.txt/images.txt) + points3D.ply',
        'counts': {
            'train': len(train),
            'fixed40': len(fixed),
            'fit40': len(fit),
            'test_all_excluded': int(excluded['counts'].get('test_total', 0)),
            'test_under_140_excluded': int(excluded['counts'].get('test_under_140_excluded', 0)),
        },
        'intrinsics': K,
        'camera_model': 'PINHOLE',
        'camera_id': 1,
        'images_written': [Path(e['image_path']).name for e in train],
        'train_identities': [
            {'image_name': Path(e['image_path']).name,
             'record_index': int(e['record_index']),
             'image_md5': e['image_md5'],
             'source_time': float(e['source_time'])}
            for e in train
        ],
        'fixed40_excluded_from_dataset': True,
        'fit40_excluded_from_dataset': True,
        'initial_points': {
            'count': int(xyz.shape[0]),
            'file': 'sparse/0/init_points.npz',
            'order': 'original lidar_union.npz xyz_seed/colors_seed order',
        },
        'notes': [
            'No new hashes or digests were computed.',
            'Full K is carried in cameras.txt and the sidecar; the adapter patch injects cx/cy into the Python projection matrix.',
            'points3D.ply uses uint8 colours only for the official reader compatibility path; init_points.npz carries exact float colours used by the patched reader.',
        ],
    }
    common.write_json(out / 'export_manifest.json', manifest)

    print('EXPORT_OK train=%d fixed40=%d fit40=%d points=%d out=%s' % (
        len(train), len(fixed), len(fit), xyz.shape[0], out))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
