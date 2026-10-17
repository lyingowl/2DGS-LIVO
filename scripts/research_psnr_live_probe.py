#!/usr/bin/env python3
"""Real ROS training entry with isolated, read-only online quality probes.

Uses train_slam's live bridge/providers, renderer, losses and optimizer. Fixed
source timestamp holdouts replace per-ingest-index test sampling for this
research protocol. No ROS stubs, offline replay, future geometry or PnP input.
"""
import argparse
import atexit
import csv
import hashlib
import json
import runpy
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def source_key(ts):
    return str(int(round(float(ts)*1e6)))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-protocol',required=True)
    opts,argv=parser.parse_known_args()
    if '--offline_replay_dir' in argv:
        raise SystemExit('This probe requires REAL ROS input')
    protocol=json.loads(Path(opts.live_protocol).read_text())
    reference=protocol['reference']
    by_hash={item['image_md5']:item for item in reference.values()}
    if len(by_hash)!=len(reference):raise ValueError('Ambiguous reference image identity')
    out=Path(argv[argv.index('-m')+1]);out.mkdir(parents=True,exist_ok=True)
    import scene
    import replay_bridge
    import gaussian_renderer
    from utils.loss_utils import ssim
    from PIL import Image

    ctx=dict(provider=None,point_provider=None,model=None,map_lock=None,pipe=None,bg=None,
             selections={},updates={},accepted={},pending=None,render_calls=0,
             evaluated_first=set(),started_mono=None,next_checkpoint=0,
             last_source_ts=float('nan'),finalized=False,quality_seconds=0.,
             window_ids=set(),exit_seen=set())
    ledger_lock=threading.RLock()
    frame_file=(out/'live_frames.csv').open('w',newline='',buffering=1)
    frame_fields=['uid','header_ts','source_sec','reference_uid','split','image_md5',
                  'reference_image_match','accepted_wall','static_interval']
    frame_writer=csv.DictWriter(frame_file,fieldnames=frame_fields);frame_writer.writeheader()
    metric_file=(out/'live_quality.csv').open('w',newline='',buffering=1)
    metric_fields=['phase','render_call','updates_total','uid','header_ts','source_sec',
        'reference_uid','split','snapshot_source_sec','age_source_sec','selections','updates',
        'psnr','ssim','l1','psnr_static','psnr_dynamic','static_pixels','dynamic_pixels',
        'static_interval','n_gaussians','elapsed_wall_sec','reference_image_match']
    metric_writer=csv.DictWriter(metric_file,fieldnames=metric_fields);metric_writer.writeheader()
    probes=[]

    def ref_for(cam):
        return by_hash.get(getattr(cam,'live_image_md5',''))

    def is_test(cam):
        ref=ref_for(cam)
        return bool(ref['holdout']) if ref else int(getattr(cam,'live_image_md5','0'),16)%8==0

    def static_interval(cam):
        digest=getattr(cam,'live_image_md5','')
        if digest in protocol.get('static_hashes',{}):
            return protocol['static_hashes'][digest]
        for entry in protocol.get('static_intervals',[]):
            if entry['start']<=float(cam.header_ts)<=entry['end']:
                return entry['name']
        return ''

    def identity(cam):
        if hasattr(cam,'live_image_md5'):
            digest=cam.live_image_md5
            return digest,digest in by_hash
        image=(cam.original_image.detach().cpu().permute(1,2,0).numpy()*255).round().astype('uint8')
        digest=hashlib.md5(np.ascontiguousarray(image).tobytes()).hexdigest()
        return digest,digest in by_hash

    def photograph(cam):
        # Keep RGB on CPU and tiny transforms on GPU; do not retain historical
        # LiDAR depth tensors, which would artificially grow GPU memory.
        fields=['uid','frame_uid','header_ts','ts','image_name','FoVx','FoVy','image_width','image_height',
                'znear','zfar','world_view_transform','projection_matrix','full_proj_transform',
                'camera_center','original_image','fx','fy','cx','cy']
        return SimpleNamespace(**{k:getattr(cam,k) for k in fields if hasattr(cam,k)})

    original_record=replay_bridge.ReplayRecorder.save_keyframe
    original_make_camera=scene._keyframe_to_camera
    def make_camera(*a,**kw):
        cam=original_make_camera(*a,**kw)
        digest,matched=identity(cam)
        cam.live_image_md5=digest;cam.reference_image_match=matched
        ref=ref_for(cam)
        cam.frame_uid=int(ref['uid']) if ref else 1000000+int(cam.uid)
        return cam
    scene._keyframe_to_camera=make_camera
    def record(recorder,cam):
        original_record(recorder,cam)
        digest,matched=identity(cam)
        cam.live_image_md5=digest
        ref=ref_for(cam)
        cam.frame_uid=int(ref['uid']) if ref else 1000000+int(cam.uid)
        snap=photograph(cam);snap.reference_image_match=matched;snap.live_image_md5=digest
        row=dict(uid=int(cam.uid),header_ts=float(cam.header_ts),
                 source_sec=float(cam.header_ts)-protocol['source_origin'],
                 reference_uid=int(ref['uid']) if ref else -1,split='test' if is_test(cam) else 'train',
                 image_md5=digest,reference_image_match=int(matched),accepted_wall=time.time(),
                 static_interval=static_interval(cam))
        with ledger_lock:
            ctx['accepted'][int(cam.uid)]=(snap,row)
            ctx['last_source_ts']=max(float(cam.header_ts),ctx['last_source_ts']) if np.isfinite(ctx['last_source_ts']) else float(cam.header_ts)
            frame_writer.writerow(row)
    replay_bridge.ReplayRecorder.save_keyframe=record

    original_get_train=scene.CameraProvider.get_train_cameras
    def get_train(provider,*a,**kw):
        return [cam for cam in original_get_train(provider,*a,**kw) if not is_test(cam)]
    def get_test(provider,*a,**kw):
        with ledger_lock:
            return [cam for cam,row in ctx['accepted'].values() if row['split']=='test']
    scene.CameraProvider.get_train_cameras=get_train
    scene.CameraProvider.get_test_cameras=get_test
    original_camera_init=scene.CameraProvider.__init__
    def camera_init(provider,*a,**kw):
        if kw.get('test_every',0)!=0:
            raise ValueError('Fixed-source research split requires --test_every 0')
        ctx['provider']=provider
        return original_camera_init(provider,*a,**kw)
    scene.CameraProvider.__init__=camera_init
    original_point_init=scene.PointCloudProvider.__init__
    def point_init(provider,*a,**kw):
        ctx.update(point_provider=provider,model=kw['gaussians'],map_lock=kw['gaussians_lock'])
        return original_point_init(provider,*a,**kw)
    scene.PointCloudProvider.__init__=point_init

    original_render=gaussian_renderer.render
    masks={}
    def metrics(cam,pkg,phase,split,snapshot_ts):
        with torch.no_grad():
            image=pkg['render'].detach().clamp(0,1);gt=cam.original_image.cuda()
            sq=(image-gt).square().mean(0)
            ref=ref_for(cam);uid=int(cam.uid)
            row=dict(phase=phase,render_call=ctx['render_calls'],updates_total=sum(ctx['updates'].values()),
                uid=uid,header_ts=float(cam.header_ts),source_sec=float(cam.header_ts)-protocol['source_origin'],
                reference_uid=int(ref['uid']) if ref else -1,split=split,
                snapshot_source_sec=float(snapshot_ts)-protocol['source_origin'],
                age_source_sec=float(snapshot_ts)-float(cam.header_ts),
                selections=ctx['selections'].get(uid,0),updates=ctx['updates'].get(uid,0),
                psnr=float(-10*sq.mean().clamp_min(1e-12).log10()),ssim=float(ssim(image[None],gt[None])),
                l1=float((image-gt).abs().mean()),psnr_static=float('nan'),psnr_dynamic=float('nan'),
                static_pixels=0,dynamic_pixels=0,static_interval=static_interval(cam),
                n_gaussians=len(ctx['model'].get_xyz),
                elapsed_wall_sec=time.monotonic()-ctx['started_mono'],
                reference_image_match=int(getattr(cam,'reference_image_match',False)))
            # Never attach an old manual label merely by camera UID or time.
            if ref and ref.get('mask') and row['reference_image_match']:
                path=ref['mask']
                if path not in masks:masks[path]=np.array(Image.open(path))
                labels=masks[path]
                if labels.shape!=tuple(sq.shape) or not set(np.unique(labels)).issubset({0,1,2}):
                    raise ValueError(f'Invalid independent labels: {path}')
                for value,part in ((0,'static'),(1,'dynamic')):
                    mask=torch.as_tensor(labels==value,device='cuda')
                    row[part+'_pixels']=int(mask.sum())
                    if mask.any():row['psnr_'+part]=float(-10*sq[mask].mean().clamp_min(1e-12).log10())
            metric_writer.writerow(row)

    def evaluate(phase,include_history=False):
        t0=time.monotonic()
        with ledger_lock:
            accepted=dict(ctx['accepted']);snapshot_ts=ctx['last_source_ts']
        current=ctx['provider'].get_train_cameras()
        current_by_uid={int(cam.uid):cam for cam in current}
        cams=[(cam,'window_train') for cam in current]
        cams += [(cam,'test') for cam,row in accepted.values() if row['split']=='test']
        if include_history:
            cams += [(cam,'past_train') for uid,(cam,row) in accepted.items()
                     if row['split']=='train' and uid not in current_by_uid]
        with torch.no_grad():
            for cam,split in cams:
                uid=int(cam.uid)
                if uid in accepted:
                    cam=accepted[uid][0]
                pkg=original_render(cam,ctx['model'],ctx['pipe'],ctx['bg'])
                metrics(cam,pkg,phase,split,snapshot_ts)
        elapsed=time.monotonic()-t0
        ctx['quality_seconds']+=elapsed
        probes.append(dict(phase=phase,n=len(cams),source_sec=float(snapshot_ts)-protocol['source_origin'],
                           elapsed_sec=elapsed,render_call=ctx['render_calls']))
        print(f'[LIVE_PROBE] phase={phase} cameras={len(cams)} source_sec={float(snapshot_ts)-protocol["source_origin"]:.3f} duration={elapsed:.3f}',flush=True)

    def render(cam,model,pipe,bg,*a,**kw):
        training=torch.is_grad_enabled()
        if training:
            if ctx['started_mono'] is None:ctx['started_mono']=time.monotonic()
            ctx.update(model=model,pipe=pipe,bg=bg)
            with ledger_lock:snapshot_ts=ctx['last_source_ts']
            current_ids={int(c.uid) for c in ctx['provider'].get_train_cameras()}
            exited=ctx['window_ids']-current_ids-ctx['exit_seen']
            if exited:
                t0=time.monotonic()
                with ledger_lock:accepted=dict(ctx['accepted'])
                with torch.no_grad():
                    for uid in sorted(exited):
                        if uid not in accepted:continue
                        old=accepted[uid][0]
                        pkg=original_render(old,model,pipe,bg)
                        metrics(old,pkg,'window_exit','train',snapshot_ts)
                ctx['quality_seconds']+=time.monotonic()-t0
                ctx['exit_seen'].update(exited)
            ctx['window_ids']=current_ids
            checkpoints=protocol['checkpoints_source_sec']
            if ctx['next_checkpoint']<len(checkpoints) and snapshot_ts-protocol['source_origin']>=checkpoints[ctx['next_checkpoint']]:
                phase=f'source_{checkpoints[ctx["next_checkpoint"]]:g}'
                ctx['next_checkpoint']+=1
                evaluate(phase)
            ctx['render_calls']+=1;uid=int(cam.uid);ctx['pending']=uid
            ctx['selections'][uid]=ctx['selections'].get(uid,0)+1
        pkg=original_render(cam,model,pipe,bg,*a,**kw)
        if training and int(cam.uid) not in ctx['evaluated_first']:
            uid=int(cam.uid);ctx['evaluated_first'].add(uid)
            with ledger_lock:
                stored=ctx['accepted'].get(uid)
            measured=stored[0] if stored else cam
            t0=time.monotonic()
            metrics(measured,pkg,'first_selection','train',ctx['last_source_ts'])
            ctx['quality_seconds']+=time.monotonic()-t0
        return pkg
    gaussian_renderer.render=render
    original_step=torch.optim.Adam.step
    def step(optimizer,*a,**kw):
        result=original_step(optimizer,*a,**kw)
        uid=ctx['pending']
        if uid is not None:
            ctx['updates'][uid]=ctx['updates'].get(uid,0)+1;ctx['pending']=None
        return result
    torch.optim.Adam.step=step

    def finalize():
        if ctx['finalized']:return
        ctx['finalized']=True
        if ctx['model'] is not None and ctx['pipe'] is not None:
            with ctx['map_lock']:
                evaluate('final',include_history=True)
                ctx['model'].save_ply(str(out/'live_final.ply'))
                torch.save((ctx['model'].capture(),ctx['render_calls']),out/'live_final.pth')
                (out/'live_state.json').write_text(json.dumps(dict(
                    window_uids=[int(c.uid) for c in ctx['provider'].get_train_cameras()],
                    cameras_extent=float(ctx['provider'].cameras_extent),
                    last_source_ts=ctx['last_source_ts'],render_calls=ctx['render_calls']),indent=2))
        with ledger_lock:
            rows=[dict(**row,selections=ctx['selections'].get(uid,0),updates=ctx['updates'].get(uid,0))
                  for uid,(cam,row) in sorted(ctx['accepted'].items())]
        if rows:
            with (out/'live_budgets.csv').open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
        (out/'live_probe_summary.json').write_text(json.dumps(dict(
            accepted=len(rows),render_calls=ctx['render_calls'],updates=sum(ctx['updates'].values()),
            quality_seconds=ctx['quality_seconds'],probes=probes,
            protocol_file=opts.live_protocol,train_argv=argv,
            holdout_update_violations=[row for row in rows if row['split']=='test' and row['updates']>0]),indent=2))
        frame_file.close();metric_file.close()
    original_shutdown=scene.PointCloudProvider.shutdown
    def shutdown(provider):
        original_shutdown(provider)
        finalize()
    scene.PointCloudProvider.shutdown=shutdown
    atexit.register(finalize)
    sys.argv=['train_slam.py']+argv
    runpy.run_path(str(ROOT/'train_slam.py'),run_name='__main__')


if __name__=='__main__':main()
