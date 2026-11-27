#!/usr/bin/env python3
"""Oxford O-2 independent CUDA evaluation (one process, <=180 s).

Run only AFTER the unique training and AFTER the CPU `fit` stage froze the
train-only COLMAP-gauge -> online transform and the shared TLS ROI.

This process:
  * renders official cam0 in23/out105 (128 images) on the training virtual320
    render grid (320x240, fx=fy=160, cx/cy=159.5/119.5 integer pixel centres);
  * resamples each official processed 1000x534 PINHOLE image through its own
    per-frame K onto the same virtual rays and valid domain (no colour fitting,
    no sensor/+0.5 map, no reused per-frame processed K for rendering);
  * writes per-image PSNR, strict whole-window SSIM and LPIPS on the virtual320
    domain with the exact full CHW renderer output;
  * measures render-only FPS with CUDA events after 5 excluded warmups
    (D2H/metric/write/export are reported separately, not hidden in the FPS);
  * exports expected depth / alpha / full K / T_cw for the actually admitted
    training cameras (<=128) for the later CPU surface/TLS stage.

No test RGB/depth/K is fed back to training.  The official processed
photometric chain is unknown, so PSNR/SSIM/LPIPS comparability is limited to
that processed domain; it does not block the independent TLS branch.
"""
import argparse
import csv
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

# Training virtual320 render domain.  Integer OpenCV destination pixel indices
# with the principal point at (159.5, 119.5); this is the K the actual bridge
# used and the K the renderer receives.  It is NOT the official processed K.
VIRTUAL_WIDTH = 320
VIRTUAL_HEIGHT = 240
VIRTUAL_FX = 160.0
VIRTUAL_FY = 160.0
VIRTUAL_CX = 159.5
VIRTUAL_CY = 119.5


