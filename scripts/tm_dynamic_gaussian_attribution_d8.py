#!/usr/bin/env python3
"""SVC-D8: offline alpha*T forward-contribution attribution.

Evidence source is fixed to the D7 roi_out_max snapshot and the uid31 label
camera.  No training, ROS, bag replay, cleanup rule change or production code
change is performed.

Pipeline:
  1. Load the D7 pre-prune state and uid31 camera/calibration.
  2. Run the production renderer once (for validation).
  3. Run the private decoder extension, which executes the same production
     forward but exposes the already-sorted point list and tile ranges.
  4. Replay the real per-pixel 2DGS compositing in that exact sorted order.
     For every pixel record top1/top8 maps; for every Gaussian accumulate the
     full alpha*T weight over the person rectangle and the adjacent background
     ring.  Region rankings therefore use ALL weights, not only top-K.
  5. Save figures, tables, machine JSON, commands and validation metrics.

Diagnostic only.  Does not import from /tmp and does not modify D7 evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts'),
                str(ROOT / 'scripts' / 'd8_attribution_ext')]

from gaussian_renderer import render  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from tm_dynamic_cleanup_render_d7_common import (  # noqa: E402
    load_cached_index, load_calib, load_label_rgb, make_camera, project, w2c_at,
)
import d8_attribution_cuda as ext  # noqa: E402

PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_render_d7'
SNAP = PACKAGE / 'snapshots/roi_out_max'
OUT = ROOT / 'output/s6/tmr_preflight/dynamic_gaussian_attribution_d8'
REPORT = ROOT / 'docs/stage6/tmr_preflight/tm_dynamic_gaussian_attribution_report.md'
UID = 31
TOPK_MAX = 32
BAND_PX = 24
CELL_M = 0.1
NEAR_N = 0.2
FILTER_INV_SQUARE = 2.0
ALPHA_MIN = 1.0 / 255.0

torch.backends.cuda.matmul.allow_tf32 = False
torch.backends.cudnn.allow_tf32 = False
torch.set_grad_enabled(False)


def jfloat(x):
    return None if x is None else float(x)


def jint(x):
    return None if x is None else int(x)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def rect_person_mask(w, h, rect):
    x0, y0 = float(rect[0][0]), float(rect[0][1])
    x1, y1 = float(rect[1][0]), float(rect[1][1])
    xs = np.arange(w, dtype=np.float64) + 0.5
    ys = np.arange(h, dtype=np.float64) + 0.5
    mx = (xs > x0) & (xs < x1)
    my = (ys > y0) & (ys < y1)
    return np.outer(my, mx)


def rect_distance(w, h, rect):
    x0, y0 = float(rect[0][0]), float(rect[0][1])
    x1, y1 = float(rect[1][0]), float(rect[1][1])
    xs = np.arange(w, dtype=np.float64) + 0.5
    ys = np.arange(h, dtype=np.float64) + 0.5
    dx = np.maximum(np.maximum(x0 - xs, xs - x1), 0.0)
    dy = np.maximum(np.maximum(y0 - ys, ys - y1), 0.0)
    return np.sqrt(dy[:, None] ** 2 + dx[None, :] ** 2)


def region_from_mask(mask, array):
    return array[mask]


def stable_region_stats(weights, ids):
    total = float(weights.sum())
    order = np.argsort(-weights, kind='stable')
    nz = order[weights[order] > 0]
    if len(nz) == 0:
        return dict(total=0.0, order=nz, rank=np.full(len(weights), -1, dtype=np.int64),
                    cum=np.zeros(0, dtype=np.float64), n80=0, n90=0,
                    ids80=[], ids90=[], top8=[], top32=[],
                    top8_share=0.0, top32_share=0.0,
                    n80_share=0.0, n90_share=0.0)
    cum = np.cumsum(weights[nz], dtype=np.float64)
    n80 = int(np.searchsorted(cum, 0.8 * total) + 1)
    n90 = int(np.searchsorted(cum, 0.9 * total) + 1)
    rank = np.full(len(weights), -1, dtype=np.int64)
    rank[nz] = np.arange(1, len(nz) + 1)
    top8_ids = nz[:8].astype(np.int64).tolist()
    top32_ids = nz[:32].astype(np.int64).tolist()
    return dict(
        total=total, order=nz, rank=rank, cum=cum,
        n80=n80, n90=n90,
        ids80=nz[:n80].astype(np.int64).tolist(),
        ids90=nz[:n90].astype(np.int64).tolist(),
        top8=top8_ids, top32=top32_ids,
        top8_share=float(cum[min(7, len(cum) - 1)] / total),
        top32_share=float(cum[min(31, len(cum) - 1)] / total),
        n80_share=float(cum[n80 - 1] / total),
        n90_share=float(cum[n90 - 1] / total),
    )


def top_list(stats, weights, n=32):
    out = []
    for i in stats['order'][:n]:
        i = int(i)
        out.append(dict(id=i, weight=float(weights[i]),
                        share=float(weights[i] / stats['total']),
                        cumulative=float(stats['cum'][int(stats['rank'][i] - 1)] / stats['total'])))
    return out


def topk_ids(stats, n):
    return [int(i) for i in stats['order'][:n]]


def color_for_id(i):
    if i < 0:
        return (0, 0, 0)
    v = (int(i) * 2654435761) & 0xFFFFFFFF
    return (40 + (v & 0xFF) * 200 // 255,
            40 + ((v >> 8) & 0xFF) * 200 // 255,
            40 + ((v >> 16) & 0xFF) * 200 // 255)


def draw_regions(rgb, person, background, cam, confirmed_uv, deleted_uv,
                 out_path, title):
    from PIL import Image, ImageDraw, ImageFont
    arr = np.asarray(rgb).copy()
    # tint background ring blue, person rectangle green outline
    bg = background.copy()
    arr[bg] = (0.65 * arr[bg] + 0.35 * np.array([40, 110, 255])).astype(np.uint8)
    im = Image.fromarray(arr)
    draw = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 12)
    except OSError:
        font = ImageFont.load_default()
    x0, y0 = cam['rect'][0]
    x1, y1 = cam['rect'][1]
    draw.rectangle((x0, y0, x1, y1), outline=(0, 255, 80), width=2)
    for x, y in confirmed_uv:
        if 0 <= x < im.width and 0 <= y < im.height:
            draw.line((x - 4, y, x + 4, y), fill=(0, 255, 255), width=1)
            draw.line((x, y - 4, x, y + 4), fill=(0, 255, 255), width=1)
    for x, y in deleted_uv:
        if 0 <= x < im.width and 0 <= y < im.height:
            draw.line((x - 4, y - 4, x + 4, y + 4), fill=(255, 60, 60), width=1)
            draw.line((x - 4, y + 4, x + 4, y - 4), fill=(255, 60, 60), width=1)
    draw.rectangle((0, 0, im.width - 1, 22), fill=(0, 0, 0))
    draw.text((4, 3), title, font=font, fill=(255, 255, 255))
    im.save(out_path)
    return im


def save_rgb(array, path):
    from PIL import Image
    Image.fromarray((np.clip(array, 0, 1) * 255).astype(np.uint8)).save(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--no-figures', action='store_true')
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t_start = time.time()

    # ---------------------------------------------------------------- evidence
    state = dict(np.load(SNAP / 'state.npz'))
    mask = np.load(SNAP / 'mask.npy').astype(bool)
    meta = json.loads((SNAP / 'meta.json').read_text())
    rois = json.loads((PACKAGE / 'rois_d7.json').read_text())
    roi = [r for r in rois['moving_rois'] if int(r['uid']) == UID][0]
    rgb = load_label_rgb(ROOT / roi['frame_png'])
    idx = load_cached_index(PACKAGE)
    K, T_lc, T_il = load_calib()
    w2c = w2c_at(idx, K, T_lc, T_il, float(roi['label_header_ts']))
    cam = make_camera(rgb, w2c, K, name='d8_uid31', uid=UID)
    H, W = cam.image_height, cam.image_width
    assert (H, W) == (240, 320), (H, W)
    rect = roi['rectangle']

    person = rect_person_mask(W, H, rect)
    dist = rect_distance(W, H, rect)
    background = (~person) & (dist > 0.0) & (dist <= BAND_PX)
    np.savez_compressed(out / 'region_masks.npz', person=person, background=background,
                        rect_distance=dist.astype(np.float32))

    # ---------------------------------------------------------------- model
    gm = GaussianModel(int(state['max_sh_degree']))
    for name in ('_xyz', '_features_dc', '_features_rest', '_opacity',
                 '_scaling', '_rotation'):
        setattr(gm, name, torch.from_numpy(np.ascontiguousarray(state[name])).cuda())
    gm.active_sh_degree = int(state['active_sh_degree'])
    P = int(state['_xyz'].shape[0])
    bg_color = torch.zeros(3, device='cuda')
    pipe = SimpleNamespace(compute_cov3D_python=False, convert_SHs_python=False,
                           depth_ratio=0.0)
    with torch.no_grad():
        prod = render(cam, gm, pipe, bg_color)

    prod_rgb = prod['render'].detach().float().cpu().numpy()          # 3,H,W
    prod_alpha = prod['rend_alpha'].detach().float().cpu().numpy()[0]  # H,W
    prod_radii = prod['radii'].detach().int().cpu().numpy()            # P

    # ---------------------------------------------------------------- decode
    t_decode = time.time()
    o = ext.forward_decode(
        bg_color, gm.get_xyz, torch.Tensor([]).cuda(), gm.get_opacity,
        gm.get_scaling, gm.get_rotation, 1.0, torch.Tensor([]).cuda(),
        cam.world_view_transform, cam.full_proj_transform,
        math.tan(cam.FoVx * 0.5), math.tan(cam.FoVy * 0.5),
        cam.image_height, cam.image_width, gm.get_features,
        gm.active_sh_degree, cam.camera_center, False, False)
    color, attr_alpha_t, radii_t, num_t, depths, means2d, transmat, normal_op, rgb_sh, pointlist, ncontrib, accum, ranges = o
    decode_sec = time.time() - t_decode
    num_rendered = int(num_t.item())
    color = color.detach().float().cpu().numpy()
    attr_alpha = attr_alpha_t.detach().float().cpu().numpy()[0]
    radii = radii_t.detach().int().cpu().numpy()

    # ---------------------------------------------------------------- validate
    vis = prod_radii > 0
    op_act = gm.get_opacity.detach().float().cpu().numpy().reshape(-1)
    nop = normal_op.detach().float().cpu().numpy().reshape(-1, 4)
    rgb_dec = rgb_sh.detach().float().cpu().numpy().reshape(-1, 3)
    col_ref = np.clip(0.28209479177387814 * state['_features_dc'][:, 0, :] + 0.5, 0.0, None)
    dep = depths.detach().float().cpu().numpy().reshape(-1)
    m2 = means2d.detach().float().cpu().numpy().reshape(-1, 2)
    tm = transmat.detach().float().cpu().numpy().reshape(-1, 9)
    valid_checks = dict(
        visible_rows=int(vis.sum()),
        radii_equal_production=bool(np.array_equal(radii, prod_radii)),
        opacity_max_abs_err_visible=float(np.max(np.abs(nop[vis, 3] - op_act[vis]))) if vis.any() else None,
        rgb_max_abs_err_visible=float(np.max(np.abs(rgb_dec[vis] - col_ref[vis]))) if vis.any() else None,
        depth_min_visible=float(dep[vis].min()) if vis.any() else None,
        depth_max_visible=float(dep[vis].max()) if vis.any() else None,
        means2d_finite_visible=bool(np.isfinite(m2[vis]).all()) if vis.any() else None,
        transmat_finite_visible=bool(np.isfinite(tm[vis]).all()) if vis.any() else None,
        production_rgb_vs_private_forward_max_abs=float(np.max(np.abs(color - prod_rgb))),
        production_alpha_vs_private_forward_max_abs=float(np.max(np.abs(attr_alpha - prod_alpha))),
        num_rendered=num_rendered,
        decoded_pointlist_len=int(pointlist.numel()),
    )
    # The private forward is the same production path; the replay is validated
    # separately below.  radii>0 is the only gate for field checks.

    # ---------------------------------------------------------------- replay
    m2_g = means2d.reshape(-1, 2).cuda().float()
    tm_g = transmat.reshape(-1, 9).cuda().float()
    nop_g = normal_op.reshape(-1, 4).cuda().float()
    rgb_g = rgb_sh.reshape(-1, 3).cuda().float()
    pl_g = pointlist.cuda().int()
    rng_g = ranges.cuda().int().reshape(-1, 2)
    gx = (W + 15) // 16
    gy = (H + 15) // 16

    C_img = torch.zeros(H, W, 3, device='cuda')
    T_img = torch.ones(H, W, device='cuda')
    top1_w = torch.zeros(H, W, device='cuda')
    top1_id = torch.full((H, W), -1, dtype=torch.int32, device='cuda')
    top8_w = torch.zeros(H, W, device='cuda')
    top1_w_flat = top1_w.view(-1)
    top1_id_flat = top1_id.view(-1)
    top8_w_flat = top8_w.view(-1)
    gw_person = torch.zeros(P, device='cuda')
    gw_bg = torch.zeros(P, device='cuda')
    gw_total = torch.zeros(P, device='cuda')

    person_t = torch.from_numpy(person.reshape(-1)).cuda()
    bg_t = torch.from_numpy(background.reshape(-1)).cuda()

    t_replay = time.time()
    for ty in range(gy):
        for tx in range(gx):
            tile = ty * gx + tx
            s, e = int(rng_g[tile, 0]), int(rng_g[tile, 1])
            if e <= s:
                continue
            ids = pl_g[s:e].long()
            xs = torch.arange(tx * 16, min(tx * 16 + 16, W), device='cuda')
            ys = torch.arange(ty * 16, min(ty * 16 + 16, H), device='cuda')
            px = xs[None, :].expand(len(ys), len(xs))
            py = ys[:, None].expand(len(ys), len(xs))
            npix = px.numel()
            pf = torch.stack([px.reshape(-1).float(), py.reshape(-1).float()], 1)
            flat = (py.reshape(-1) * W + px.reshape(-1)).long()

            xy = m2_g[ids]
            Tu = tm_g[ids, 0:3]
            Tv = tm_g[ids, 3:6]
            Tw = tm_g[ids, 6:9]
            k = pf[:, 0, None, None] * Tw[None, :, :] - Tu[None, :, :]
            l = pf[:, 1, None, None] * Tw[None, :, :] - Tv[None, :, :]
            p = torch.cross(k, l, dim=2)
            pz = p[:, :, 2]
            valid = pz != 0
            safe = torch.where(valid, pz, torch.ones_like(pz))
            sx = p[:, :, 0] / safe
            sy = p[:, :, 1] / safe
            rho3 = sx * sx + sy * sy
            dx = xy[None, :, 0] - pf[:, 0, None]
            dy = xy[None, :, 1] - pf[:, 1, None]
            rho2 = FILTER_INV_SQUARE * (dx * dx + dy * dy)
            rho = torch.minimum(rho3, rho2)
            depth = sx * Tw[None, :, 0] + sy * Tw[None, :, 1] + Tw[None, :, 2]
            opa = nop_g[ids, 3]
            alpha = torch.clamp(opa[None, :] * torch.exp(-0.5 * rho), max=0.99)
            valid = valid & (depth >= NEAR_N) & (alpha >= ALPHA_MIN)
            a = torch.where(valid, alpha, torch.zeros_like(alpha))
            tinc = torch.cumprod(1.0 - a, dim=1)
            tbefore = torch.cat([torch.ones(npix, 1, device='cuda'), tinc[:, :-1]], dim=1)
            term = (a > 0) & (tinc < 1e-4)
            jterm = torch.where(
                term.any(dim=1),
                term.float().argmax(dim=1),
                torch.full((npix,), a.shape[1], device='cuda', dtype=torch.long))
            jj = torch.arange(a.shape[1], device='cuda')[None, :]
            keep = jj < jterm[:, None]
            w = torch.where(keep, a * tbefore, torch.zeros_like(a))

            rgb_ids = rgb_g[ids]
            cblk = (w[:, :, None] * rgb_ids[None, :, :]).sum(dim=1)
            tfin = torch.where(
                jterm < a.shape[1],
                tbefore[torch.arange(npix, device='cuda'), jterm.clamp(max=a.shape[1] - 1)],
                tinc[:, -1])
            C_img[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1] = cblk.reshape(len(ys), len(xs), 3)
            T_img[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1] = tfin.reshape(len(ys), len(xs))

            # full per-Gaussian aggregation
            gw_total.index_add_(0, ids, w.sum(dim=0))
            psel = person_t[flat]
            if bool(psel.any()):
                gw_person.index_add_(0, ids, w[psel].sum(dim=0))
            bsel = bg_t[flat]
            if bool(bsel.any()):
                gw_bg.index_add_(0, ids, w[bsel].sum(dim=0))

            # pixel top1/top8 maps (region rankings above use ALL weights)
            kk = min(8, a.shape[1])
            vals, inds = torch.topk(w, k=kk, dim=1)
            w0 = vals[:, 0]
            id0 = ids[inds[:, 0]]
            top1_w_flat[flat] = w0
            top1_id_flat[flat] = torch.where(w0 > 0, id0, torch.full_like(id0, -1)).int()
            top8_w_flat[flat] = vals.sum(dim=1)

    replay_sec = time.time() - t_replay
    alpha_replay = (1.0 - T_img).cpu().numpy()
    rgb_replay = C_img.cpu().numpy().transpose(2, 0, 1)
    top1_w_np = top1_w.cpu().numpy()
    top1_id_np = top1_id.cpu().numpy()
    top8_w_np = top8_w.cpu().numpy()
    person_w = gw_person.cpu().numpy().astype(np.float64)
    bg_w = gw_bg.cpu().numpy().astype(np.float64)
    total_w = gw_total.cpu().numpy().astype(np.float64)

    validation = dict(
        **valid_checks,
        replay_rgb_max_abs_vs_production=float(np.max(np.abs(rgb_replay - prod_rgb))),
        replay_alpha_max_abs_vs_production=float(np.max(np.abs(alpha_replay - prod_alpha))),
        replay_alpha_mean=float(alpha_replay.mean()),
        production_alpha_mean=float(prod_alpha.mean()),
        alpha_saturated_pixels_gt_0999=int((alpha_replay > 0.999).sum()),
        person_pixels=int(person.sum()),
        background_pixels=int(background.sum()),
        person_alpha_sum=float(alpha_replay[person].sum()),
        background_alpha_sum=float(alpha_replay[background].sum()),
        person_full_weight_sum=float(person_w.sum()),
        background_full_weight_sum=float(bg_w.sum()),
        total_full_weight_sum=float(total_w.sum()),
        total_alpha_sum=float(alpha_replay.sum()),
        person_weight_vs_alpha_abs=float(abs(person_w.sum() - alpha_replay[person].sum())),
        background_weight_vs_alpha_abs=float(abs(bg_w.sum() - alpha_replay[background].sum())),
        total_weight_vs_alpha_abs=float(abs(total_w.sum() - alpha_replay.sum())),
    )

    # ---------------------------------------------------------------- rankings
    ps = stable_region_stats(person_w, np.arange(P))
    bs = stable_region_stats(bg_w, np.arange(P))
    ts = stable_region_stats(total_w, np.arange(P))

    # per-Gaussian derived fields
    xyz = state['_xyz'].astype(np.float64)
    scales = np.exp(state['_scaling'].astype(np.float64))
    max_scale = scales.max(axis=1)
    min_scale = scales.min(axis=1)
    opacity = (1.0 / (1.0 + np.exp(-state['_opacity'].astype(np.float64).reshape(-1))))
    confirmed_cells = [tuple(int(v) for v in c) for c in (meta.get('confirmed_cells') or [])]
    confirmed_set = set(confirmed_cells)
    confirmed_centers = (np.asarray(confirmed_cells, dtype=np.float64) + 0.5) * CELL_M if confirmed_cells else np.zeros((0, 3))
    cell_of = np.floor(xyz / CELL_M).astype(np.int64)
    confirmed_hit = np.zeros(P, dtype=bool)
    for i in range(P):
        confirmed_hit[i] = tuple(int(v) for v in cell_of[i]) in confirmed_set
    if len(confirmed_centers):
        # nearest confirmed centre distance (all P; used only for reporting)
        d2 = ((xyz[:, None, :] - confirmed_centers[None, :, :]) ** 2).sum(axis=2)
        nearest_conf = np.sqrt(d2.min(axis=1))
    else:
        nearest_conf = np.full(P, np.inf)

    top1_count = np.bincount(top1_id_np.reshape(-1)[top1_w_np.reshape(-1) > 0],
                             minlength=P).astype(np.int64)
    top1_wsum = np.bincount(top1_id_np.reshape(-1)[top1_w_np.reshape(-1) > 0],
                            weights=top1_w_np.reshape(-1)[top1_w_np.reshape(-1) > 0],
                            minlength=P).astype(np.float64)

    def pixel_top1_summary(mask):
        ids = top1_id_np[mask]
        vals = top1_w_np[mask]
        t8 = top8_w_np[mask]
        alp = alpha_replay[mask]
        valid = ids >= 0
        cnt = np.bincount(ids[valid], minlength=P)
        wsum = np.bincount(ids[valid], weights=vals[valid], minlength=P)
        order = np.argsort(-cnt)[:12]
        top = []
        for i in order:
            if cnt[i] == 0:
                continue
            top.append(dict(id=int(i), count=int(cnt[i]),
                            fraction=float(cnt[i] / max(1, int(mask.sum()))),
                            top1_weight_sum=float(wsum[i])))
        return dict(
            pixels=int(mask.sum()),
            top1_weight_mean=float(vals.mean()),
            top8_weight_mean=float(t8.mean()),
            top8_over_alpha_mean=float((t8 / np.maximum(alp, 1e-9)).mean()),
            top1_pixels_nonzero=int(valid.sum()),
            top_ids=top,
        )

    pixel_person = pixel_top1_summary(person)
    pixel_bg = pixel_top1_summary(background)

    def rank_of(stats, i):
        r = int(stats['rank'][i])
        if r <= 0:
            return None, None
        return r, float(stats['cum'][r - 1] / stats['total'])

    def row(i):
        pr, pc = rank_of(ps, int(i))
        br, bc = rank_of(bs, int(i))
        pw, bw = float(person_w[i]), float(bg_w[i])
        mx = max(pw, bw, 1e-30)
        return dict(
            id=int(i), x=float(xyz[i, 0]), y=float(xyz[i, 1]), z=float(xyz[i, 2]),
            scale_a=float(scales[i, 0]), scale_b=float(scales[i, 1]),
            min_scale=float(min_scale[i]), max_scale=float(max_scale[i]),
            opacity=float(opacity[i]),
            person_weight=pw, background_weight=bw,
            person_share=float(pw / ps['total']) if ps['total'] > 0 else None,
            background_share=float(bw / bs['total']) if bs['total'] > 0 else None,
            person_rank=pr, person_cumulative=pc,
            background_rank=br, background_cumulative=bc,
            cross_region_ratio=float(min(pw, bw) / mx) if mx > 0 else 0.0,
            dominant='person' if pw >= bw else 'background',
            mask_hit=bool(mask[i]),
            confirmed_hit=bool(confirmed_hit[i]),
            confirmed_cell=list(map(int, cell_of[i])),
            nearest_confirmed_dist=float(nearest_conf[i]) if np.isfinite(nearest_conf[i]) else None,
            top1_pixel_count=int(top1_count[i]),
            top1_weight_sum=float(top1_wsum[i]),
            projected_radius_px=int(prod_radii[i]) if prod_radii[i] > 0 else 0,
        )

    # union of top32 from either region plus all IDs needed for 80/90
    main_ids = set(ps['top32']) | set(bs['top32']) | set(ps['ids80']) | set(bs['ids80']) | set(ps['ids90']) | set(bs['ids90'])
    main_ids = sorted(main_ids, key=lambda i: -max(person_w[i] / max(ps['total'], 1e-30),
                                                   bg_w[i] / max(bs['total'], 1e-30)))
    main_rows = [row(i) for i in main_ids]

    # deleted rows
    del_ids = np.flatnonzero(mask).astype(int).tolist()
    del_rows = [row(i) for i in del_ids]

    # scale / cross-region summaries
    def scale_summary(weights, name):
        total = float(weights.sum())
        if total <= 0:
            return dict(total=0.0, w_gt1=0.0, w_gt3=0.0, frac_gt1=0.0, frac_gt3=0.0,
                        weighted_median_max_scale=None, cross_any=0.0, cross_ratio_gt01=0.0,
                        cross_ratio_gt05=0.0)
        ratio = np.minimum(person_w, bg_w) / np.maximum(np.maximum(person_w, bg_w), 1e-30)
        order = np.argsort(max_scale, kind='stable')
        sw = np.cumsum(weights[order])
        wm = float(max_scale[order][min(len(order) - 1, np.searchsorted(sw, 0.5 * total))])
        return dict(
            total=total,
            w_gt1=float(weights[max_scale > 1.0].sum()),
            w_gt3=float(weights[max_scale > 3.0].sum()),
            frac_gt1=float(weights[max_scale > 1.0].sum() / total),
            frac_gt3=float(weights[max_scale > 3.0].sum() / total),
            weighted_median_max_scale=wm,
            cross_any=float(weights[(person_w > 0) & (bg_w > 0)].sum() / total),
            cross_ratio_gt01=float(weights[ratio > 0.1].sum() / total),
            cross_ratio_gt05=float(weights[ratio > 0.5].sum() / total),
        )

    scale_person = scale_summary(person_w, 'person')
    scale_bg = scale_summary(bg_w, 'background')

    # confirmed / mask summary
    confirmed_summary = dict(
        confirmed_cells=len(confirmed_cells),
        all_center_hits=int(confirmed_hit.sum()),
        person_weight_from_confirmed=float(person_w[confirmed_hit].sum()),
        background_weight_from_confirmed=float(bg_w[confirmed_hit].sum()),
        person_confirmed_share=float(person_w[confirmed_hit].sum() / ps['total']) if ps['total'] > 0 else None,
        background_confirmed_share=float(bg_w[confirmed_hit].sum() / bs['total']) if bs['total'] > 0 else None,
        main_confirmed_hits=int(sum(1 for r in main_rows if r['confirmed_hit'])),
    )
    mask_summary = dict(
        deleted_total=int(mask.sum()),
        deleted_with_person_weight=int(((mask) & (person_w > 0)).sum()),
        deleted_with_background_weight=int(((mask) & (bg_w > 0)).sum()),
        deleted_person_weight=float(person_w[mask].sum()),
        deleted_background_weight=float(bg_w[mask].sum()),
        deleted_person_share=float(person_w[mask].sum() / ps['total']) if ps['total'] > 0 else None,
        deleted_background_share=float(bg_w[mask].sum() / bs['total']) if bs['total'] > 0 else None,
        deleted_top1_pixels=int(top1_count[mask].sum()),
        deleted_main_top8_person=bool(any(r['id'] in ps['top8'] for r in del_rows)),
        deleted_main_top8_background=bool(any(r['id'] in bs['top8'] for r in del_rows)),
    )

    def stats_block(s):
        return dict(
            total_weight=float(s['total']),
            nonzero=int(len(s['order'])),
            n80=int(s['n80']), n90=int(s['n90']),
            top8=top_list(s, person_w if s is ps else bg_w if s is bs else total_w, 8),
            top32=top_list(s, person_w if s is ps else bg_w if s is bs else total_w, 32),
            top8_share=float(s['top8_share']), top32_share=float(s['top32_share']),
            ids80=[int(i) for i in s['ids80']],
            ids90=[int(i) for i in s['ids90']],
            top8_sufficient_80=bool(s['n80'] <= 8),
            top8_sufficient_90=bool(s['n90'] <= 8),
            expand_to_32=bool(s['n80'] > 8),
        )

    stats = dict(
        schema='tm-d8-forward-attribution-v1',
        created_unix=time.time(),
        elapsed_sec=None,
        uid=UID,
        evidence=dict(
            snapshot=str(SNAP.relative_to(ROOT)),
            state_sha256=sha256(SNAP / 'state.npz'),
            mask_sha256=sha256(SNAP / 'mask.npy'),
            meta_sha256=sha256(SNAP / 'meta.json'),
            version=int(meta['version']), iteration=int(meta['iteration']),
            bag_time_sec=meta.get('bag_time_sec'), n_total=int(meta['n_total']),
            delete_n=int(meta['delete_n']), confirmed_cells=int(meta['cells']),
            snapshot_time_sec=float(meta['bag_time_sec']),
            snapshot_bag_progress_sec=float(meta['bag_progress_sec']),
            camera_label_ts=float(roi['label_header_ts']),
            camera_bag_progress_sec=float(roi['label_header_ts'] - rois['bag_start_sec']),
            camera_time_delta_sec=float(roi['label_header_ts'] - meta['bag_time_sec']),
            frame_png=roi['frame_png'], frame_png_sha256=roi.get('frame_png_sha256'),
            label_json=roi['label_json'], label_json_sha256=roi.get('label_json_sha256'),
            pose_chain='lidar_legacy',
            resolution=[W, H], background='black', active_sh_degree=int(gm.active_sh_degree),
            rect=rect,
            note='uid31 camera is 9.72 s earlier than the roi_out_max snapshot; approximate '
                 'fixed view, not the deletion instant and not proof of dynamic identity.',
        ),
        camera=dict(fx=float(K['fx']), fy=float(K['fy']), cx=float(K['cx']), cy=float(K['cy']),
                    width=int(K['width']), height=int(K['height'])),
        regions=dict(
            person='pixel centres strictly inside the labelme dynamic rectangle; no semantic segmentation available',
            background='pixel centres outside person and within %.1f px Euclidean distance of the rectangle' % BAND_PX,
            person_pixels=int(person.sum()), background_pixels=int(background.sum()),
            person_fraction=float(person.mean()), background_fraction=float(background.mean()),
        ),
        validation=validation,
        attribution=dict(
            method='private production forward (renamed symbols) + replay of real sorted point_list, '
                   'same alpha/threshold/early termination; full alpha*T aggregation, not top-k-only',
            topk_max=TOPK_MAX,
            person=stats_block(ps),
            background=stats_block(bs),
            all_pixels=stats_block(ts),
            pixel_top1=dict(person=pixel_person, background=pixel_bg),
            scale_person=scale_person,
            scale_background=scale_bg,
            confirmed=confirmed_summary,
            mask=mask_summary,
        ),
        main_contributors=main_rows,
        deleted_rows=del_rows,
        environment=dict(
            python=sys.version.split()[0], torch=torch.__version__,
            cuda=torch.version.cuda, gpu=torch.cuda.get_device_name(0),
            numpy=np.__version__, platform=platform.platform(),
            command=' '.join([sys.executable] + sys.argv),
        ),
        timings=dict(decode_sec=decode_sec, replay_sec=replay_sec),
    )
    stats['elapsed_sec'] = time.time() - t_start
    (out / 'stats.json').write_text(json.dumps(stats, indent=2, sort_keys=True, allow_nan=False) + '\n')

    # CSV tables
    import csv
    fields = ['id', 'x', 'y', 'z', 'scale_a', 'scale_b', 'min_scale', 'max_scale',
              'opacity', 'person_weight', 'background_weight', 'person_share',
              'background_share', 'person_rank', 'person_cumulative', 'background_rank',
              'background_cumulative', 'cross_region_ratio', 'dominant', 'mask_hit',
              'confirmed_hit', 'confirmed_cell', 'nearest_confirmed_dist',
              'top1_pixel_count', 'top1_weight_sum', 'projected_radius_px']
    with open(out / 'main_contributors.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in main_rows:
            rr = dict(r)
            rr['confirmed_cell'] = ' '.join(map(str, rr['confirmed_cell']))
            w.writerow({k: rr[k] for k in fields})
    with open(out / 'deleted_rows.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in del_rows:
            rr = dict(r)
            rr['confirmed_cell'] = ' '.join(map(str, rr['confirmed_cell']))
            w.writerow({k: rr[k] for k in fields})

    # full per-Gaussian weights for reproducibility
    np.savez_compressed(out / 'per_gaussian_weights.npz',
                        person_weight=person_w.astype(np.float32),
                        background_weight=bg_w.astype(np.float32),
                        total_weight=total_w.astype(np.float32),
                        top1_count=top1_count, top1_weight_sum=top1_wsum.astype(np.float32),
                        mask=mask, confirmed_hit=confirmed_hit,
                        xyz=xyz.astype(np.float32), scale=scales.astype(np.float32),
                        opacity=opacity.astype(np.float32))

    # cumulative ID lists
    for name, s, weights in (('person', ps, person_w), ('background', bs, bg_w)):
        with open(out / ('cumulative_%s.csv' % name), 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['rank', 'id', 'weight', 'share', 'cumulative_share', 'region_total'])
            for r, i in enumerate(s['order'], 1):
                i = int(i)
                w.writerow([r, i, float(weights[i]), float(weights[i] / s['total']),
                            float(s['cum'][r - 1] / s['total']), float(s['total'])])
        with open(out / ('ids_%s_80_90.txt' % name), 'w') as f:
            f.write('region_total %.12f\n' % s['total'])
            f.write('n80 %d\nn90 %d\n' % (s['n80'], s['n90']))
            f.write('ids80 ' + ','.join(map(str, s['ids80'])) + '\n')
            f.write('ids90 ' + ','.join(map(str, s['ids90'])) + '\n')

    # npz of maps
    np.savez_compressed(out / 'maps.npz', rgb_replay=rgb_replay.astype(np.float32),
                        alpha_replay=alpha_replay.astype(np.float32),
                        production_rgb=prod_rgb.astype(np.float32),
                        production_alpha=prod_alpha.astype(np.float32),
                        top1_id=top1_id_np, top1_w=top1_w_np.astype(np.float32),
                        top8_w=top8_w_np.astype(np.float32),
                        person=person, background=background)

    # ---------------------------------------------------------------- figures
    if not args.no_figures:
        make_figures(out, rgb, person, background, rect, prod_rgb, rgb_replay, alpha_replay,
                     prod_alpha, top1_id_np, top1_w_np, top8_w_np, main_rows, ps, bs,
                     person_w, bg_w, max_scale, confirmed_centers, w2c, K,
                     prod_radii, xyz, mask, meta, roi, stats)

    # commands / build record
    (out / 'commands.txt').write_text(
        'SVC-D8 actual commands\n'
        '======================\n'
        'build:\n'
        '  cd %s/scripts/d8_attribution_ext\n'
        '  /home/zcyf/anaconda3/envs/gs_env/bin/python setup.py build_ext --inplace\n\n'
        'run:\n'
        '  cd %s\n'
        '  %s\n\n'
        'notes:\n'
        '  - private extension source: scripts/d8_attribution_ext/\n'
        '  - no ROS, no bag replay, no training, no cleanup rule change\n'
        '  - D7 snapshot read-only; output dir is new\n'
        % (ROOT, ROOT, ' '.join([sys.executable] + sys.argv)))
    print(json.dumps(dict(
        out=str(out),
        person=dict(total=ps['total'], n80=ps['n80'], n90=ps['n90'], top8_share=ps['top8_share']),
        background=dict(total=bs['total'], n80=bs['n80'], n90=bs['n90'], top8_share=bs['top8_share']),
        validation=validation,
        elapsed_sec=stats['elapsed_sec'],
    ), indent=2))


def make_figures(out, rgb, person, background, rect, prod_rgb, rgb_replay, alpha_replay,
                 prod_alpha, top1_id, top1_w, top8_w, main_rows, ps, bs, person_w, bg_w,
                 max_scale, confirmed_centers, w2c, K, prod_radii, xyz, mask, meta, roi, stats):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from PIL import Image, ImageDraw, ImageFont

    font_path = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'

    def pil_font(sz):
        try:
            return ImageFont.truetype(font_path, sz)
        except OSError:
            return ImageFont.load_default()

    # reference / regions
    confirmed_uv = []
    for c in confirmed_centers:
        uv, z, ok = project(c[None, :], w2c, K)
        if ok[0] and 0 <= uv[0, 0] < K['width'] and 0 <= uv[0, 1] < K['height']:
            confirmed_uv.append(tuple(uv[0]))
    del_uv, _, del_ok = project(xyz[mask], w2c, K)
    del_uv = [tuple(p) for p, ok in zip(del_uv, del_ok) if ok and 0 <= p[0] < K['width'] and 0 <= p[1] < K['height']]
    draw_regions(rgb, person, background, dict(rect=rect), np.asarray(confirmed_uv),
                 np.asarray(del_uv), out / 'regions_uid31.png',
                 'uid31 label rectangle (green), adjacent background (blue), confirmed (cyan), deleted (red)')

    save_rgb(prod_rgb.transpose(1, 2, 0), out / 'render_production.png')
    save_rgb(rgb_replay.transpose(1, 2, 0), out / 'render_replay.png')
    diff = np.abs(rgb_replay - prod_rgb)
    dmax = float(diff.max())
    plt.figure(figsize=(5.4, 4.2))
    plt.imshow(diff.max(axis=0), cmap='inferno', vmin=0, vmax=max(dmax, 1e-6))
    plt.colorbar(label='max |RGB|')
    plt.title('replay vs production: max %.2e' % dmax)
    plt.axis('off')
    plt.tight_layout()
    plt.savefig(out / 'replay_diff.png', dpi=160)
    plt.close()

    plt.figure(figsize=(5.4, 4.2))
    plt.imshow(alpha_replay, cmap='gray', vmin=0, vmax=1)
    plt.colorbar(label='alpha')
    plt.title('replayed alpha (mean %.4f)' % float(alpha_replay.mean()))
    plt.axis('off')
    plt.tight_layout()
    plt.savefig(out / 'alpha_replay.png', dpi=160)
    plt.close()

    # top1 ID map (vectorised LUT; per-ID Python masks would be too slow)
    max_id = int(top1_id.max()) if top1_id.size else -1
    lut = np.zeros((max(1, max_id + 1), 3), dtype=np.uint8)
    for i in range(len(lut)):
        lut[i] = color_for_id(i)
    id_rgb = lut[np.clip(top1_id, 0, len(lut) - 1)]
    id_rgb[top1_id < 0] = 0
    im = Image.fromarray(id_rgb)
    d = ImageDraw.Draw(im)
    x0, y0 = rect[0]
    x1, y1 = rect[1]
    d.rectangle((x0, y0, x1, y1), outline=(0, 255, 80), width=1)
    im.save(out / 'top1_id_map.png')
    # boundary overlay
    im2 = Image.fromarray(id_rgb).convert('RGBA')
    ov = Image.new('RGBA', im2.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.rectangle((x0, y0, x1, y1), outline=(0, 255, 80, 255), width=2)
    ys, xs = np.where(background)
    ov.putdata([(40, 110, 255, 70) if background[y, x] else (0, 0, 0, 0)
                for y in range(im2.height) for x in range(im2.width)])
    im2 = Image.alpha_composite(im2, ov)
    im2.convert('RGB').save(out / 'top1_id_map_overlay.png')

    plt.figure(figsize=(5.4, 4.2))
    plt.imshow(top1_w, cmap='viridis', vmin=0, vmax=max(float(top1_w.max()), 1e-6))
    plt.colorbar(label='top1 alpha*T')
    plt.title('top1 forward weight')
    plt.axis('off')
    plt.tight_layout()
    plt.savefig(out / 'top1_weight_map.png', dpi=160)
    plt.close()

    plt.figure(figsize=(5.4, 4.2))
    plt.imshow(top8_w, cmap='viridis', vmin=0, vmax=max(float(top8_w.max()), 1e-6))
    plt.colorbar(label='sum top8 alpha*T')
    plt.title('top8 forward weight')
    plt.axis('off')
    plt.tight_layout()
    plt.savefig(out / 'top8_weight_map.png', dpi=160)
    plt.close()

    # region bars
    def bar_region(name, s, weights, path):
        ids = s['order'][:20]
        vals = [weights[i] / s['total'] * 100 for i in ids]
        labels = ['%d' % i for i in ids]
        colors = []
        for i in ids:
            mx = max_scale[i]
            colors.append('#d62728' if mx > 3 else ('#ff7f0e' if mx > 1 else '#7f7f7f'))
        fig, ax = plt.subplots(figsize=(7.2, 5.2))
        y = np.arange(len(ids))[::-1]
        ax.barh(y, vals, color=colors)
        ax.set_yticks(y)
        ax.set_yticklabels(labels, fontsize=7)
        ax.set_xlabel('share of full region alpha*T (%)')
        ax.set_title('%s: top20 forward contributors (all weights)\n'
                     'red >3 m, orange 1-3 m, grey <1 m; n80=%d, n90=%d'
                     % (name, s['n80'], s['n90']))
        for yy, v, i in zip(y, vals, ids):
            ax.text(v, yy, ' %.1f%%' % v, va='center', fontsize=7)
        ax.grid(axis='x', alpha=0.25)
        plt.tight_layout()
        plt.savefig(path, dpi=160)
        plt.close()

    bar_region('person rectangle', ps, person_w, out / 'person_top20.png')
    bar_region('adjacent background', bs, bg_w, out / 'background_top20.png')

    def cumulative(name, s, path, color):
        cum = s['cum'] / s['total'] * 100
        fig, ax = plt.subplots(figsize=(7.2, 4.4))
        x = np.arange(1, len(cum) + 1)
        ax.plot(x, cum, color=color, lw=1.8)
        ax.axhline(80, color='0.4', ls='--', lw=0.8)
        ax.axhline(90, color='0.4', ls=':', lw=0.8)
        ax.axvline(8, color='#1f77b4', ls='--', lw=0.8, label='top8')
        ax.axvline(32, color='#2ca02c', ls='--', lw=0.8, label='top32')
        ax.axvline(s['n80'], color='#d62728', ls='-', lw=0.9, label='n80=%d' % s['n80'])
        ax.axvline(s['n90'], color='#9467bd', ls='-', lw=0.9, label='n90=%d' % s['n90'])
        ax.set_xlim(1, max(40, s['n90'] * 1.15))
        ax.set_xlabel('rank by full alpha*T weight')
        ax.set_ylabel('cumulative share (%)')
        ax.set_title('%s cumulative weight (total %.1f)' % (name, s['total']))
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8)
        plt.tight_layout()
        plt.savefig(path, dpi=160)
        plt.close()

    cumulative('person rectangle', ps, out / 'cumulative_person.png', '#d62728')
    cumulative('adjacent background', bs, out / 'cumulative_background.png', '#1f77b4')

    # scale weight summary
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    labels = ['person >1m', 'person >3m', 'background >1m', 'background >3m']
    vals = [stats['attribution']['scale_person']['frac_gt1'] * 100,
            stats['attribution']['scale_person']['frac_gt3'] * 100,
            stats['attribution']['scale_background']['frac_gt1'] * 100,
            stats['attribution']['scale_background']['frac_gt3'] * 100]
    ax.bar(labels, vals, color=['#ff7f0e', '#d62728', '#1f77b4', '#6a3d9a'])
    ax.set_ylabel('% of region alpha*T from surfels with max scale above threshold')
    ax.set_title('large-surfel share of forward weight')
    ax.grid(axis='y', alpha=0.25)
    plt.xticks(rotation=15, fontsize=8)
    plt.tight_layout()
    plt.savefig(out / 'scale_weight_summary.png', dpi=160)
    plt.close()

    # main contributor overlay
    main = main_rows[:40]
    uv, z, ok = project(xyz[[r['id'] for r in main]], w2c, K) if main else (np.zeros((0, 2)), None, np.zeros(0, bool))
    base = np.clip(rgb, 0, 255).astype(np.uint8)
    im = Image.fromarray(base).convert('RGBA')
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rectangle((rect[0][0], rect[0][1], rect[1][0], rect[1][1]), outline=(0, 255, 80, 255), width=2)
    for (x, y), o, r in zip(uv, ok, main):
        if not o or not (0 <= x < im.width and 0 <= y < im.height):
            continue
        share = max(r['person_share'] or 0, r['background_share'] or 0)
        rad = max(3.0, min(30.0, 300.0 * math.sqrt(max(share, 1e-6))))
        col = (255, 60, 60, 255) if r['dominant'] == 'person' else (60, 120, 255, 255)
        if r['cross_region_ratio'] > 0.1:
            col = (200, 60, 255, 255)
        d.ellipse((x - rad, y - rad, x + rad, y + rad), outline=col, width=2)
        if r['confirmed_hit']:
            d.line((x - 5, y, x + 5, y), fill=(0, 255, 255, 255), width=2)
            d.line((x, y - 5, x, y + 5), fill=(0, 255, 255, 255), width=2)
        d.text((x + 4, y - 10), str(r['id']), fill=(255, 255, 255, 255), font=pil_font(10))
    im = Image.alpha_composite(im, ov).convert('RGB')
    im.save(out / 'main_contributors_overlay.png')

    # panel
    imgs = [
        Image.open(out / 'regions_uid31.png').convert('RGB'),
        Image.fromarray((np.clip(prod_rgb.transpose(1, 2, 0), 0, 1) * 255).astype(np.uint8)),
        Image.fromarray((np.clip(rgb_replay.transpose(1, 2, 0), 0, 1) * 255).astype(np.uint8)),
        Image.open(out / 'top1_id_map_overlay.png').convert('RGB'),
        Image.open(out / 'top1_weight_map.png').convert('RGB').resize((320, 240)),
        Image.open(out / 'cumulative_person.png').convert('RGB').resize((320, 240)),
    ]
    labels = ['reference + regions', 'production render', 'replay RGB',
              'top1 Gaussian ID', 'top1 alpha*T', 'person cumulative']
    panel = Image.new('RGB', (320 * 3, 240 * 2 + 28), (15, 15, 15))
    dd = ImageDraw.Draw(panel)
    f = pil_font(12)
    dd.text((4, 4), 'SVC-D8 uid31 roi_out_max forward attribution', font=f, fill=(255, 255, 255))
    for i, (im, lab) in enumerate(zip(imgs, labels)):
        x = (i % 3) * 320
        y = 28 + (i // 3) * 240
        panel.paste(im, (x, y))
        dd.rectangle((x, y, x + 319, y + 240), outline=(70, 70, 70), width=1)
        dd.text((x + 4, y + 4), lab, font=f, fill=(255, 255, 0))
    panel.save(out / 'panel.png')

    # report figure index
    (out / 'figures.txt').write_text('\n'.join(sorted(p.name for p in out.glob('*.png'))) + '\n')


if __name__ == '__main__':
    main()
