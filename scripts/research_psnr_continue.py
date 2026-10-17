#!/usr/bin/env python3
"""Delay-only diagnostic: continue the final online map on its frozen window.

No ROS input or new point clouds. Restores parameters AND Adam state; isolated
provider override prevents replay bootstrap from replacing restored weights.
Run only AFTER online speed experiments, to avoid GPU co-tenant interference.
"""
import argparse
import csv
import hashlib
import json
import runpy
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',default='output/s6/psnr_live_depth_s1')
    p.add_argument('--out',default='output/research_psnr_online_20261016/continuation_depth_s1')
    p.add_argument('--steps',type=int,default=3000)
    args=p.parse_args();run=ROOT/args.run;out=ROOT/args.out
    if out.exists():raise SystemExit(f'Refusing to overwrite {out}')
    out.mkdir(parents=True)
    cfg=json.loads((run/'slam_cfg.json').read_text());state=json.loads((run/'live_state.json').read_text())
    frame_rows=list(csv.DictReader((run/'live_budgets.csv').open()))
    by_hash={r['image_md5']:r for r in frame_rows}
    window=set(state['window_uids'])
    selected_hashes={r['image_md5'] for r in frame_rows if int(r['uid']) in window}
    min_ts=min(float(r['header_ts']) for r in frame_rows if int(r['uid']) in window)
    protocol=json.loads(Path(json.loads((run/'live_probe_summary.json').read_text())['protocol_file']).read_text())
    references={r['image_md5']:r for r in protocol['reference'].values()}
    import replay_bridge
    import gaussian_renderer
    from PIL import Image
    from utils.loss_utils import ssim

    def digest(cam):
        image=(cam.original_image.detach().cpu().permute(1,2,0).numpy()*255).round().astype('uint8')
        return hashlib.md5(np.ascontiguousarray(image).tobytes()).hexdigest()
    original_init=replay_bridge.ReplayCameraProvider.__init__
    cameras={}
    def camera_init(provider,*a,**kw):
        original_init(provider,*a,**kw)
        for cam in provider._all_cameras:
            cam.live_hash=digest(cam)
        provider._train_cameras=[c for c in provider._all_cameras if c.live_hash in selected_hashes]
        provider._test_cameras=[c for c in provider._all_cameras if by_hash[c.live_hash]['split']=='test']
        provider.cameras_extent=state['cameras_extent']
        cameras['train']=provider._train_cameras;cameras['test']=provider._test_cameras
        assert len(cameras['train'])==len(window)
    replay_bridge.ReplayCameraProvider.__init__=camera_init
    def skip_clouds(provider,*a,**kw):provider._initialized=True
    replay_bridge.ReplayPointCloudProvider._load=skip_clouds
    original_render=gaussian_renderer.render
    fields=['extra_steps','elapsed_sec','n_gaussians','split','uid','header_ts','recent_test','psnr','ssim','l1','psnr_static','psnr_dynamic','static_pixels','dynamic_pixels']
    f=(out/'quality.csv').open('w',newline='',buffering=1);writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
    ctx=dict(steps=0,baseline=False,model=None,pipe=None,bg=None,started=None)
    def evaluate(extra):
        with torch.no_grad():
            for split,views in cameras.items():
                for cam in views:
                    pkg=original_render(cam,ctx['model'],ctx['pipe'],ctx['bg'])
                    im=pkg['render'].clamp(0,1);gt=cam.original_image.cuda();sq=(im-gt).square().mean(0)
                    row=dict(extra_steps=extra,elapsed_sec=time.monotonic()-ctx['started'],n_gaussians=len(ctx['model'].get_xyz),split=split,uid=int(by_hash[cam.live_hash]['uid']),header_ts=float(cam.header_ts),
                        recent_test=int(split=='test' and float(cam.header_ts)>=min_ts),
                        psnr=float(-10*sq.mean().clamp_min(1e-12).log10()),ssim=float(ssim(im[None],gt[None])),l1=float((im-gt).abs().mean()),
                        psnr_static=float('nan'),psnr_dynamic=float('nan'),static_pixels=0,dynamic_pixels=0)
                    ref=references.get(cam.live_hash)
                    if ref and ref.get('mask'):
                        labels=np.array(Image.open(ref['mask']))
                        assert labels.shape==tuple(sq.shape)
                        for value,part in ((0,'static'),(1,'dynamic')):
                            mask=torch.as_tensor(labels==value,device='cuda');row[part+'_pixels']=int(mask.sum())
                            if mask.any():row['psnr_'+part]=float(-10*sq[mask].mean().clamp_min(1e-12).log10())
                    writer.writerow(row)
        print('[CONTINUATION] extra_steps',extra,flush=True)
        if extra==args.steps:
            ctx['model'].save_ply(str(out/'continued_final.ply'))
            torch.save((ctx['model'].capture(),state['render_calls']+extra),out/'continued_final.pth')
    def render(cam,model,pipe,bg,*a,**kw):
        if torch.is_grad_enabled() and not ctx['baseline']:
            ctx.update(model=model,pipe=pipe,bg=bg,baseline=True,started=time.monotonic());evaluate(0)
        return original_render(cam,model,pipe,bg,*a,**kw)
    gaussian_renderer.render=render
    milestones={200,1000,args.steps}
    original_step=torch.optim.Adam.step
    def step(opt,*a,**kw):
        result=original_step(opt,*a,**kw);ctx['steps']+=1
        if ctx['steps'] in milestones:evaluate(ctx['steps'])
        return result
    torch.optim.Adam.step=step
    n=state['render_calls'];end=n+args.steps
    argv=['-s','dummy','-m',str(out),'--port','0','--offline_replay_dir',str(run/'replay'),
        '--calib_yaml','config/pinhole_m3dgr.yaml','--start_checkpoint',str(run/'live_final.pth'),
        '--window_size','0','--test_every','0','--iterations',str(end),
        '--test_iterations','999999999','--save_iterations','999999999','--loss_plot_interval','0',
        '--opacity_reset_value',str(cfg['opacity_reset_value']),'--seed',str(cfg['seed'])]
    for name in ('position_lr_init','position_lr_final','position_lr_delay_mult','position_lr_max_steps',
        'feature_lr','opacity_lr','scaling_lr','rotation_lr','percent_dense','lambda_dssim','lambda_dist',
        'lambda_normal','opacity_cull','densification_interval','opacity_reset_interval','densify_from_iter',
        'densify_until_iter','densify_grad_threshold','lambda_normal_from_iter','lambda_dist_from_iter',
        'merge_every','merge_voxel_size','merge_grad_threshold','merge_min_group_points','merge_radius_scale',
        'merge_max_spread_ratio','size_prune_from_iter','sample_recent_prob','recent_sampling_window'):
        argv+=['--'+name,str(cfg[name])]
    if not cfg['use_lidar_depth_loss']:argv.append('--disable_lidar_depth_loss')
    (out/'continuation_manifest.json').write_text(json.dumps(dict(source_run=args.run,extra_steps=args.steps,
        starting_iteration=n,frozen_window_uids=sorted(window),no_new_geometry=True,argv=argv),indent=2))
    sys.argv=['train_slam.py']+argv
    runpy.run_path(str(ROOT/'train_slam.py'),run_name='__main__')
    f.close()
    if ctx['steps'] != args.steps:
        raise RuntimeError(f"Expected {args.steps} extra Adam steps, got {ctx['steps']}")
    (out/'completed.json').write_text(json.dumps(dict(extra_updates=ctx['steps'],
        elapsed_sec=time.monotonic()-ctx['started']),indent=2))


if __name__=='__main__':main()
