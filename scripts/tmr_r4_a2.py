#!/usr/bin/env python3
"""Existing T-M1 PLY/checkpoint RGB roundtrip only. Never trains or restores Adam."""
import argparse
import csv
import gc
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts/audit_geom_gate/rostub'),str(ROOT),str(ROOT/'scripts')]
os.environ.setdefault('MPLCONFIGDIR','/tmp/tmr-r4-a2-mpl')
import numpy as np
import torch
from plyfile import PlyData
from utils.rgb_metrics import metric_record


def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def prepare(run,replay,out):
    checkpoint=run/'chkpnt5000.pth';ply=run/'point_cloud/iteration_5000/point_cloud.ply';cfgpath=run/'slam_cfg.json'
    cfg=json.loads(cfgpath.read_text());payload,iteration=torch.load(checkpoint,map_location='cpu',weights_only=False)
    assert iteration==5000 and len(payload) in (12,13)
    p=PlyData.read(ply);v=p['vertex'];n=len(v)
    fields=['_xyz','_features_dc','_features_rest','_scaling','_rotation','_opacity']
    actual={'_xyz':np.stack([v[k] for k in ('x','y','z')],axis=1),
            '_opacity':np.asarray(v['opacity'])[:,None]}
    for prefix,name,shape in [('f_dc_','_features_dc',(n,3,1)),('f_rest_','_features_rest',(n,3,-1)),('scale_','_scaling',(n,-1)),('rot_','_rotation',(n,-1))]:
        names=sorted([k for k in v.data.dtype.names if k.startswith(prefix)],key=lambda k:int(k[len(prefix):]))
        arr=np.stack([v[k] for k in names],axis=1).reshape(shape)
        actual[name]=arr.transpose(0,2,1) if name.startswith('_features') else arr
    parity={}
    for field,tensor in zip(fields,payload[1:7]):
        array=tensor.detach().numpy();b=actual[field]
        parity[field]=dict(checkpoint_shape=list(array.shape),ply_shape=list(b.shape),exact_equal=bool(np.array_equal(array,b)),max_abs_difference=float(np.max(np.abs(array-b))))
    assert all(x['exact_equal'] for x in parity.values()),'existing PLY/checkpoint render fields do not match'
    entries=[json.loads(l) for l in (replay/'manifest.jsonl').read_text().splitlines()]
    entries=sorted([x for x in entries if x['type']=='keyframe'],key=lambda x:x['idx'])
    assert len(entries)==488 and len(set(x['idx'] for x in entries))==488
    rows=list(csv.DictReader(open(run/'eval_frames.csv')))
    final={r['image_md5']:r for r in rows if r['phase']=='final'}
    camera_inputs=[]
    for e in entries:
        path=replay/e['path']
        with np.load(path,allow_pickle=False) as d:
            md5=hashlib.md5(np.ascontiguousarray(d['image']).tobytes()).hexdigest()
        assert md5 in final,'new input is not in original final-frame set'
        camera_inputs.append(dict(idx=e['idx'],path=str(path),npz_sha256=sha(path),image_md5=md5,split=final[md5]['split']))
    assert len({x['image_md5'] for x in camera_inputs})==len(final)==488
    sidecar=dict(schema='tmr-r4-ply-render-sidecar-v1',protocol='new explicit config sidecar for existing PLY; not original self-contained PLY evidence',
        active_sh_degree=int(payload[0]),max_sh_degree=int(cfg['sh_degree']),iteration=int(iteration),
        background_rgb=[float(bool(cfg['white_background']))]*3,
        renderer=dict(compute_cov3D_python=cfg['compute_cov3D_python'],depth_ratio=cfg['depth_ratio'],convert_SHs_python=False,debug=False,scaling_modifier=1.,screenspace_mode='off'),
        camera_source='all original 488 final RGB MD5s, no image-quality selection',
        models=dict(checkpoint=dict(path=str(checkpoint),sha256=sha(checkpoint)),ply=dict(path=str(ply),sha256=sha(ply))),
        config=dict(path=str(cfgpath),sha256=sha(cfgpath)),replay_manifest_sha256=sha(replay/'manifest.jsonl'),
        renderer_sha256=sha(ROOT/'gaussian_renderer/__init__.py'),metric_sha256=sha(ROOT/'utils/rgb_metrics.py'),
        cameras=camera_inputs,parameter_parity=parity,n_gaussians=n)
    (out/'render_sidecar.json').write_text(json.dumps(sidecar,indent=2)+'\n')
    del payload,actual;gc.collect()
    return sidecar,cfg


