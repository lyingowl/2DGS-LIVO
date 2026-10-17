#!/usr/bin/env python3
"""SVC-D7 offline same-camera before/after rendering of captured snapshots.

For each captured batch the pre-prune state is rendered with the full row set
(OFF) and with only the real deletion mask removed (ON).  No training arm, no
online render, no rasterizer change and no opacity/radius edit is involved.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

from gaussian_renderer import render  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from tm_dynamic_cleanup_render_d7_common import (  # noqa: E402
    load_cached_index, load_calib, load_label_rgb, make_camera, project, w2c_at,
)

PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_render_d7'
SNAP = PACKAGE / 'snapshots'
CONFIG = PACKAGE / 'snapshot_capture_config.json'
ROI_JSON = PACKAGE / 'rois_d7.json'
OUT = PACKAGE / 'renders'
DIFF_VMAX = 0.25
FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'


def load_gaussians(state, mask=None):
    gm = GaussianModel(int(state['max_sh_degree']))
    take = slice(None) if mask is None else (~mask)
    for name in ('_xyz', '_features_dc', '_features_rest', '_opacity',
                 '_scaling', '_rotation'):
        arr = state[name]
        arr = arr if mask is None else arr[take]
        setattr(gm, name, torch.from_numpy(np.ascontiguousarray(arr)).cuda())
    gm.active_sh_degree = int(state['active_sh_degree'])
    return gm


def tensor_rgb(t):
    return np.clip(t.detach().cpu().numpy().transpose(1, 2, 0), 0, 1)


def project_cells(cells, w2c, K):
    arr = np.asarray(cells, dtype=np.float64).reshape(-1, 3)
    centers = (arr + 0.5) * 0.1
    return centers, *project(centers, w2c, K)


def bbox_from_uv(uv, valid, width, height, pad=24, min_size=96):
    if not valid.any():
        cx, cy = width // 2, height // 2
        return (max(0, cx - min_size // 2), max(0, cy - min_size // 2),
                min(width, cx + min_size // 2), min(height, cy + min_size // 2))
    pts = uv[valid]
    x0, y0 = np.floor(pts.min(axis=0) - pad).astype(int)
    x1, y1 = np.ceil(pts.max(axis=0) + pad).astype(int)
    if x1 - x0 < min_size:
        c = (x0 + x1) // 2
        x0, x1 = c - min_size // 2, c + min_size // 2
    if y1 - y0 < min_size:
        c = (y0 + y1) // 2
        y0, y1 = c - min_size // 2, c + min_size // 2
    return (max(0, x0), max(0, y0), min(width, x1), min(height, y1))


def _in_frame(uv, valid, width, height):
    ok = valid & (uv[:, 0] >= 0) & (uv[:, 0] < width) & (uv[:, 1] >= 0) & (uv[:, 1] < height)
    return ok


def annotate(img, camera, cells, xyz, mask, survivors, radii, out_path, title,
             deleted_in_frame_text=''):
    arr = np.asarray(img).copy()
    im = Image.fromarray(arr)
    draw = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype(FONT, 11)
    except OSError:
        font = ImageFont.load_default()
    K = camera['K']
    w2c = camera['w2c']
    centers, cuv, cz, cok = project_cells(cells, w2c, K)
    cok = _in_frame(cuv, cok, K['width'], K['height'])
    for (x, y), ok in zip(cuv, cok):
        if ok:
            draw.rectangle((x - 3, y - 3, x + 3, y + 3), outline=(0, 255, 255), width=1)
    if len(xyz) and mask is not None:
        duv, dz, dok = project(xyz[mask], w2c, K)
        dok = _in_frame(duv, dok, K['width'], K['height'])
        for (x, y), ok in zip(duv, dok):
            if ok:
                draw.ellipse((x - 4, y - 4, x + 4, y + 4), outline=(255, 40, 40), width=2)
                draw.line((x - 5, y, x + 5, y), fill=(255, 40, 40), width=1)
    for i in survivors:
        x, y = survivors[i]['uv']
        r = max(2.0, min(24.0, survivors[i]['radius']))
        draw.ellipse((x - r, y - r, x + r, y + r), outline=(255, 210, 0), width=1)
    draw.rectangle((0, 0, im.width - 1, 26), fill=(0, 0, 0))
    draw.text((4, 4), title, font=font, fill=(255, 255, 255))
    if deleted_in_frame_text:
        draw.rectangle((0, im.height - 16, im.width - 1, im.height - 1), fill=(0, 0, 0))
        draw.text((4, im.height - 15), deleted_in_frame_text, font=font, fill=(255, 220, 0))
    im.save(out_path)
    return im


def make_panel(images, labels, out_path, header):
    w, h = images[0].size
    cols, rows = 3, 2
    panel = Image.new('RGB', (w * cols, h * rows + 34), (20, 20, 20))
    draw = ImageDraw.Draw(panel)
    try:
        font = ImageFont.truetype(FONT, 12)
    except OSError:
        font = ImageFont.load_default()
    draw.text((4, 4), header, font=font, fill=(255, 255, 255))
    for idx, (img, label) in enumerate(zip(images, labels)):
        x = (idx % cols) * w
        y = 34 + (idx // cols) * h
        panel.paste(img, (x, y))
        draw.text((x + 4, y + 4), label, font=font, fill=(255, 255, 0),
                  stroke_width=1, stroke_fill=(0, 0, 0))
    panel.save(out_path)
    return panel


def diff_image(before, after):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    diff = np.abs(after - before).mean(axis=2)
    fig, ax = plt.subplots(figsize=(4, 3), dpi=90)
    im = ax.imshow(diff, cmap='magma', vmin=0.0, vmax=DIFF_VMAX)
    ax.set_axis_off()
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    fig.tight_layout(pad=0.1)
    fig.canvas.draw()
    buf = np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()
    plt.close(fig)
    return diff, buf


def main():
    cfg = json.loads(CONFIG.read_text())
    rois = json.loads(ROI_JSON.read_text())
    label_by_uid = {int(row['uid']): row for row in rois['moving_rois']}
    windows = {row['name']: row for row in cfg['person_windows']}
    K, T_lc, T_il = load_calib()
    index = load_cached_index(PACKAGE)
    pipe = SimpleNamespace(compute_cov3D_python=False, convert_SHs_python=False,
                           depth_ratio=0.0)
    summary = dict(schema='tmr-d7-render-summary-v1', groups={},
                   missing_groups=[name for name in windows
                                   if not (SNAP / name).is_dir()])
    for group_dir in sorted(SNAP.iterdir()):
        if not group_dir.is_dir() or not (group_dir / 'state.npz').is_file():
            continue
        group = group_dir.name
        meta = json.loads((group_dir / 'meta.json').read_text())
        state_npz = np.load(group_dir / 'state.npz')
        state = {key: state_npz[key] for key in state_npz.files}
        mask = np.asarray(state['mask'], dtype=bool)
        n = len(mask)
        if group in windows and windows[group].get('label_uid') is not None:
            uid = int(windows[group]['label_uid'])
            roi = label_by_uid[uid]
            cam_ts = float(roi['label_header_ts'])
            rgb = load_label_rgb(ROOT / roi['frame_png'])
            rgb_source = roi['frame_png']
            person_uv = None
            if 'center' in roi:
                c = np.asarray(roi['center'], dtype=np.float64)[None, :]
                cuv, cz, cok = project(c, w2c_at(index, K, T_lc, T_il, cam_ts), K)
                if cok[0]:
                    r = K['fx'] * float(roi['radius']) / max(cz[0], 1e-6)
                    person_uv = (cuv[0], r)
        else:
            cached = index['rgb_cache'][group]
            rgb = load_label_rgb(cached['png'])
            cam_ts = float(cached['rgb_ts'])
            rgb_source = cached['png']
            person_uv = None
        w2c = w2c_at(index, K, T_lc, T_il, cam_ts)
        cam = make_camera(rgb, w2c, K, name=group)
        bg = torch.zeros(3, device='cuda')
        gm_off = load_gaussians(state, None)
        gm_on = load_gaussians(state, mask)
        with torch.no_grad():
            off = render(cam, gm_off, pipe, bg)
            on = render(cam, gm_on, pipe, bg)
        before = tensor_rgb(off['render'])
        after = tensor_rgb(on['render'])
        alpha_b = off['rend_alpha'].detach().cpu().numpy()[0]
        alpha_a = on['rend_alpha'].detach().cpu().numpy()[0]
        diff, diff_rgb = diff_image(before, after)
        radii = off.get('radii')
        radii = (radii.detach().cpu().numpy() if radii is not None
                 else np.zeros(n, dtype=np.float32))
        xyz = state['_xyz']
        cells = meta.get('confirmed_cells') or []
        # Candidate surviving surfels near the person/ROI or the deleted area.
        surv_uv, _, surv_ok = project(xyz, w2c, K)
        if person_uv is not None:
            (cx, cy), r = person_uv
            near = surv_ok & (np.abs(surv_uv[:, 0] - cx) <= 0.75 * r) & \
                   (np.abs(surv_uv[:, 1] - cy) <= 0.75 * r)
        else:
            centers, cuv, cz, cok = project_cells(cells, w2c, K)
            if cok.any():
                p = cuv[cok]
                x0, y0 = p.min(axis=0) - 50
                x1, y1 = p.max(axis=0) + 50
                near = surv_ok & (surv_uv[:, 0] >= x0) & (surv_uv[:, 0] <= x1) & \
                       (surv_uv[:, 1] >= y0) & (surv_uv[:, 1] <= y1)
            else:
                near = np.zeros(n, dtype=bool)
        near &= (~mask)
        idxs = np.flatnonzero(near)
        if person_uv is not None and len(idxs) > 40:
            (cx, cy), _ = person_uv
            order = np.argsort((surv_uv[idxs, 0] - cx) ** 2 + (surv_uv[idxs, 1] - cy) ** 2)
            idxs = idxs[order[:40]]
        else:
            idxs = idxs[:60]
        survivors = {int(i): dict(uv=tuple(surv_uv[i]), radius=float(radii[i]))
                     for i in idxs}
        crop = bbox_from_uv(surv_uv[~mask], surv_ok[~mask], K['width'], K['height'])
        if len(cells):
            _, cuv, _, cok = project_cells(cells, w2c, K)
            crop = bbox_from_uv(cuv, cok, K['width'], K['height'])
        out = OUT / group
        out.mkdir(parents=True, exist_ok=True)
        Image.fromarray(rgb).save(out / 'reference.png')
        Image.fromarray((before * 255).astype(np.uint8)).save(out / 'before.png')
        Image.fromarray((after * 255).astype(np.uint8)).save(out / 'after.png')
        Image.fromarray((np.clip(diff / DIFF_VMAX, 0, 1) * 255).astype(np.uint8)).save(out / 'diff.png')
        Image.fromarray(diff_rgb).save(out / 'diff_colorbar.png')
        Image.fromarray((np.clip(alpha_b, 0, 1) * 255).astype(np.uint8)).save(out / 'alpha_before.png')
        Image.fromarray((np.clip(alpha_a, 0, 1) * 255).astype(np.uint8)).save(out / 'alpha_after.png')
        before_img = Image.fromarray((before * 255).astype(np.uint8))
        after_img = Image.fromarray((after * 255).astype(np.uint8))
        duv, _, dok_raw = project(xyz[mask], w2c, K)
        dok = _in_frame(duv, dok_raw, K['width'], K['height'])
        deleted_left = int((dok_raw & (duv[:, 0] < 0)).sum())
        deleted_right = int((dok_raw & (duv[:, 0] >= K['width'])).sum())
        deleted_behind = int((~dok_raw).sum())
        _, cuv, _, cok = project_cells(cells, w2c, K)
        cok = _in_frame(cuv, cok, K['width'], K['height'])
        off_text = ('actual deleted centers in-frame %d/%d' %
                    (int(dok.sum()), int(mask.sum())))
        annotate(before_img, dict(K=K, w2c=w2c), cells, xyz, mask, survivors, radii,
                 out / 'before_overlay.png',
                 '%s 本批清理前  n=%d deleted=%d' % (group, n, int(mask.sum())),
                 off_text)
        annotate(after_img, dict(K=K, w2c=w2c), cells, xyz, mask, survivors, radii,
                 out / 'after_overlay.png',
                 '%s 本批清理后  n=%d deleted=%d' % (group, len(gm_on.get_xyz), int(mask.sum())),
                 off_text)
        crop_b = before_img.crop(crop)
        crop_a = after_img.crop(crop)
        crop_b.save(out / 'crop_before.png')
        crop_a.save(out / 'crop_after.png')
        panel = make_panel(
            [Image.fromarray(rgb), before_img, after_img,
             Image.fromarray(diff_rgb), Image.fromarray((alpha_b * 255).astype(np.uint8)),
             Image.fromarray((alpha_a * 255).astype(np.uint8))],
            ['参考RGB', '本批清理前', '本批清理后',
             '差分（固定色标0-%.2f）' % DIFF_VMAX, 'alpha 前', 'alpha 后'],
            out / 'panel.png',
            '%s  v%d  本批清理前/后同快照同相机  n=%d  删除=%d  cam_ts=%.3f' % (
                group, meta['version'], n, int(mask.sum()), cam_ts))
        summary['groups'][group] = dict(
            version=int(meta['version']), iteration=int(meta['iteration']),
            bag_time_sec=meta.get('bag_time_sec'), cam_ts=cam_ts,
            n=int(n), deleted=int(mask.sum()), success=meta.get('success'),
            n_total=meta.get('n_total'), n_match=meta.get('n_match'),
            moving_match=meta.get('moving_match'), static_match=meta.get('static_match'),
            roi_out=meta.get('roi_out'), rgb_source=rgb_source,
            diff_max=float(diff.max()), diff_mean=float(diff.mean()),
            diff_pixels_gt_005=int((diff > 0.05).sum()),
            diff_pixels_gt_010=int((diff > 0.10).sum()),
            alpha_delta_mean=float(np.abs(alpha_a - alpha_b).mean()),
            alpha_delta_pixels_gt_005=int((np.abs(alpha_a - alpha_b) > 0.05).sum()),
            deleted_in_frame=int(dok.sum()), deleted_total=int(mask.sum()),
            deleted_left=deleted_left, deleted_right=deleted_right,
            deleted_behind=deleted_behind,
            confirmed_in_frame=int(cok.sum()), confirmed_total=int(len(cells)),
            crop=list(map(int, crop)), panel=str(out / 'panel.png'))
        print(json.dumps(summary['groups'][group], indent=2, sort_keys=True))
    (OUT / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    return summary


if __name__ == '__main__':
    main()