def _json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with open(tmp, 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def _strict_ssim(img1, img2, window_size=11, sigma=1.5):
    import torch
    import torch.nn.functional as F
    coords = torch.arange(window_size, dtype=torch.float32, device=img1.device) \
        - window_size // 2
    g = torch.exp(-(coords ** 2) / (2 * sigma ** 2))
    g = g / g.sum()
    window = (g[:, None] * g[None, :])[None, None]
    window = window.expand(img1.shape[0], 1, window_size, window_size)
    a = img1.unsqueeze(0)
    b = img2.unsqueeze(0)
    mu1 = F.conv2d(a, window, groups=img1.shape[0])
    mu2 = F.conv2d(b, window, groups=img1.shape[0])
    s1 = F.conv2d(a * a, window, groups=img1.shape[0]) - mu1 ** 2
    s2 = F.conv2d(b * b, window, groups=img1.shape[0]) - mu2 ** 2
    s12 = F.conv2d(a * b, window, groups=img1.shape[0]) - mu1 * mu2
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    smap = ((2 * mu1 * mu2 + c1) * (2 * s12 + c2)) / \
        ((mu1 ** 2 + mu2 ** 2 + c1) * (s1 + s2 + c2))
    # No padding: every retained window lies fully inside the image.
    return float(smap.mean())


def _camera_from_online(entry, w2c_online, image_tensor, device):
    import torch
    from scene.cameras import Camera
    width, height = int(entry['width']), int(entry['height'])
    fx, fy = float(entry['fx']), float(entry['fy'])
    cx, cy = float(entry['cx']), float(entry['cy'])
    w2c = np.asarray(w2c_online, dtype=np.float32)
    cam = Camera(
        colmap_id=0, R=w2c[:3, :3].T, T=w2c[:3, 3],
        FoVx=2.0 * math.atan(width / (2.0 * fx)),
        FoVy=2.0 * math.atan(height / (2.0 * fy)),
        image=image_tensor, gt_alpha_mask=None,
        image_name=entry['uid'], uid=0, data_device=device,
        intrinsics={'fx': fx, 'fy': fy, 'cx': cx, 'cy': cy,
                    'width': width, 'height': height})
    cam.ts = float(entry.get('source_time', 0.0))
    cam.header_ts = float(entry.get('source_time', 0.0))
    return cam


def _pose_w2c(c2w_official, references):
    """Place an official-NVS camera in the online world and return rigid w2c.

    The fitted transform is a similarity on *world points*::

        p_online = s * R_gauge @ p_official + t_gauge

    A camera pose is not a point: the rotation must stay orthonormal.  Hence::

        R_online = R_gauge @ R_camera
        t_online = s * R_gauge @ t_camera + t_gauge
        w2c      = inverse([R_online | t_online])

    The COLMAP gauge fit is an independent cross-check and is never applied to
    the official NVS cameras.
    """
    sim = references['official_to_online']
    scale = float(sim['scale'])
    R_gauge = np.asarray(sim['R'], dtype=np.float64)
    t_gauge = np.asarray(sim['t'], dtype=np.float64)
    c2w = np.asarray(c2w_official, dtype=np.float64)
    R_cam = c2w[:3, :3]
    t_cam = c2w[:3, 3]
    R_online = R_gauge @ R_cam
    t_online = scale * (R_gauge @ t_cam) + t_gauge
    ortho_err = float(np.max(np.abs(R_online @ R_online.T - np.eye(3))))
    det = float(np.linalg.det(R_online))
    if ortho_err > 1e-5 or abs(det - 1.0) > 1e-5:
        raise SystemExit('official->online rotation is not rigid: '
                         'ortho_err=%.3e det=%.9f' % (ortho_err, det))
    online = np.eye(4, dtype=np.float64)
    online[:3, :3] = R_online
    online[:3, 3] = t_online
    return np.linalg.inv(online)


def _virtual_entry(entry):
    """Same frame identity, but the training virtual320 render domain."""
    view = dict(entry)
    view.update(width=VIRTUAL_WIDTH, height=VIRTUAL_HEIGHT,
                fx=VIRTUAL_FX, fy=VIRTUAL_FY, cx=VIRTUAL_CX, cy=VIRTUAL_CY,
                official_width=int(entry['width']),
                official_height=int(entry['height']),
                K_semantics='training virtual320 pinhole used by the renderer')
    return view


def _virtual_to_official_pixels(entry, width=VIRTUAL_WIDTH,
                                height=VIRTUAL_HEIGHT):
    """Integer virtual pixel centres -> official processed pixel coordinates.

    Both cameras share the same optical axis: the virtual ray of integer pixel
    ``(u, v)`` is ``((u-cx_v)/fx_v, (v-cy_v)/fy_v, 1)`` and lands at
    ``(fx_o*x+cx_o, fy_o*y+cy_o)`` in the official processed image.
    """
    us = np.arange(int(width), dtype=np.float64)
    vs = np.arange(int(height), dtype=np.float64)
    uu, vv = np.meshgrid(us, vs)
    x = (uu - VIRTUAL_CX) / VIRTUAL_FX
    y = (vv - VIRTUAL_CY) / VIRTUAL_FY
    uo = float(entry['fx']) * x + float(entry['cx'])
    vo = float(entry['fy']) * y + float(entry['cy'])
    valid = ((uo >= 0.0) & (uo <= float(entry['width']) - 1.0)
             & (vo >= 0.0) & (vo <= float(entry['height']) - 1.0))
    return uo, vo, valid


def _resample_official_to_virtual(entry):
    """Bilinear resample the official processed RGB onto the virtual rays.

    Returns ``(gt_chw, valid)``.  The actual manifest valid domain is 1.0; an
    out-of-domain pixel is not silently filled, it raises instead.
    """
    rgb = _load_rgb(entry['image_path']).astype(np.float64)
    if rgb.shape[:2] != (int(entry['height']), int(entry['width'])):
        raise SystemExit('official image size %s != manifest %dx%d'
                         % (rgb.shape[:2], int(entry['width']),
                            int(entry['height'])))
    uo, vo, valid = _virtual_to_official_pixels(entry)
    if not bool(valid.all()):
        raise SystemExit('virtual domain leaves the official image for %s'
                         % entry['uid'])
    u0 = np.floor(uo).astype(np.int64)
    v0 = np.floor(vo).astype(np.int64)
    u1 = np.minimum(u0 + 1, rgb.shape[1] - 1)
    v1 = np.minimum(v0 + 1, rgb.shape[0] - 1)
    du = (uo - u0)[..., None]
    dv = (vo - v0)[..., None]
    out = ((1.0 - du) * (1.0 - dv) * rgb[v0, u0]
           + du * (1.0 - dv) * rgb[v0, u1]
           + (1.0 - du) * dv * rgb[v1, u0]
           + du * dv * rgb[v1, u1])
    import torch
    gt = torch.from_numpy((out / 255.0).astype(np.float32)).permute(2, 0, 1)
    return gt.contiguous(), valid


def _render_rgb(rets):
    """Full CHW RGB from the real renderer return contract.

    ``diff_surfel_rasterization`` returns ``out_color`` shaped ``(3, H, W)``;
    indexing ``[0]`` would silently drop two colour channels.
    """
    image = rets['render']
    if image.ndim != 3 or image.shape[0] != 3:
        raise RuntimeError('renderer RGB must be CHW (3,H,W), got %s'
                           % (tuple(image.shape),))
    return image.clamp(0.0, 1.0).float()


def _args_defaults():
    class A:
        pass
    a = A()
    a.iterations = 30000
    a.position_lr_init = 1.6e-4
    a.position_lr_final = 1.6e-6
    a.position_lr_delay_mult = 0.01
    a.position_lr_max_steps = 30000
    a.feature_lr = 2.5e-3
    a.opacity_lr = 0.05
    a.scaling_lr = 5e-3
    a.rotation_lr = 1e-3
    a.percent_dense = 0.01
    a.lambda_dssim = 0.2
    a.lambda_dist = 0.0
    a.lambda_normal = 0.05
    a.opacity_cull = 0.05
    a.densification_interval = 100
    a.opacity_reset_interval = 3000
    a.densify_from_iter = 500
    a.densify_until_iter = 15000
    a.densify_grad_threshold = 2e-4
    a.merge_pre_densify_stats = False
    a.screen_prune_pre_densify_radii = False
    return a


def _pipe():
    class A:
        pass
    a = A()
    a.convert_SHs_python = False
    a.compute_cov3D_python = False
    a.debug = False
    a.depth_ratio = 0.0
    return a


def _load_rgb(path):
    from PIL import Image
    with Image.open(path) as image:
        return np.asarray(image.convert('RGB'), dtype=np.uint8)


def _checkpoint(path):
    path = Path(path)
    if path.is_dir():
        files = sorted(path.glob('*.pth'))
        if len(files) != 1:
            raise SystemExit('expected exactly one terminal checkpoint in %s, got %d'
                             % (path, len(files)))
        return files[0]
    if not path.is_file():
        raise SystemExit('checkpoint missing: %s' % path)
    return path


def _aggregate(rows, key):
    vals = [r[key] for r in rows if r.get(key) is not None and math.isfinite(r[key])]
    if not vals:
        return {'n': 0, 'mean': None, 'median': None}
    return {'n': len(vals),
            'mean': float(np.mean(vals)),
            'median': float(np.median(vals))}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', default='/home/zcyf/Project/2d-gaussian-splatting/'
                        'output/cross_dataset/oxford_spires/integration/source/repo')
    parser.add_argument('--checkpoint', required=True)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--references', required=True)
    parser.add_argument('--admitted-manifest', default='')
    parser.add_argument('--out', required=True)
    parser.add_argument('--warmup', type=int, default=5)
    parser.add_argument('--max-frames', type=int, default=0)
    parser.add_argument('--skip-lpips', action='store_true')
    parser.add_argument('--white-background', action='store_true')
    parser.add_argument('--budget-sec', type=float, default=180.0)
    parser.add_argument('--allow-over-128', action='store_true',
                        help='[OXF-FULL-B1-R1, opt-in] Allow exporting >128 actual '
                             'gradient-completed cameras without truncation.')
    parser.add_argument('--expected-admitted-schema', default='',
                        help='[OXF-FULL-B1-R1, opt-in] Require admitted manifest schema.')
    parser.add_argument('--expected-roi-kind', default='',
                        help='[OXF-FULL-B1-R1, opt-in] Require matching references roi_kind.')
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()
    if not (repo / 'train_slam.py').is_file():
        raise SystemExit('experiment repo missing: %s' % repo)
    sys.path.insert(0, str(repo))
    os.chdir(repo)

    import torch
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils.rgb_metrics import metric_record, aggregate_records
    from lpipsPyTorch.modules.lpips import LPIPS

    started = time.time()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    renders_dir = out / 'renders'
    renders_dir.mkdir(exist_ok=True)
    depth_dir = out / ('admitted_depth')
    depth_dir.mkdir(exist_ok=True)

    manifest = json.loads(Path(args.manifest).read_text())
    references = json.loads(Path(args.references).read_text())
    if references.get('dry_run_not_actual_admitted'):
        raise SystemExit('refusing to evaluate with a CPU dry-run reference fit')
    if references.get('gates', {}).get('status') != 'ready':
        raise SystemExit('reference gates are not ready')
    if references.get('gates', {}).get('official_to_online_ready') is not True:
        raise SystemExit('official-NVS->online coordinate chain is blocked')
    if references.get('official_to_online') is None:
        raise SystemExit('official-NVS->online transform missing')
    if references.get('gates', {}).get('official_test_used_for_fit'):
        raise SystemExit('references used official test identities for fitting')
    ref_roi_kind = (references.get('roi') or {}).get('roi_kind') or references.get('gates', {}).get('roi_kind')
    if args.expected_roi_kind:
        if ref_roi_kind != args.expected_roi_kind:
            raise SystemExit('references roi_kind %r != expected %r'
                             % (ref_roi_kind, args.expected_roi_kind))
        if references.get('gates', {}).get('roi_ready') is not True:
            raise SystemExit('references ROI gate is not ready for %r' % args.expected_roi_kind)
    entries = manifest['entries']
    if args.max_frames and args.max_frames < len(entries):
        entries = entries[:args.max_frames]

    ckpt = _checkpoint(args.checkpoint)
    model_args, iteration = torch.load(str(ckpt), map_location='cuda',
                                       weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    background = torch.tensor([1., 1., 1.] if args.white_background
                              else [0., 0., 0.], device='cuda')
    lpips_net = None if args.skip_lpips else LPIPS('vgg').to('cuda').eval()

    warmup_sec = 0.0
    load_sec = 0.0
    render_host_sec = 0.0
    d2h_sec = 0.0
    metric_sec = 0.0
    write_sec = 0.0
    export_sec = 0.0
    render_event_sec = 0.0
    rows = []
    record_list = []
    jsonl = open(out / 'per_image.jsonl', 'w', buffering=1)

    def do_render(entry):
        c2w_official = np.asarray(entry['c2w_official_cv'], dtype=np.float64)
        w2c_online = _pose_w2c(c2w_official, references)
        gt, _valid = _resample_official_to_virtual(entry)
        view_entry = _virtual_entry(entry)
        gt = gt.cuda()
        cam = _camera_from_online(view_entry, w2c_online, gt, 'cuda')
        return cam, gt, view_entry

    scored = entries
    warm_cams = scored[:max(0, args.warmup)]
    for entry in warm_cams:
        cam, _, _ = do_render(entry)
        with torch.no_grad():
            render(cam, gaussians, pipe, background)
        torch.cuda.synchronize()
    warmup_sec = time.time() - started

    for ordinal, entry in enumerate(scored):
        t0 = time.perf_counter()
        cam, gt, view_entry = do_render(entry)
        load_sec += time.perf_counter() - t0
        start = torch.cuda.Event(enable_timing=True)
        end = torch.cuda.Event(enable_timing=True)
        t_render = time.perf_counter()
        with torch.no_grad():
            start.record()
            rets = render(cam, gaussians, pipe, background)
            end.record()
        end.synchronize()
        render_host_sec += time.perf_counter() - t_render
        event_sec = start.elapsed_time(end) / 1000.0
        render_event_sec += event_sec

        image = _render_rgb(rets)
        gt01 = gt.clamp(0.0, 1.0)
        t2 = time.perf_counter()
        record = metric_record(image, gt01, mask_id='full',
                               image_md5=entry['uid'])
        strict = _strict_ssim(image, gt01)
        lp = (float(lpips_net(image.unsqueeze(0), gt01.unsqueeze(0)).mean().item())
              if lpips_net is not None else None)
        if torch.cuda.is_available():
            torch.cuda.synchronize()
        t3 = time.perf_counter()
        metric_sec += t3 - t2
        record_list.append(record)
        row = {
            'uid': entry['uid'], 'split': entry['split'],
            'source_time': entry['source_time'],
            'psnr_db': float(record['psnr']), 'sse_rgb': float(record['sse_rgb']),
            'n_elements': int(record['n_elements']),
            'strict_ssim_full_window': strict,
            'lpips_vgg': lp,
            'render_event_ms': event_sec * 1000.0,
            'width': int(view_entry['width']),
            'height': int(view_entry['height']),
            'official_width': int(entry['width']),
            'official_height': int(entry['height']),
            'official_fx': float(entry['fx']),
            'official_fy': float(entry['fy']),
            'official_cx': float(entry['cx']),
            'official_cy': float(entry['cy']),
        }
        rows.append(row)
        jsonl.write(json.dumps(row, sort_keys=True) + '\n')
        jsonl.flush()
        if ordinal % 16 == 0:
            print('[eval] %d/%d %s %s psnr=%.4f strict=%.6f lpips=%s'
                  % (ordinal + 1, len(scored), entry['split'], entry['uid'],
                     row['psnr_db'], strict,
                     'skip' if lp is None else '%.6f' % lp), flush=True)

        t4 = time.perf_counter()
        image_cpu = image.detach().cpu()
        d2h_sec += time.perf_counter() - t4
        t5 = time.perf_counter()
        from PIL import Image
        arr = (image_cpu.permute(1, 2, 0).numpy() * 255.0).round().astype(np.uint8)
        Image.fromarray(arr).save(renders_dir / ('%s_%s.png' % (entry['split'], entry['uid'])))
        write_sec += time.perf_counter() - t5
        del cam, gt, rets, image, gt01

    # Admitted training cameras: depth/alpha/full K/Twc, never test.
    admitted_exported = 0
    admitted_rows = []
    admitted_schema = None
    admitted_expected_count = 0
    admitted_path = args.admitted_manifest
    if admitted_path:
        admitted = json.loads(Path(admitted_path).read_text())
        admitted_schema = admitted.get('schema')
        if admitted.get('dry_run_not_actual_admitted'):
            raise SystemExit('refusing to export a dry-run admitted list')
        if args.expected_admitted_schema and admitted_schema != args.expected_admitted_schema:
            raise SystemExit('admitted manifest schema %r != expected %r'
                             % (admitted_schema, args.expected_admitted_schema))
        if args.allow_over_128 or admitted_schema == 'oxford-b1-gradient-roster-v1':
            if admitted_schema != 'oxford-b1-gradient-roster-v1':
                raise SystemExit('--allow-over-128 requires oxford-b1-gradient-roster-v1, got %r'
                                 % admitted_schema)
            if admitted.get('gradient_attribution_closed') is not True or admitted.get('status') != 'ready':
                raise SystemExit('refusing depth export on unclosed B1 gradient roster')
            if not references.get('b1_gradient_roster') or not references.get('gates', {}).get('b1_gradient_roster_verified'):
                raise SystemExit('B1 gradient roster export requires B1-verified references')
        test_uids = set()
        split_path = manifest.get('split_manifest')
        if split_path and Path(split_path).is_file():
            split_payload = json.loads(Path(split_path).read_text())
            test_uids = set(split_payload.get('in', [])) | set(split_payload.get('out', []))
        admitted_entries = admitted['entries']
        admitted_expected_count = len(admitted_entries)
        if not args.allow_over_128 and admitted_expected_count > 128:
            raise SystemExit('admitted list exceeds 128: %d' % admitted_expected_count)
        seen_admitted_uids = set()
        t5 = time.perf_counter()
        for entry in admitted_entries:
            uid_key = str(entry.get('source_uid') or entry.get('uid') or '')
            if not uid_key:
                raise SystemExit('admitted entry missing uid/source_uid: %s' % entry)
            if uid_key in seen_admitted_uids:
                raise SystemExit('duplicate uid in admitted list: %s' % uid_key)
            seen_admitted_uids.add(uid_key)
            if uid_key in test_uids or str(entry.get('uid')) in test_uids:
                raise SystemExit('official test identity in admitted list: %s' % uid_key)
            zero = torch.zeros(3, int(entry['height']), int(entry['width']),
                               device='cuda')
            w2c = np.asarray(entry['w2c'], dtype=np.float64)
            cam = _camera_from_online(entry, w2c, zero, 'cuda')
            with torch.no_grad():
                rets = render(cam, gaussians, pipe, background)
            torch.cuda.synchronize()
            depth = rets['surf_depth'][0].detach().float().cpu().numpy()
            alpha = rets['rend_alpha'][0].detach().float().cpu().numpy()
            K = np.array([[entry['fx'], 0.0, entry['cx']],
                          [0.0, entry['fy'], entry['cy']],
                          [0.0, 0.0, 1.0]], dtype=np.float64)
            Twc = np.linalg.inv(w2c)
            name = 'kf_%s.npz' % str(entry['uid']).replace(':', '_')
            np.savez(depth_dir / name, depth=depth.astype(np.float32),
                     alpha=alpha.astype(np.float32), K=K, Twc=Twc,
                     source_time=np.float64(entry['source_time']),
                     image_md5=np.array(entry.get('image_md5', '')),
                     uid=np.array(uid_key),
                     width=np.int32(entry['width']),
                     height=np.int32(entry['height']))
            admitted_rows.append({'uid': entry['uid'], 'source_time': entry['source_time'],
                                  'npz': str(depth_dir / name),
                                  'alpha_mean': float(alpha.mean()),
                                  'alpha_ge_0_5_frac': float((alpha >= 0.5).mean()),
                                  'depth_min': float(depth.min()),
                                  'depth_max': float(depth.max())})
            admitted_exported += 1
            del zero, cam, rets, depth, alpha
        if admitted_exported != admitted_expected_count:
            raise SystemExit('exported depth count %d != admitted count %d'
                             % (admitted_exported, admitted_expected_count))
        export_sec = time.perf_counter() - t5

    # Aggregates: per-split and all, per-image mean/median and pooled PSNR.
    def _summary(subset):
        recs = [r for r in record_list if r['image_md5'] in
                set(x['uid'] for x in subset)]
        return {
            'n': len(subset),
            'psnr_db_mean': float(np.mean([r['psnr_db'] for r in subset])) if subset else None,
            'psnr_db_median': float(np.median([r['psnr_db'] for r in subset])) if subset else None,
            'psnr_pooled_db': (aggregate_records(recs).get('psnr_pooled')
                               if recs else None),
            'strict_ssim_mean': float(np.mean([r['strict_ssim_full_window'] for r in subset])) if subset else None,
            'lpips_vgg_mean': (float(np.mean([r['lpips_vgg'] for r in subset
                                              if r['lpips_vgg'] is not None]))
                               if any(r['lpips_vgg'] is not None for r in subset) else None),
        }

    in_rows = [r for r in rows if r['split'] == 'in']
    out_rows = [r for r in rows if r['split'] == 'out']
    elapsed = time.time() - started
    payload = {
        'schema': 'oxford-o2-independent-eval-v1',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'checkpoint': str(ckpt),
        'checkpoint_iteration': int(iteration),
        'checkpoint_bytes': int(ckpt.stat().st_size),
        'manifest': str(args.manifest),
        'references': str(args.references),
        'n_gaussians': int(gaussians.get_xyz.shape[0]),
        'n_frames': len(rows),
        'warmup_excluded': len(warm_cams),
        'evaluation_domain': {
            'render_width': VIRTUAL_WIDTH, 'render_height': VIRTUAL_HEIGHT,
            'K': [[VIRTUAL_FX, 0.0, VIRTUAL_CX],
                  [0.0, VIRTUAL_FY, VIRTUAL_CY],
                  [0.0, 0.0, 1.0]],
            'pixel_convention': 'integer OpenCV pixel centres; principal point (159.5,119.5)',
            'official_processed_width': int(entries[0]['width']) if entries else None,
            'official_processed_height': int(entries[0]['height']) if entries else None,
            'gt_resampling': ('each official processed image resampled bilinearly '
                              'through its own per-frame PINHOLE K onto the same '
                              'virtual320 rays and valid domain'),
            'official_K_used_for_rendering': False,
            'valid_fraction': 1.0,
            'mixed_batch': False,
        },
        'in': _summary(in_rows), 'out': _summary(out_rows),
        'all': _summary(rows),
        'fps': {
            'definition': 'render-only CUDA events after excluding warmups; each frame synchronized',
            'render_event_sec_sum': float(render_event_sec),
            'render_fps_events': (len(rows) / render_event_sec
                                  if render_event_sec > 0 else None),
            'render_host_sec': float(render_host_sec),
            'render_fps_host': (len(rows) / render_host_sec
                                if render_host_sec > 0 else None),
            'warmup_sec': float(warmup_sec),
            'image_load_camera_sec': float(load_sec),
            'd2h_sec': float(d2h_sec),
            'metric_sec': float(metric_sec),
            'write_png_sec': float(write_sec),
            'admitted_export_sec': float(export_sec),
            'total_process_sec': float(elapsed),
            'note': 'D2H, metrics, PNG writes and admitted export are excluded from render FPS and reported separately',
        },
        'admitted_export': {'count': admitted_exported,
                            'expected_count': admitted_expected_count,
                            'budget_cap': None if args.allow_over_128 else 128,
                            'allow_over_128': bool(args.allow_over_128),
                            'admitted_schema': admitted_schema,
                            'entries': admitted_rows},
        'roi_kind': ref_roi_kind,
        'coordinate_chain': {
            'official_to_online_scale': float(references['official_to_online']['scale']),
            'official_gauge_is_eval_reference_only': True,
            'camera_pose_composition': ('R_online = R_gauge @ R_camera; '
                                        't_online = s * R_gauge @ t_camera + t_gauge; '
                                        'w2c = inverse(c2w), rotation remains SO(3)'),
            'colmap_to_online_scale_cross_check': (
                float(references['colmap_to_online']['scale'])
                if references.get('colmap_to_online') is not None else None),
            'colmap_gauge_not_applied_to_official_poses': True,
            'online_to_tls_scale_is_one': bool(
                references.get('online_to_tls') is not None
                and abs(float(references['online_to_tls']['scale']) - 1.0) < 1e-12),
        },
        'photometric_chain': {
            'status': 'unknown',
            'limitation': ('The official processed RGB production chain is not established; '
                           'PSNR/SSIM/LPIPS are comparable within this processed domain only. '
                           'This does not block the independent TLS surface branch.'),
            'strict_ssim': '11x11 Gaussian window, no padding; only fully-in-image windows',
        },
        'budget': {'limit_sec': float(args.budget_sec),
                   'elapsed_sec': float(elapsed),
                   'within_budget': bool(elapsed <= args.budget_sec)},
        'not_a_pass': True,
    }
    fields = ['uid', 'split', 'source_time', 'psnr_db', 'sse_rgb', 'n_elements',
              'strict_ssim_full_window', 'lpips_vgg', 'render_event_ms',
              'width', 'height', 'official_width', 'official_height',
              'official_fx', 'official_fy', 'official_cx', 'official_cy']
    with open(out / 'per_image.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    jsonl.close()
    _json(out / 'summary.json', payload)
    print('[eval] done n=%d elapsed=%.3fs fps=%s' %
          (len(rows), elapsed, payload['fps']['render_fps_events']), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