def gpu(sidecar,cfg,out):
    from scene.gaussian_model import GaussianModel
    from replay_bridge import _keyframe_to_camera
    from gaussian_renderer import render,configure_screenspace_buffer
    from test_tmr_r3a import ResourceMonitor
    import diff_surfel_rasterization
    assert torch.cuda.is_available(), 'CUDA unavailable'
    torch.cuda.init();torch.cuda.reset_peak_memory_stats()
    configure_screenspace_buffer('off',reset=True)
    # Capture installed extension identity, including compiled CUDA binary.
    import diff_surfel_rasterization._C as extension
    native=Path(extension.__file__)
    sidecar['cuda_extension']=dict(path=str(native),sha256=sha(native))
    (out/'render_sidecar.json').write_text(json.dumps(sidecar,indent=2)+'\n')
    with ResourceMonitor(out) as monitor:
        monitor.mark('before_read_only_reload')
        payload,iteration=torch.load(sidecar['models']['checkpoint']['path'],map_location='cpu',weights_only=False)
        cp=GaussianModel(sidecar['max_sh_degree']);cp.active_sh_degree=sidecar['active_sh_degree']
        for name,tensor in zip(('_xyz','_features_dc','_features_rest','_scaling','_rotation','_opacity'),payload[1:7]):
            setattr(cp,name,tensor.detach().to('cuda',copy=True))
        del payload;gc.collect()
        ply=GaussianModel(sidecar['max_sh_degree']);ply.load_ply(sidecar['models']['ply']['path']);ply.active_sh_degree=sidecar['active_sh_degree']
        pipe=SimpleNamespace(**{k:v for k,v in sidecar['renderer'].items() if k not in ('scaling_modifier','screenspace_mode')})
        bg=torch.tensor(sidecar['background_rgb'],device='cuda')
        assert cp.optimizer is None and ply.optimizer is None
        monitor.mark('both_render_models_on_cuda_no_optimizer')
        table=[]
        for item in sidecar['cameras']:
            with np.load(item['path'],allow_pickle=False) as d:
                record={k:d[k] for k in d.files if k!='lidar_depth'}
            cam=_keyframe_to_camera(record,item['idx'],item['idx'])
            assert cam.image_md5==item['image_md5']
            start=time.monotonic_ns()
            with torch.no_grad():
                a=render(cam,cp,pipe,bg,scaling_modifier=1.)['render'].clamp(0,1).cpu()
                b=render(cam,ply,pipe,bg,scaling_modifier=1.)['render'].clamp(0,1).cpu()
            gt=cam.original_image.detach().cpu().clamp(0,1)
            ma=metric_record(a,gt,image_md5=cam.image_md5,eval_event_id='r4-a2-cp-'+str(item['idx']))
            mb=metric_record(b,gt,image_md5=cam.image_md5,eval_event_id='r4-a2-ply-'+str(item['idx']))
            diff=abs(ma['psnr']-mb['psnr'])
            row=dict(frame_uid=item['idx'],image_md5=cam.image_md5,split=item['split'],n_elements=ma['n_elements'],metric_schema=ma['metric_schema'],
                     checkpoint_sse_rgb=ma['sse_rgb'],ply_sse_rgb=mb['sse_rgb'],checkpoint_mse_rgb=ma['mse_rgb'],ply_mse_rgb=mb['mse_rgb'],
                     checkpoint_psnr=ma['psnr'],ply_psnr=mb['psnr'],abs_psnr_diff=diff,rgb_max_abs=float((a-b).abs().max()),
                     render_pair_elapsed_ms=(time.monotonic_ns()-start)/1e6,pass_frame=ma['valid'] and mb['valid'] and diff<1e-4,
                     checkpoint_event=ma['eval_event_id'],ply_event=mb['eval_event_id'])
            table.append(row)
            if len(table)==1:
                stream=open(out/'a2_per_frame.csv','w',newline='');writer=csv.DictWriter(stream,fieldnames=list(row));writer.writeheader()
            writer.writerow(row);stream.flush()
            del cam,a,b,gt
        stream.close();torch.cuda.synchronize();monitor.mark('all_488_completed')
    observations=monitor.summary()
    result=dict(schema='tmr-r4-a2-v1',frames=len(table),train=sum(r['split'] in ('train','train_history') for r in table),test=sum(r['split']=='test' for r in table),
                pass_new_sidecar_protocol=all(r['pass_frame'] for r in table),original_a2_not_retroactively_changed=True,
                max_abs_psnr_diff=max(r['abs_psnr_diff'] for r in table),max_rgb_abs_diff=max(r['rgb_max_abs'] for r in table),
                no_training=True,no_optimizer_loaded=True,resources=observations,sidecar_sha256=sha(out/'render_sidecar.json'))
    (out/'a2_results.json').write_text(json.dumps(result,indent=2)+'\n')
    assert result['pass_new_sidecar_protocol']
    return result


