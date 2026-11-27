#!/usr/bin/env python3
"""Render fixed40/fit40 with a trained official-3DGS model.

Uses the locked official GaussianModel / renderer and the EXT-G1 patched
Camera that injects the full non-centred K into the Python projection matrix.
Background is black.  Both float CHW arrays (for exact scoring) and PNGs (for
visual evidence) are written, one record per ``image_md5 + source_time``.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from external_baselines import common

# Official source must win for ``scene`` / ``utils`` in this process.
if str(common.OFFICIAL_REPO) not in sys.path:
    sys.path.insert(0, str(common.OFFICIAL_REPO))

from scene.cameras import Camera  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from gaussian_renderer import render  # noqa: E402


def camera_from_entry(entry, data_device='cpu'):
    K = common.intrinsics_of(entry)
    w2c = np.asarray(entry['w2c'], dtype=np.float64)
    image_path = common.entry_image_path(entry)
    image = Image.open(str(image_path))
    if image.size != (K['width'], K['height']):
        raise SystemExit('image size mismatch: %s %r' % (image_path, image.size))
    return Camera(
        resolution=(K['width'], K['height']),
        colmap_id=int(entry.get('ordinal', entry.get('record_index', 0))),
        R=w2c[:3, :3].T.astype(np.float32),
        T=w2c[:3, 3].astype(np.float32),
        FoVx=common.focal2fov(K['fx'], K['width']),
        FoVy=common.focal2fov(K['fy'], K['height']),
        depth_params=None,
        image=image,
        invdepthmap=None,
        image_name=Path(entry['image_path']).name,
        uid=int(entry.get('ordinal', entry.get('record_index', 0))),
        data_device=data_device,
        intrinsics=K,
    ), image_path


def save_outputs(img_dir, prefix, rendered, gt, person):
    img_dir.mkdir(parents=True, exist_ok=True)
    np.save(img_dir / ('%s_render.npy' % prefix),
            rendered.detach().cpu().numpy().astype(np.float32))
    rend = (rendered.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
    base = (gt.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
    diff = np.abs(base.astype(np.int16) - rend.astype(np.int16)).astype(np.uint8)
    Image.fromarray(rend).save(img_dir / ('%s_render.png' % prefix))
    Image.fromarray(base).save(img_dir / ('%s_gt.png' % prefix))
    Image.fromarray(diff).save(img_dir / ('%s_diff.png' % prefix))
    Image.fromarray((person.astype(np.uint8) * 255)).save(
        img_dir / ('%s_personmask.png' % prefix))


def _boxes_to_person_mask(boxes, height, width):
    import cv2
    mask = np.zeros((height, width), dtype=np.uint8)
    for box in boxes or []:
        x0 = int(max(0, np.floor(float(box[0]))))
        y0 = int(max(0, np.floor(float(box[1]))))
        x1 = int(min(width - 1, np.ceil(float(box[2]))))
        y1 = int(min(height - 1, np.ceil(float(box[3]))))
        if x1 >= x0 and y1 >= y0:
            cv2.rectangle(mask, (x0, y0), (x1, y1), 1, -1)
    if mask.any():
        mask = cv2.dilate(mask, np.ones((11, 11), np.uint8), iterations=1)
    return mask.astype(bool)


def _load_fixed_masks():
    import cv2
    mask_dir = common.ROOT / 'output/stage_sota/gs_a2/prepare/eval_masks'
    masks = {}
    for ordinal in range(40):
        path = mask_dir / ('person_masks_%02d.png' % ordinal)
        mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if mask is None or mask.shape != (240, 320):
            raise SystemExit('bad fixed40 person mask: %s' % path)
        masks[ordinal] = mask > 0
    return masks


def _load_fit_masks(fit_entries):
    det_path = common.ROOT / 'output/stage_sota/gs_a2/prepare/semantic_detections.json'
    detections = common.load_json(det_path)['detections']
    return [_boxes_to_person_mask(detections.get(e.get('image_md5')),
                                  int(e['height']), int(e['width']))
            for e in fit_entries]


def main(argv=None):
    parser = argparse.ArgumentParser(description='Render EXT-G1 fixed40/fit40')
    parser.add_argument('--model', required=True, help='official 3DGS model dir')
    parser.add_argument('--eval-root', default=str(common.EVAL_ROOT))
    parser.add_argument('--nodes', nargs='+', type=int, default=[5000, 10000, 20000, 30000])
    parser.add_argument('--sh-degree', type=int, default=3)
    args = parser.parse_args(argv)

    model = Path(args.model)
    eval_root = Path(args.eval_root)
    fixed = common.fixed40_manifest()
    fit = common.fit40_manifest()

    pipe = type('Pipe', (), {
        'convert_SHs_python': False,
        'compute_cov3D_python': False,
        'debug': False,
        'antialiasing': False,
    })()
    background = torch.zeros(3, device='cuda')

    fixed_cams = [camera_from_entry(e)[0] for e in fixed]
    fit_cams = [camera_from_entry(e)[0] for e in fit]

    fixed_masks = _load_fixed_masks()
    fit_masks = _load_fit_masks(fit)

    identity_index = {
        'schema': 'ext-g1-render-identity-index-v1',
        'fixed40': [
            {'ordinal': int(e['ordinal']), 'record_index': int(e['record_index']),
             'image_md5': e['image_md5'], 'source_time': float(e['source_time']),
             'key': '%s+%.9f' % (e['image_md5'], float(e['source_time']))}
            for e in fixed],
        'fit40': [
            {'ordinal': int(e['ordinal']), 'record_index': int(e['record_index']),
             'image_md5': e['image_md5'], 'source_time': float(e['source_time']),
             'key': '%s+%.9f' % (e['image_md5'], float(e['source_time']))}
            for e in fit],
    }
    common.write_json(eval_root / 'identity_index.json', identity_index)

    metadata = {'schema': 'ext-g1-render-meta-v1', 'model': str(model),
                'background_rgb': [0.0, 0.0, 0.0], 'nodes': []}

    for node in args.nodes:
        ply = model / 'point_cloud' / ('iteration_%d' % node) / 'point_cloud.ply'
        if not ply.is_file():
            raise SystemExit('missing snapshot PLY: %s' % ply)
        started = time.time()
        gaussians = GaussianModel(args.sh_degree)
        gaussians.load_ply(str(ply))
        n_gaussians = int(gaussians.get_xyz.shape[0])
        img_dir = eval_root / 'renders' / ('node_%06d' % node)
        node_rows = []
        with torch.no_grad():
            for split, entries, cams, masks, prefix in (
                    ('fixed40', fixed, fixed_cams, fixed_masks, 'fixed'),
                    ('fit40', fit, fit_cams, fit_masks, 'fit')):
                for idx, (entry, cam) in enumerate(zip(entries, cams)):
                    ordinal = int(entry['ordinal'])
                    person = masks[ordinal] if split == 'fixed40' else masks[idx]
                    rets = render(cam, gaussians, pipe, background,
                                  scaling_modifier=1.0, separate_sh=False)
                    rendered = torch.clamp(rets['render'], 0.0, 1.0)
                    gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
                    save_outputs(img_dir, '%s_%02d' % (prefix, ordinal),
                                 rendered, gt, person)
                    node_rows.append({
                        'split': split, 'ordinal': ordinal,
                        'record_index': int(entry['record_index']),
                        'image_md5': entry['image_md5'],
                        'source_time': float(entry['source_time']),
                        'render_npy': str(img_dir / ('%s_%02d_render.npy' % (prefix, ordinal))),
                    })
        metadata['nodes'].append({
            'iteration': int(node),
            'n_gaussians': n_gaussians,
            'ply': str(ply),
            'elapsed_sec': time.time() - started,
            'rows': node_rows,
            'max_memory_allocated_mb': float(torch.cuda.max_memory_allocated() / 1024.0 ** 2),
            'max_memory_reserved_mb': float(torch.cuda.max_memory_reserved() / 1024.0 ** 2),
        })
        print('RENDER_NODE_OK iteration=%d points=%d elapsed=%.2fs' % (
            node, n_gaussians, time.time() - started))
        del gaussians
        torch.cuda.empty_cache()

    common.write_json(eval_root / 'render_meta.json', metadata)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
