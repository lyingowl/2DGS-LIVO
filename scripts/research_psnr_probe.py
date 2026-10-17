#!/usr/bin/env python3
"""Offline research probes; production training files are left untouched.

train --projection recorded -- <ordinary train_slam.py arguments>
eval --jobs jobs.json --out output/research_psnr/eval
audit --replay ... --out output/research_psnr/data
"""
import argparse
import atexit
import csv
import hashlib
import json
import runpy
import sys
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='') as f:
        if rows:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def offline_imports():
    """Only this offline executable installs import placeholders, never ROS I/O."""
    def unavailable(*args, **kwargs):
        raise RuntimeError('ROS I/O is unavailable in the offline research probe')
    rospy = types.ModuleType('rospy')
    rospy.is_shutdown = lambda: False
    for name in ('Publisher', 'Subscriber', 'init_node'):
        setattr(rospy, name, unavailable)
    for level in ('info', 'warn', 'err', 'debug'):
        setattr(rospy, 'log' + level, lambda msg, *args, **kw: print(msg % args if args else msg))
        setattr(rospy, 'log' + level + '_throttle', lambda sec, msg, *args, **kw: None)
    sys.modules['rospy'] = rospy
    for package, classes in [('sensor_msgs', ('Image', 'PointCloud2', 'PointField')),
                             ('nav_msgs', ('Odometry',)), ('std_msgs', ('Header',))]:
        module = types.ModuleType(package)
        messages = types.ModuleType(package + '.msg')
        for name in classes:
            setattr(messages, name, type(name, (), {}))
        module.msg = messages
        sys.modules[package] = module
        sys.modules[package + '.msg'] = messages
    filters = types.ModuleType('message_filters')
    filters.Subscriber = unavailable
    filters.ApproximateTimeSynchronizer = unavailable
    sys.modules['message_filters'] = filters


def set_projection(cam, mode):
    if mode == 'recorded':
        # CUDA compute_transmat maps NDC to pixel centres (W-1)/2, (H-1)/2.
        cam.projection_matrix = cam.projection_matrix.clone()
        cam.projection_matrix[2, 0] = 2 * (cam.cx - (cam.image_width - 1) / 2) / cam.image_width
        cam.projection_matrix[2, 1] = 2 * (cam.cy - (cam.image_height - 1) / 2) / cam.image_height
        cam.full_proj_transform = cam.world_view_transform @ cam.projection_matrix
    return cam


def train(args):
    import torch
    offline_imports()
    import replay_bridge
    import gaussian_renderer
    from scene.gaussian_model import GaussianModel
    argv = args.train_args
    if argv and argv[0] == '--':
        argv = argv[1:]
    if '--offline_replay_dir' not in argv:
        raise SystemExit('This diagnostic launcher requires --offline_replay_dir')
    model_path = Path(argv[argv.index('-m') + 1])
    model_path.mkdir(parents=True, exist_ok=True)
    if (model_path / 'probe_manifest.json').exists():
        raise SystemExit(f'Refusing to overwrite an existing probe: {model_path}')
    original = replay_bridge._keyframe_to_camera
    pose_data = json.loads(Path(args.poses).read_text())['poses'] if args.poses else {}
    def camera(*a, **kw):
        uid = str(a[2] if len(a)>2 else a[1])
        if uid in pose_data:
            record = dict(a[0])
            record['pose'] = np.asarray(pose_data[uid], dtype=np.float32)
            a = (record,) + a[1:]
        return set_projection(original(*a, **kw), args.projection)
    replay_bridge._keyframe_to_camera = camera
    render_original = gaussian_renderer.render
    counts = {}
    def render(cam, *a, **kw):
        if torch.is_grad_enabled():
            uid = int(cam.frame_uid)
            counts[uid] = counts.get(uid, 0) + 1
        return render_original(cam, *a, **kw)
    gaussian_renderer.render = render
    merge_rows = []
    densify_original = GaussianModel.densify_and_prune
    merge_original = GaussianModel.merge_close_points
    last_densify = {}
    def densify(model, *a, **kw):
        grad = model.xyz_gradient_accum / model.denom.clamp_min(1)
        last_densify.update(n_before=len(grad), nonzero_before=int((grad>0).sum()),
                            above_merge_threshold_before=int((grad>1e-6).sum()))
        return densify_original(model, *a, **kw)
    def merge(model, *a, **kw):
        row = dict(event=len(merge_rows), **last_densify,
                   n_at_merge=len(model.get_xyz),
                   nonzero_at_merge=int((model.xyz_gradient_accum>0).sum()),
                   observed_at_merge=int((model.denom>0).sum()))
        result = merge_original(model, *a, **kw)
        row['n_after_merge'] = len(model.get_xyz)
        merge_rows.append(row)
        return result
    GaussianModel.densify_and_prune = densify
    GaussianModel.merge_close_points = merge
    atexit.register(lambda: write_csv(model_path / 'selection_counts.csv',
                                    [dict(uid=k, selections=v) for k, v in sorted(counts.items())]))
    atexit.register(lambda: write_csv(model_path / 'merge_events.csv', merge_rows))
    hashes = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in
              ['train_slam.py', 'replay_bridge.py', 'scene/cameras.py',
               'scene/gaussian_model.py', 'gaussian_renderer/__init__.py',
               'scripts/research_psnr_probe.py']}
    (model_path / 'probe_manifest.json').write_text(json.dumps(dict(
        projection=args.projection, poses=args.poses, argv=argv, source_sha256=hashes,
        torch=torch.__version__, cuda=torch.version.cuda), indent=2))
    sys.argv = ['train_slam.py'] + argv
    runpy.run_path(str(ROOT / 'train_slam.py'), run_name='__main__')


