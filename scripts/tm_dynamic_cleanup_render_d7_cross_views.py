#!/usr/bin/env python3
"""SVC-D7 offline 2 snapshots x 3 pre-fixed cameras, before/after same pair.

No training, ROS, bag replay or cleanup change.  The two original pairs keep
their paths; the four cross pairs are explicitly marked as supplementary fixed
views with their model and camera times.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_dynamic_cleanup_render_d7_offline_render as base  # noqa: E402
from tm_dynamic_cleanup_render_d7_common import (  # noqa: E402
    load_cached_index, load_calib, load_label_rgb, make_camera, project,
    project as project_points, w2c_at,
)

PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_render_d7'
SNAP = PACKAGE / 'snapshots'
ROI_JSON = PACKAGE / 'rois_d7.json'
OUT = PACKAGE / 'renders'
CROSS = OUT / 'cross'
DIFF_VMAX = 0.25


def camera_specs(rois, index):
    by_uid = {int(r['uid']): r for r in rois['moving_rois']}
    roi_out = index['rgb_cache']['roi_out_max']
    return {
        'uid31': dict(name='uid31', kind='label', uid=31,
                      ts=float(by_uid[31]['label_header_ts']),
                      rgb=load_label_rgb(ROOT / by_uid[31]['frame_png']),
                      roi=by_uid[31], rgb_source=by_uid[31]['frame_png']),
        'uid79': dict(name='uid79', kind='label', uid=79,
                      ts=float(by_uid[79]['label_header_ts']),
                      rgb=load_label_rgb(ROOT / by_uid[79]['frame_png']),
                      roi=by_uid[79], rgb_source=by_uid[79]['frame_png']),
        'roi_out': dict(name='roi_out', kind='batch', uid=None,
                        ts=float(roi_out['rgb_ts']),
                        rgb=load_label_rgb(roi_out['png']), roi=None,
                        rgb_source=roi_out['png']),
    }


def camera_crop(cam, w2c, K, snapshots):
    if cam['roi'] is not None:
        c = np.asarray(cam['roi']['center'], dtype=np.float64)[None, :]
        uv, z, ok = project(c, w2c, K)
        if ok[0]:
            r = K['fx'] * float(cam['roi']['radius']) / max(z[0], 1e-6)
            return base.bbox_from_uv(uv, ok, K['width'], K['height'],
                                     pad=max(20, int(0.35 * r)))
    cells = snapshots['roi_out_max']['meta'].get('confirmed_cells') or []
    if cells:
        _, uv, _, ok = base.project_cells(cells, w2c, K)
        return base.bbox_from_uv(uv, ok, K['width'], K['height'], pad=40,
                                 min_size=120)
    return (0, 0, K['width'], K['height'])


def render_pair(model_name, cam_name, snap, cam, index, K, T_lc, T_il, crop):
    meta = snap['meta']
    state = snap['state']
    mask = snap['mask']
    n = len(mask)
    w2c = w2c_at(index, K, T_lc, T_il, cam['ts'])
    camera = make_camera(cam['rgb'], w2c, K, name='%s_%s' % (model_name, cam_name))
    bg = torch.zeros(3, device='cuda')
    gm_off = base.load_gaussians(state, None)
    gm_on = base.load_gaussians(state, mask)
    with torch.no_grad():
        off = base.render(camera, gm_off, base.SimpleNamespace(
            compute_cov3D_python=False, convert_SHs_python=False, depth_ratio=0.0), bg)
        on = base.render(camera, gm_on, base.SimpleNamespace(
            compute_cov3D_python=False, convert_SHs_python=False, depth_ratio=0.0), bg)
        deleted = base.load_gaussians(state, ~mask)
        only = base.render(camera, deleted, base.SimpleNamespace(
            compute_cov3D_python=False, convert_SHs_python=False, depth_ratio=0.0), bg)
    before = base.tensor_rgb(off['render'])
    after = base.tensor_rgb(on['render'])
    alpha_b = off['rend_alpha'].detach().cpu().numpy()[0]
    alpha_a = on['rend_alpha'].detach().cpu().numpy()[0]
    alpha_del = only['rend_alpha'].detach().cpu().numpy()[0]
    diff, diff_rgb = base.diff_image(before, after)
    vis = off['visibility_filter'].detach().cpu().numpy()
    radii = off['radii'].detach().cpu().numpy()
    duv, dz, dok_raw = project(state['_xyz'][mask], w2c, K)
    dok = base._in_frame(duv, dok_raw, K['width'], K['height'])
    cells = meta.get('confirmed_cells') or []
    _, cuv, _, cok_raw = base.project_cells(cells, w2c, K)
    cok = base._in_frame(cuv, cok_raw, K['width'], K['height'])
    active = int(mask.sum())
    deleted_vis = int(vis[mask].sum())
    deleted_radii_pos = int((radii[mask] > 0).sum())
    if active:
        r = radii[mask]
        r_mean = float(r.mean())
        r_max = float(r.max())
    else:
        r_mean = r_max = 0.0
    out = (OUT if model_name == 'uid31' and cam_name == 'uid31' else
           OUT / 'roi_out_max' if model_name == 'roi_out_max' and cam_name == 'roi_out' else
           CROSS / ('%s__%s' % (model_name, cam_name)))
    out.mkdir(parents=True, exist_ok=True)
    Image.fromarray(cam['rgb']).save(out / 'reference.png')
    Image.fromarray((before * 255).astype(np.uint8)).save(out / 'before.png')
    Image.fromarray((after * 255).astype(np.uint8)).save(out / 'after.png')
    Image.fromarray((np.clip(diff / DIFF_VMAX, 0, 1) * 255).astype(np.uint8)).save(out / 'diff.png')
    Image.fromarray(diff_rgb).save(out / 'diff_colorbar.png')
    Image.fromarray((np.clip(alpha_b, 0, 1) * 255).astype(np.uint8)).save(out / 'alpha_before.png')
    Image.fromarray((np.clip(alpha_a, 0, 1) * 255).astype(np.uint8)).save(out / 'alpha_after.png')
    Image.fromarray((np.clip(alpha_del, 0, 1) * 255).astype(np.uint8)).save(out / 'deleted_only_alpha.png')
    before_img = Image.fromarray((before * 255).astype(np.uint8))
    after_img = Image.fromarray((after * 255).astype(np.uint8))
    # Reuse the existing annotation helper with only the nearest survivors.
    surv_uv, _, surv_ok = project_points(state['_xyz'], w2c, K)
    if cam['roi'] is not None:
        c = np.asarray(cam['roi']['center'], dtype=np.float64)[None, :]
        puv, pz, pok = project_points(c, w2c, K)
        if pok[0]:
            rad = K['fx'] * float(cam['roi']['radius']) / max(pz[0], 1e-6)
            near = surv_ok & (np.abs(surv_uv[:, 0] - puv[0, 0]) <= 0.75 * rad) & \
                   (np.abs(surv_uv[:, 1] - puv[0, 1]) <= 0.75 * rad)
        else:
            near = np.zeros(n, dtype=bool)
    else:
        near = np.zeros(n, dtype=bool)
        if len(cells):
            _, ccuv, _, ccok = base.project_cells(cells, w2c, K)
            if ccok.any():
                p = ccuv[ccok]
                near = surv_ok & (surv_uv[:, 0] >= p[:, 0].min() - 40) & \
                       (surv_uv[:, 0] <= p[:, 0].max() + 40) & \
                       (surv_uv[:, 1] >= p[:, 1].min() - 40) & \
                       (surv_uv[:, 1] <= p[:, 1].max() + 40)
    near &= (~mask)
    idxs = np.flatnonzero(near)
    if len(idxs) > 40:
        idxs = idxs[:40]
    survivors = {int(i): dict(uv=tuple(surv_uv[i]), radius=float(radii[i]))
                 for i in idxs}
    off_text = ('actual deleted centers in-frame %d/%d; renderer-visible surfels %d/%d' %
                (int(dok.sum()), active, deleted_vis, active))
    title_pre = '%s × %s 本批清理前  n=%d deleted=%d' % (model_name, cam_name, n, active)
    title_post = '%s × %s 本批清理后  n=%d deleted=%d' % (model_name, cam_name, n - active, active)
    if (model_name, cam_name) not in (('uid31', 'uid31'), ('roi_out_max', 'roi_out')):
        title_pre = '补充固定视角 模型 %s 相机 %s 本批清理前' % (model_name, cam_name)
        title_post = '补充固定视角 模型 %s 相机 %s 本批清理后' % (model_name, cam_name)
    base.annotate(before_img, dict(K=K, w2c=w2c), cells, state['_xyz'], mask,
                  survivors, radii, out / 'before_overlay.png', title_pre, off_text)
    base.annotate(after_img, dict(K=K, w2c=w2c), cells, state['_xyz'], mask,
                  survivors, radii, out / 'after_overlay.png', title_post, off_text)
    crop_b = before_img.crop(crop)
    crop_a = after_img.crop(crop)
    crop_b.save(out / 'crop_before.png')
    crop_a.save(out / 'crop_after.png')
    header = ('%s × %s  v%d  模型时间 %.3f  相机时间 %.3f  删除=%d' %
              (model_name, cam_name, meta['version'], float(meta.get('bag_time_sec') or 0),
               cam['ts'], active))
    if (model_name, cam_name) not in (('uid31', 'uid31'), ('roi_out_max', 'roi_out')):
        header = '补充固定视角，模型时间 %.3f，相机时间 %.3f  %s × %s' % (
            float(meta.get('bag_time_sec') or 0), cam['ts'], model_name, cam_name)
    base.make_panel(
        [Image.fromarray(cam['rgb']), before_img, after_img,
         Image.fromarray(diff_rgb), Image.fromarray((alpha_b * 255).astype(np.uint8)),
         Image.fromarray((alpha_a * 255).astype(np.uint8))],
        ['参考RGB', '本批清理前', '本批清理后',
         '差分（固定色标0-%.2f）' % DIFF_VMAX, 'alpha 前', 'alpha 后'],
        out / 'panel.png', header)
    stats = dict(
        model=model_name, camera=cam_name, version=int(meta['version']),
        model_time_sec=float(meta.get('bag_time_sec') or 0), camera_time_sec=cam['ts'],
        pair_kind=('original' if (model_name, cam_name) in
                   (('uid31', 'uid31'), ('roi_out_max', 'roi_out')) else 'cross_supplement'),
        n=int(n), deleted=int(active), deleted_center_in_frame=int(dok.sum()),
        deleted_left=int((dok_raw & (duv[:, 0] < 0)).sum()),
        deleted_right=int((dok_raw & (duv[:, 0] >= K['width'])).sum()),
        deleted_behind=int((~dok_raw).sum()),
        deleted_renderer_visible=int(deleted_vis),
        deleted_radii_positive=int(deleted_radii_pos),
        deleted_radii_mean=round(r_mean, 4), deleted_radii_max=round(r_max, 4),
        deleted_only_alpha_pixels_gt_001=int((alpha_del > 0.01).sum()),
        deleted_only_alpha_pixels_gt_005=int((alpha_del > 0.05).sum()),
        deleted_only_alpha_max=float(alpha_del.max()),
        visible_gaussians=int(vis.sum()), visible_fraction=round(float(vis.mean()), 4),
        diff_max=float(diff.max()), diff_mean=float(diff.mean()),
        diff_pixels_gt_005=int((diff > 0.05).sum()),
        diff_pixels_gt_010=int((diff > 0.10).sum()),
        alpha_delta_mean=float(np.abs(alpha_a - alpha_b).mean()),
        confirmed_in_frame=int(cok.sum()), confirmed_total=int(len(cells)),
        crop=list(map(int, crop)), panel=str(out / 'panel.png'))
    return stats


def main():
    rois = json.loads(ROI_JSON.read_text())
    index = load_cached_index(PACKAGE)
    K, T_lc, T_il = load_calib()
    cams = camera_specs(rois, index)
    snaps = {}
    for name in ('uid31', 'roi_out_max'):
        state = dict(np.load(SNAP / name / 'state.npz'))
        meta = json.loads((SNAP / name / 'meta.json').read_text())
        mask = np.asarray(np.load(SNAP / name / 'mask.npy'), dtype=bool)
        snaps[name] = dict(state=state, meta=meta, mask=mask)
    # One fixed crop per camera, independent of the model being shown.
    crops = {}
    for cam_name, cam in cams.items():
        w2c = w2c_at(index, K, T_lc, T_il, cam['ts'])
        crops[cam_name] = camera_crop(cam, w2c, K, snaps)
    summary = dict(schema='tmr-d7-cross-view-summary-v1',
                   cameras={name: dict(time=float(cam['ts']), rgb_source=cam['rgb_source'])
                            for name, cam in cams.items()},
                   snapshots={name: dict(version=int(snaps[name]['meta']['version']),
                                         time=float(snaps[name]['meta'].get('bag_time_sec') or 0),
                                         active_sh=int(snaps[name]['meta']['active_sh_degree']))
                              for name in snaps},
                   pairs={}, missing_groups=['uid79_time_window_snapshot'],
                   activation_check={})
    # Verify raw parameters are activated exactly once by GaussianModel.
    for name, snap in snaps.items():
        gm = base.load_gaussians(snap['state'], None)
        raw_s = torch.from_numpy(snap['state']['_scaling']).cuda()
        raw_o = torch.from_numpy(snap['state']['_opacity']).cuda()
        raw_r = torch.from_numpy(snap['state']['_rotation']).cuda()
        r_norm = raw_r.norm(dim=1, keepdim=True).clamp_min(1e-12)
        summary['activation_check'][name] = dict(
            scaling_exp_allclose=bool(torch.allclose(
                gm.get_scaling, torch.exp(raw_s), atol=1e-6)),
            opacity_sigmoid_allclose=bool(torch.allclose(
                gm.get_opacity, torch.sigmoid(raw_o), atol=1e-6)),
            rotation_normalize_allclose=bool(torch.allclose(
                gm.get_rotation, raw_r / r_norm, atol=1e-6)),
            raw_scaling_min=float(raw_s.min()), raw_scaling_max=float(raw_s.max()),
            raw_opacity_min=float(raw_o.min()), raw_opacity_max=float(raw_o.max()),
            raw_rotation_norm_min=float(r_norm.min()),
            raw_rotation_norm_max=float(r_norm.max()))
    for model_name, snap in snaps.items():
        for cam_name, cam in cams.items():
            stats = render_pair(model_name, cam_name, snap, cam, index, K, T_lc, T_il,
                                crops[cam_name])
            summary['pairs']['%s__%s' % (model_name, cam_name)] = stats
            print(json.dumps(stats, indent=2, sort_keys=True))
    (OUT / 'cross_summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    return summary


if __name__ == '__main__':
    main()
