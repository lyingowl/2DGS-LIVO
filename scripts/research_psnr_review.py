#!/usr/bin/env python3
"""Prepare complete-model evaluation and reproduce PSNR audit tables/figures."""
import argparse
import csv
import json
import shutil
from pathlib import Path
import numpy as np
from research_psnr_probe import write_csv

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'output/research_psnr_20261016'
REPLAY='output/s6/r3q0_ctl001/replay'
MASKS='docs/stage6/s6_r3q1_acceptance_pack/masks'


def read(path):
    with Path(path).open() as f:return list(csv.DictReader(f))


def prepare():
    jobs=[]
    legacy=[('global','output/branch_s2/B427',0,488,8,10000),
            ('global_30k','output/branch_d/D30k',0,488,8,30000),
            ('s0_N25','output/branch_s2/B25',0,25,8,10000),
            ('s160_N25','output/branch_sr/N25s160',160,25,8,10000),
            ('s320_N25','output/branch_sr/N25s320',320,25,8,10000),
            ('s0_N100','output/branch_w/W100s0',0,100,8,10000),
            ('s160_N100','output/branch_w/W100s160',160,100,8,10000),
            ('s320_N100','output/branch_w/W100s320',320,100,8,10000),
            ('early_N1','output/branch_p/P1_1kf',0,1,0,10000),
            ('early_N5','output/branch_p/P2_5kf',0,5,0,10000),
            ('early_N5_nodepth','output/branch_p/P3_5kf_nodepth',0,5,0,10000)]
    for name,run,start,count,test_every,iteration in legacy:
        jobs.append(dict(name=name,replay=REPLAY,ply=f'{run}/point_cloud/iteration_{iteration}/point_cloud.ply',
                         run_dir=run,iteration=iteration,start=start,count=count,test_every=test_every,
                         projection='legacy',mask_dir=MASKS))
    for suite in ('runs','compression','alignment'):
        for run in sorted((BASE/suite).glob('*')):
            ply=run/'point_cloud/iteration_10000/point_cloud.ply'
            if not ply.exists():continue
            manifest=json.loads((run/'probe_manifest.json').read_text());argv=manifest['argv']
            def arg(k,default):return argv[argv.index(k)+1] if k in argv else default
            jobs.append(dict(name=run.name,replay=REPLAY,ply=str(ply.relative_to(ROOT)),
                             run_dir=str(run.relative_to(ROOT)),iteration=10000,
                             start=int(arg('--replay_start_keyframe',0)),count=int(arg('--replay_max_keyframes',0)),
                             test_every=int(arg('--test_every',8)),projection=manifest['projection'],
                             poses=manifest.get('poses',''),mask_dir=MASKS))
    if len({j['name'] for j in jobs})!=len(jobs):raise ValueError('Duplicate model names')
    (BASE/'jobs.json').write_text(json.dumps(jobs,indent=2))
    print('Prepared complete models:',len(jobs))