def verify_existing(out):
    # CPU-only correction/verification of the saved GPU table; no new render.
    rows=list(csv.DictReader(open(out/'a2_per_frame.csv')))
    raw=json.loads((out/'a2_results.json').read_text())
    sidecar=json.loads((out/'render_sidecar.json').read_text())
    assert sha(out/'render_sidecar.json')==raw['sidecar_sha256']
    assert len(rows)==len(sidecar['cameras'])==488
    assert {r['image_md5'] for r in rows}=={r['image_md5'] for r in sidecar['cameras']}
    assert all(float(r['abs_psnr_diff'])<1e-4 and r['pass_frame']=='True' for r in rows)
    summary=dict(raw_gpu_result_sha256=sha(out/'a2_results.json'),raw_gpu_result_preserved=True,
        rows=len(rows),train_history=sum(r['split']=='train_history' for r in rows),
        train=sum(r['split'] in ('train','train_history') for r in rows),test=sum(r['split']=='test' for r in rows),
        max_abs_psnr_diff=max(float(r['abs_psnr_diff']) for r in rows),
        cpu_verification_only=True,correction='raw summary train=0 counted literal train; table labels train_history. Corrected only this derived count; raw/table unchanged',
        pass_new_sidecar_protocol=True,sidecar_hash_verified=True)
    (out/'a2_verified_summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',default='output/s6/tm1_meas_s0');p.add_argument('--replay',default='output/s6/r3q0_ctl001/replay');p.add_argument('--out',default='output/s6/tmr_r4_delivery/a2');p.add_argument('--gpu',action='store_true');p.add_argument('--verify-existing',action='store_true');a=p.parse_args()
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    if a.verify_existing:
        print(json.dumps(verify_existing(out)));return
    before=time.monotonic_ns();sidecar,cfg=prepare(Path(a.run),Path(a.replay),out)
    print(json.dumps(dict(cpu_existing_parameters_exact=True,frames=len(sidecar['cameras']),n_gaussians=sidecar['n_gaussians'],elapsed_sec=(time.monotonic_ns()-before)/1e9)))
    if a.gpu:print(json.dumps(gpu(sidecar,cfg,out)))
if __name__=='__main__':main()