def load_records(replay, kind):
    manifest = {}
    for line in (Path(replay) / 'manifest.jsonl').read_text().splitlines():
        e = json.loads(line)
        if e['type'] == kind:
            manifest[int(e['idx'])] = e
    result = []
    for uid, entry in sorted(manifest.items()):
        with np.load(Path(replay) / entry['path'], allow_pickle=False) as d:
            result.append((uid, {k: d[k] for k in d.files}))
    return result


def evaluate(args):
    import torch
    from PIL import Image, ImageDraw
    offline_imports()
    from replay_bridge import _keyframe_to_camera
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils.loss_utils import ssim
    from types import SimpleNamespace
    jobs = json.loads(Path(args.jobs).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    all_rows, summary = [], []
    cache = {}
    with torch.no_grad():
        for job in jobs:
            replay = job['replay']
            if replay not in cache:
                cache[replay] = load_records(replay, 'keyframe')
            start, count = job.get('start', 0), job.get('count', 0)
            records = cache[replay][start:start + count if count else None]
            pose_data = json.loads(Path(job['poses']).read_text())['poses'] if job.get('poses') else {}
            cameras = []
            for i,(uid,d) in enumerate(records):
                if str(uid) in pose_data:
                    d = dict(d,pose=np.asarray(pose_data[str(uid)],dtype=np.float32))
                cameras.append(set_projection(_keyframe_to_camera(d,i,uid),job.get('projection','legacy')))
            model = GaussianModel(job.get('sh_degree', 3))
            model.load_ply(job['ply'])
            pipe = SimpleNamespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.)
            bg = torch.zeros(3, device='cuda')
            train_indices = [i for i in range(len(cameras)) if not (job.get('test_every', 8) > 0 and
                             (i + 1) % job.get('test_every', 8) == 0)]
            legacy_indices = {train_indices[i % len(train_indices)] for i in range(5, 30, 5)}
            rows, tiles = [], []
            viz_indices = set(train_indices[i] for i in [0, len(train_indices)//2, len(train_indices)-1])
            for i, cam in enumerate(cameras):
                pkg = render(cam, model, pipe, bg)
                image = pkg['render'].clamp(0, 1)
                gt = cam.original_image.cuda()
                sq = (image - gt).square().mean(0)
                alpha = pkg['rend_alpha'][0]
                low = alpha < .5
                row = dict(model=job['name'], uid=cam.frame_uid,
                           split='train' if i in train_indices else 'test',
                           legacy_sample=int(i in legacy_indices),
                           psnr=float(-10 * sq.mean().clamp_min(1e-12).log10()),
                           ssim=float(ssim(image[None], gt[None])),
                           l1=float((image-gt).abs().mean()), mse=float(sq.mean()),
                           low_alpha_fraction=float(low.float().mean()),
                           low_alpha_sse_fraction=float(sq[low].sum() / sq.sum().clamp_min(1e-12)),
                           visible_fraction=float(pkg['visibility_filter'].float().mean()),
                           n_gaussians=len(model.get_xyz))
                mask_path = Path(job.get('mask_dir', '__absent__')) / f'kf{cam.frame_uid:06d}.png'
                row.update(mask_pixels=0, static_fraction=float('nan'),
                           psnr_static=float('nan'), psnr_dynamic=float('nan'))
                if mask_path.exists():
                    labels = np.array(Image.open(mask_path))
                    if labels.shape != tuple(sq.shape) or not set(np.unique(labels)).issubset({0,1,2}):
                        raise ValueError(f'Invalid mask geometry or labels: {mask_path}')
                    row['mask_pixels'] = int(labels.size)
                    row['static_fraction'] = float((labels==0).mean())
                    for value, part in ((0,'static'),(1,'dynamic')):
                        keep = torch.as_tensor(labels==value,device='cuda')
                        if keep.any():
                            row['psnr_'+part] = float(-10*sq[keep].mean().clamp_min(1e-12).log10())
                rows.append(row)
                if i in viz_indices:
                    residual = ((image-gt).abs().mean(0) * 3).clamp(0, 1).repeat(3, 1, 1)
                    arr = torch.cat((gt, image, residual, alpha.repeat(3, 1, 1)), dim=2)
                    tile = Image.fromarray((arr.permute(1, 2, 0).cpu().numpy()*255).astype('uint8'))
                    canvas = Image.new('RGB', (tile.width, tile.height+22), 'white')
                    canvas.paste(tile, (0, 22))
                    ImageDraw.Draw(canvas).text((5, 4), f"{job['name']} uid={cam.frame_uid} PSNR={row['psnr']:.2f} | GT / render / error x3 / alpha", fill='black')
                    tiles.append(canvas)
            if tiles:
                canvas = Image.new('RGB', (tiles[0].width, sum(t.height for t in tiles)), 'white')
                y = 0
                for tile in tiles:
                    canvas.paste(tile, (0, y)); y += tile.height
                canvas.save(out / (job['name'] + '.png'))
            for split in ('train', 'test', 'legacy_train'):
                chosen = [r for r in rows if r['legacy_sample'] if r['split']=='train'] if split == 'legacy_train' else [r for r in rows if r['split'] == split]
                if not chosen:
                    continue
                psnrs = np.array([r['psnr'] for r in chosen])
                summary.append(dict(model=job['name'], split=split, n=len(chosen),
                                    psnr_mean=float(psnrs.mean()), psnr_median=float(np.median(psnrs)),
                                    psnr_p10=float(np.quantile(psnrs, .1)),
                                    pooled_psnr=float(-10*np.log10(np.mean([r['mse'] for r in chosen]))),
                                    ssim_mean=float(np.mean([r['ssim'] for r in chosen])),
                                    low_alpha_fraction=float(np.mean([r['low_alpha_fraction'] for r in chosen])),
                                    n_gaussians=len(model.get_xyz)))
            all_rows += rows
            print(job['name'], [s for s in summary if s['model']==job['name']], flush=True)
            del model, cameras, pkg, image, gt
            torch.cuda.empty_cache()
    write_csv(out / 'frames.csv', all_rows)
    write_csv(out / 'summary.csv', summary)
    (out / 'jobs.json').write_text(json.dumps(jobs, indent=2))


def audit(args):
    import cv2
    from scipy.spatial import cKDTree
    records = load_records(args.replay, 'keyframe')
    clouds = load_records(args.replay, 'pointcloud')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cloud_ts = np.array([float(d['ts']) for _, d in clouds])
    origin = float(records[0][1]['ts'])
    rows, pairs, regions = [], [], []
    for uid, d in records:
        im = d['image'].astype(np.float32)/255
        gray = im.mean(2)
        depth = d.get('lidar_depth', np.full(gray.shape, np.inf))
        valid = np.isfinite(depth) & (depth>0) & (depth<1e6)
        rows.append(dict(uid=uid, source_sec=float(d['ts'])-origin,
                         depth_fraction=float(valid.mean()), brightness=float(gray.mean()),
                         sharpness=float(np.abs(cv2.Laplacian(gray, cv2.CV_32F)).mean()),
                         nearest_cloud_dt=float(np.min(np.abs(cloud_ts-float(d['ts'])))),
                         projection_dx=float(d['cx'])-(im.shape[1]-1)/2,
                         projection_dy=float(d['cy'])-(im.shape[0]-1)/2))
    for start in (0, 160, 320):
        selected = records[start:start+25]
        ts0, ts1 = float(selected[0][1]['ts']), float(selected[-1][1]['ts'])
        local_clouds = [d for _, d in clouds if ts0-.2 <= float(d['ts']) <= ts1+.2]
        xyz = np.concatenate([d['xyz'] for d in local_clouds])
        vox = np.floor(xyz/.05).astype(np.int64)
        _, idx = np.unique(vox, axis=0, return_index=True)
        xyz = xyz[idx]
        # Deterministic 5cm voxel points, evaluated before random thinning.
        cover = []
        for uid, d in selected:
            h, w = d['image'].shape[:2]
            pc = xyz @ d['pose'][:3,:3].T + d['pose'][:3,3]
            ok = pc[:,2]>.2
            pc = pc[ok]
            uv = pc[:,:2]/pc[:,2:3]*[float(d['fx']),float(d['fy'])]+[float(d['cx']),float(d['cy'])]
            ok = (uv[:,0]>=0)&(uv[:,0]<w)&(uv[:,1]>=0)&(uv[:,1]<h)
            uv = uv[ok]
            yy, xx = np.mgrid[:h,:w]
            distances = cKDTree(uv).query(np.c_[xx.ravel(),yy.ravel()])[0] if len(uv) else np.full(h*w,np.inf)
            cover.append(dict(region=start, uid=uid, visible_voxel_points=len(uv),
                              coverage_2px=float((distances<=2).mean()),
                              coverage_5px=float((distances<=5).mean())))
        regions += cover
        # Source depth points -> neighbour; also report target-depth agreement
        # when a target LiDAR pixel exists. This sparse check cannot exclude
        # all occlusions. Keep counts and both variants explicitly.
        for gap in (1, 4, 12):
            for (uid, d), (vid, e) in zip(selected[:-gap], selected[gap:]):
                z = d['lidar_depth']; valid = np.isfinite(z)&(z>0)&(z<1e6)
                yy, xx = np.where(valid)
                if not len(xx):
                    continue
                pc = np.c_[(xx-float(d['cx']))/float(d['fx'])*z[valid],
                           (yy-float(d['cy']))/float(d['fy'])*z[valid], z[valid]]
                world = (pc-d['pose'][:3,3]) @ d['pose'][:3,:3]
                target = world @ e['pose'][:3,:3].T + e['pose'][:3,3]
                h,w=e['image'].shape[:2]
                uv = target[:,:2]/np.maximum(target[:,2:3],1e-8)*[float(e['fx']),float(e['fy'])]+[float(e['cx']),float(e['cy'])]
                ok=(target[:,2]>.2)&(uv[:,0]>=0)&(uv[:,0]<w-1)&(uv[:,1]>=0)&(uv[:,1]<h-1)
                if not ok.any():
                    continue
                ix=np.floor(uv[ok,0]).astype(int); iy=np.floor(uv[ok,1]).astype(int)
                u=uv[ok,0]-ix; v=uv[ok,1]-iy; im=e['image'].astype(float)/255
                sampled=(im[iy,ix]*(1-u[:,None])*(1-v[:,None])+im[iy,ix+1]*u[:,None]*(1-v[:,None])+
                         im[iy+1,ix]*(1-u[:,None])*v[:,None]+im[iy+1,ix+1]*u[:,None]*v[:,None])
                source=d['image'][yy[ok],xx[ok]].astype(float)/255
                residual=np.abs(sampled-source).mean(1)
                dz=e['lidar_depth'][iy,ix]
                depthok=np.isfinite(dz)&(dz>0)&(dz<1e6)&(np.abs(dz-target[ok,2])<.2)
                pairs.append(dict(region=start, uid=uid, target_uid=vid, gap=gap, n=len(residual),
                                  rgb_l1=float(residual.mean()), n_depth_checked=int(depthok.sum()),
                                  rgb_l1_depth_checked=float(residual[depthok].mean()) if depthok.any() else float('nan')))
    write_csv(out/'frames.csv', rows)
    write_csv(out/'geometry.csv', regions)
    write_csv(out/'reprojection.csv', pairs)
    (out/'timing.json').write_text(json.dumps(dict(keyframes=len(records), clouds=len(clouds),
        keyframe_duration=float(records[-1][1]['ts'])-origin,
        cloud_end_sec=float(cloud_ts.max())-origin,
        frames_after_cloud_end=int(sum(float(d['ts'])>cloud_ts.max() for _,d in records))), indent=2))
    print('Audit complete:', out)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='mode',required=True)
    p=sub.add_parser('train'); p.add_argument('--projection',choices=['legacy','recorded'],default='legacy')
    p.add_argument('--poses', default='', help='Optional train-only RGB-D PnP intervention JSON')
    p.add_argument('train_args',nargs=argparse.REMAINDER)
    p=sub.add_parser('eval'); p.add_argument('--jobs',required=True); p.add_argument('--out',required=True)
    p=sub.add_parser('audit'); p.add_argument('--replay',required=True); p.add_argument('--out',required=True)
    args=parser.parse_args()
    dict(train=train,eval=evaluate,audit=audit)[args.mode](args)


if __name__ == '__main__':
    main()