def summarize():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=ROOT/'docs/research/psnr_audit_20261016_artifacts'
    out.mkdir(parents=True,exist_ok=True)
    frames=read(BASE/'eval/frames.csv');summary=read(BASE/'eval/summary.csv')
    jobs=json.loads((BASE/'jobs.json').read_text())
    write_csv(out/'model_summary.csv',summary)
    write_csv(out/'per_frame_metrics.csv',frames)
    historical=[]
    for window,seeds in [('W-C',(0,1,2)),('W-D',(0,1,2,4,5))]:
        for seed in seeds:
            path=ROOT/'output/S1_1_static_baseline'/f'{window}_seed{seed}'/'eval_log.csv'
            if not path.exists():continue
            selected={r['split']:r for r in read(path) if int(r['iteration'])==1000 and r['partition']=='all'}
            historical.append(dict(window=window,seed=seed,iteration=1000,
                train_sample_psnr=selected['train']['psnr'],train_sample_n=selected['train']['n_cameras'],
                test_psnr=selected['test']['psnr'],test_n=selected['test']['n_cameras'],source=str(path.relative_to(ROOT))))
    if historical:write_csv(out/'historical_static_windows.csv',historical)
    common=[]
    global_by_uid={r['uid']:r for r in frames if r['model']=='global'}
    for model in ('s0_N25','s160_N25','s320_N25','s0_N100','s160_N100','s320_N100'):
        for split in ('train','test'):
            selected=[r for r in frames if r['model']==model and r['split']==split and
                      global_by_uid[r['uid']]['split']==split]
            delta=[float(r['psnr'])-float(global_by_uid[r['uid']]['psnr']) for r in selected]
            common.append(dict(model=model,split=split,n=len(selected),delta_psnr_mean=np.mean(delta),
                               delta_psnr_median=np.median(delta),improved_fraction=np.mean(np.array(delta)>0)))
    write_csv(out/'matched_global.csv',common)
    masks=[]
    for model in sorted({r['model'] for r in frames}):
        selected=[r for r in frames if r['model']==model and int(r['mask_pixels'])>0]
        if selected:
            masks.append(dict(model=model,n=len(selected),**{k:float(np.nanmean([float(r[k]) for r in selected]))
                for k in ('psnr','psnr_static','psnr_dynamic','static_fraction')}))
    write_csv(out/'independent_masks.csv',masks)
    data=read(BASE/'data/frames.csv');geom=read(BASE/'data/geometry.csv');pairs=read(BASE/'data/reprojection.csv')
    tracks=read(BASE/'data/tracks.csv');regions=[];alignment=[]
    for start in (0,160,320):
        subset=data[start:start+25];geo=[r for r in geom if int(r['region'])==start]
        regions.append(dict(region=start,**{k:float(np.mean([float(r[k]) for r in subset]))
             for k in ('depth_fraction','brightness','sharpness','nearest_cloud_dt')},
             **{k:float(np.mean([float(r[k]) for r in geo])) for k in ('visible_voxel_points','coverage_2px','coverage_5px')}))
        for gap in (1,4):
            t=[r for r in tracks if int(r['region'])==start and int(r['gap'])==gap and int(r['n_inliers'])>=10]
            p=[r for r in pairs if int(r['region'])==start and int(r['gap'])==gap]
            alignment.append(dict(region=start,gap=gap,n_pairs=len(t),
                rgb_l1_mean=np.mean([float(r['rgb_l1']) for r in p]),
                **{k:float(np.median([float(r[k]) for r in t])) for k in
                   ('raw_error_median','fit_error_median','rotation_delta_deg','center_delta_m')}))
    write_csv(out/'regions.csv',regions);write_csv(out/'alignment.csv',alignment)
    # Round-trip verification against the ORIGINAL sampled train PSNR.
    checks=[];selections=[];merge_rows=[]
    for job in jobs:
        legacy=next(r for r in summary if r['model']==job['name'] and r['split']=='legacy_train')
        raw=[r for r in read(ROOT/job['run_dir']/'eval_log_full.csv') if r['partition']=='all' and
             r['split']=='train' and int(r['iteration'])==job['iteration']][-1]
        error=abs(float(legacy['psnr_mean'])-float(raw['psnr']))
        checks.append(dict(model=job['name'],psnr_abs_error=error))
        assert error<1e-4,(job['name'],error)
        p=ROOT/job['run_dir']/'selection_counts.csv'
        if p.exists():
            counts=[int(r['selections']) for r in read(p)]
            selections.append(dict(model=job['name'],n=len(counts),minimum=min(counts),maximum=max(counts),total=sum(counts)))
            assert sum(counts)==10000
        p=ROOT/job['run_dir']/'merge_events.csv'
        if p.exists():
            events=read(p)
            if events:
                merge_rows.append(dict(model=job['name'],events=len(events),
                    nonzero_at_merge_max=max(int(e['nonzero_at_merge']) for e in events),
                    pre_densify_above_threshold_max=max(int(e['above_merge_threshold_before']) for e in events),
                    net_points_removed=sum(int(e['n_at_merge'])-int(e['n_after_merge']) for e in events)))
    write_csv(out/'roundtrip_verification.csv',checks);write_csv(out/'selection_counts.csv',selections)
    write_csv(out/'merge_audit.csv',merge_rows)
    (out/'verification.json').write_text(json.dumps(dict(models=len(jobs),
        evaluated_frames=len(frames),maximum_sampled_psnr_roundtrip_error=max(r['psnr_abs_error'] for r in checks),
        selection_counts_all_sum_to_10000=True),indent=2))
    # Standalone research figure; no GUI or online latency claims.
    table={(r['model'],r['split']):float(r['psnr_mean']) for r in summary}
    fig,axes=plt.subplots(2,2,figsize=(13,8),constrained_layout=True)
    ax=axes[0,0];x=np.arange(3)
    for j,(n,label) in enumerate(((25,'25 frames'),(100,'100 frames'))):
        ax.bar(x+(j-.5)*.32,[table[(f's{s}_N{n}','train')] for s in (0,160,320)],.32,label=label)
    ax.axhline(table[('global','train')],color='black',ls='--',label='Global 10k')
    ax.set(xticks=x,xticklabels=['s0','s160','s320'],ylabel='All-train mean PSNR (dB)',title='Fixed iterations: region and support')
    ax.legend(fontsize=8)
    ax=axes[0,1];subset=[r for r in alignment if r['gap']==1]
    ax.bar(x-.17,[r['raw_error_median'] for r in subset],.34,label='Recorded relative pose')
    ax.bar(x+.17,[r['fit_error_median'] for r in subset],.34,label='PnP fit on same inliers')
    ax.set(xticks=x,xticklabels=['s0','s160','s320'],ylabel='Median tracked-point error (px)',title='Alignment diagnostic (not ground truth)');ax.legend(fontsize=8)
    ax=axes[1,0]
    names=['s320_N25','legacy_N25s320_nomerge_seed1','legacy_N25s320_noreset_seed1','legacy_N25s320_nomerge_noreset_seed1',
           'recorded_N25s320_nodepth_seed1','recorded_N25s320_pnp_nodepth_seed1']
    labels=['Base','No merge','No reset','Neither','K + no depth','K + PnP + no depth']
    valid=[(n,l) for n,l in zip(names,labels) if (n,'train') in table]
    xx=np.arange(len(valid))
    ax.bar(xx-.17,[table[(n,'train')] for n,l in valid],.34,label='Train (all 22)')
    ax.bar(xx+.17,[table[(n,'test')] for n,l in valid],.34,label='Test (same 3)')
    ax.set(xticks=xx,xticklabels=[l for n,l in valid],ylabel='Mean PSNR (dB)',title='Local interventions, 10k iterations');ax.tick_params(axis='x',rotation=25);ax.legend(fontsize=8)
    ax=axes[1,1]
    for name,label in [('legacy_N25s320_nomerge_noreset_seed1','No reset (no merge)'),
                       ('legacy_N25s320_nomerge_seed1','Reset to 0.1 (no merge)')]:
        job=next((j for j in jobs if j['name']==name),None)
        if job:
            r=[r for r in read(ROOT/job['run_dir']/'eval_log_full.csv') if r['partition']=='all' and r['split']=='train']
            ax.plot([int(v['iteration']) for v in r],[float(v['psnr']) for v in r],'o-',label=label)
    for step in (3000,6000,9000):ax.axvline(step,ls=':',color='gray')
    ax.set(xlabel='Iteration',ylabel='Legacy five-sample PSNR (dB)',title='Reset neighbourhoods (same K, seed and support)');ax.legend(fontsize=8)
    fig.savefig(out/'overview.png',dpi=180);fig.savefig(out/'overview.pdf');plt.close(fig)
    for model,name in [('s320_N25','before.png'),('recorded_N25s320_pnp_nodepth_seed1','after.png')]:
        shutil.copyfile(BASE/'eval'/f'{model}.png',out/name)
    for name in ('input_sha256.json','source_sha256.json'):
        shutil.copyfile(BASE/name,out/name)
    shutil.copyfile(BASE/'jobs.json',out/'evaluation_jobs.json')
    print(json.loads((out/'verification.json').read_text()))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['prepare','summarize'])
    args=p.parse_args()
    dict(prepare=prepare,summarize=summarize)[args.mode]()
