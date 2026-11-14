#!/usr/bin/env python3
"""Oxford O-2 independent CUDA evaluation (one process, <=180 s).

Run only AFTER the unique training and AFTER the CPU `fit` stage froze the
train-only COLMAP-gauge -> online transform and the shared TLS ROI.

This process:
  * renders official cam0 in23/out105 (128 images) from the terminal map using
    each frame's own processed PINHOLE K and the frozen gauge transform;
  * writes per-image PSNR, strict whole-window SSIM and LPIPS;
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


def _sim3(references):
    s = float(references['official_to_online']['scale'])
    R = np.asarray(references['official_to_online']['R'], dtype=np.float64)
    t = np.asarray(references['official_to_online']['t'], dtype=np.float64)
    S = np.eye(4, dtype=np.float64)
    S[:3, :3] = s * R
    S[:3, 3] = t
    return S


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
    S = _sim3(references)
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
        c2w_online = S @ c2w_official
        w2c_online = np.linalg.inv(c2w_online)
        rgb = _load_rgb(entry['image_path'])
        gt = torch.from_numpy(rgb.astype(np.float32) / 255.0).permute(2, 0, 1).contiguous().cuda()
        cam = _camera_from_online(entry, w2c_online, gt, 'cuda')
        return cam, gt

    scored = entries
    warm_cams = scored[:max(0, args.warmup)]
    for entry in warm_cams:
        cam, _ = do_render(entry)
        with torch.no_grad():
            render(cam, gaussians, pipe, background)
        torch.cuda.synchronize()
    warmup_sec = time.time() - started

    for ordinal, entry in enumerate(scored):
        t0 = time.perf_counter()
        cam, gt = do_render(entry)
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

        image = rets['render'].clamp(0.0, 1.0)[0].float()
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
            'width': int(entry['width']), 'height': int(entry['height']),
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
    admitted_path = args.admitted_manifest
    if admitted_path:
        admitted = json.loads(Path(admitted_path).read_text())
        if admitted.get('dry_run_not_actual_admitted'):
            raise SystemExit('refusing to export a dry-run admitted list')
        test_uids = set()
        split_path = manifest.get('split_manifest')
        if split_path and Path(split_path).is_file():
            split_payload = json.loads(Path(split_path).read_text())
            test_uids = set(split_payload.get('in', [])) | set(split_payload.get('out', []))
        if len(admitted['entries']) > 128:
            raise SystemExit('admitted list exceeds 128: %d' % len(admitted['entries']))
        t5 = time.perf_counter()
        for entry in admitted['entries']:
            uid = entry.get('source_uid')
            if uid is not None and uid in test_uids:
                raise SystemExit('official test identity in admitted list: %s' % uid)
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
                     uid=np.array(str(uid or entry['uid'])),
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
                            'budget_cap': 128,
                            'entries': admitted_rows},
        'coordinate_chain': {
            'official_to_online_scale': float(references['official_to_online']['scale']),
            'official_gauge_is_eval_reference_only': True,
            'colmap_to_online_scale_cross_check': float(references['colmap_to_online']['scale']),
            'colmap_gauge_not_applied_to_official_poses': True,
            'online_to_tls_scale_is_one': bool(references['online_to_tls']['scale'] == 1.0),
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
              'width', 'height']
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
