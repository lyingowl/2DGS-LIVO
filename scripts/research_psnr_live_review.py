#!/usr/bin/env python3
"""CPU-only reconstruction of online audit tables from raw, immutable logs."""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
RUNS=['psnr_live_depth_s1','psnr_live_nodepth_s1','psnr_live_nodepth_s2','psnr_live_depth_s2']


def summarize(df,**keys):
    r=dict(keys,n=len(df))
    for k in ['psnr','ssim','l1','updates','age_source_sec']:
        if k in df:
            r[k+'_mean']=float(df[k].mean());r[k+'_median']=float(df[k].median())
    for part in ['static','dynamic']:
        if 'psnr_'+part in df:
            valid=df[df[part+'_pixels']>0]
            r['n_'+part]=len(valid);r['psnr_'+part]=float(valid['psnr_'+part].mean())
    return r


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',default='docs/research/psnr_online_20261016_artifacts');a=p.parse_args()
    out=ROOT/a.out;out.mkdir(parents=True,exist_ok=True)
    allq={};allb={};stats=[];quality=[];labels=[];lifecycles=[];verify={};fixed=[];regions=[]
    for name in RUNS:
        run=ROOT/'output/s6'/name;raw=ROOT/'docs/stage6'/f's6_{name}_raw_results'
        if not (run/'live_probe_summary.json').exists():continue
        s=json.loads((run/'live_probe_summary.json').read_text());m=json.loads((raw/'s6_run_meta.json').read_text())
        shutil.copyfile(run/'live_probe_summary.json',out/(name.replace('psnr_','')+'_summary.json'))
        q=pd.read_csv(run/'live_quality.csv');b=pd.read_csv(run/'live_budgets.csv').fillna({'static_interval':''})
        q=q.merge(b[['uid','image_md5']],on='uid',validate='many_to_one');allq[name]=q;allb[name]=b
        fps=pd.read_csv(run/'fps_log.csv');fps=fps[(fps.wall_time>=m['T1_epoch']) & (fps.wall_time<=m['T1_epoch']+m['measure_sec']) & (fps.sample_source=='periodic')]
        st=dict(run=name,accepted=len(b),train=int((b.split=='train').sum()),test=int((b.split=='test').sum()),updates=s['updates'],
            fps_n=len(fps),fps_median=float(fps.fps.median()),fps_p10=float(fps.fps.quantile(.1)),
            quality_seconds=s['quality_seconds'],last_source_sec=float(b.source_sec.max()),updates_per_train=float(b[b.split=='train'].updates.mean()),
            updates_median=float(b[b.split=='train'].updates.median()),zero_update_train=int(((b.split=='train')&(b.updates==0)).sum()))
        for topic in ['rgb','odom','cloud']:
            rates=re.findall(r'average rate:\s*([0-9.]+)',(raw/f'input_{topic}_hz.log').read_text())
            st[topic+'_hz']=float(rates[-1]) if rates else float('nan')
        st['fps_gap_rgb']=st['fps_median']-st['rgb_hz']
        mem=pd.read_csv(raw/'gpu_mem.csv');st['gpu_peak_mib']=int(mem.iloc[:,1].astype(str).str.extract(r'(\d+)')[0].astype(int).max())
        stats.append(st)
        checks=dict(accepted_matches=len(b)==s['accepted'],updates_match=int(b.updates.sum())==s['updates']==s['render_calls'],
            selections_match=int(b.selections.sum())==s['render_calls'],heldouts_no_updates=not s['holdout_update_violations'] and not b[(b.split=='test')&(b.updates>0)].shape[0],
            disjoint_hashes=not bool(set(b[b.split=='train'].image_md5)&set(b[b.split=='test'].image_md5)),
            masks_exact=bool((q.loc[(q.static_pixels>0)|(q.dynamic_pixels>0),'reference_image_match']==1).all()),
            final_files=all((run/f).exists() for f in ['live_final.ply','live_final.pth','live_state.json']),
            no_traceback='Traceback (most recent call last)' not in (run/'train_stdout.log').read_text(errors='replace'))
        verify[name]=checks
        for (phase,split),g in q.groupby(['phase','split']):
            quality.append(summarize(g,run=name,phase=phase,split=split))
            both=g[(g.static_pixels>0)&(g.dynamic_pixels>0)]
            if len(both):regions.append(summarize(both,run=name,phase=phase,split=split))
            if g.static_interval.notna().any():
                for label,h in g[g.static_interval.notna()].groupby('static_interval'):
                    labels.append(summarize(h,run=name,phase=phase,split=split,label=label))
            if phase in ['source_120','final'] and split=='test':
                window=q[(q.phase==phase)&(q.split=='window_train')]
                if len(window):quality.append(summarize(g[g.source_sec>=window.source_sec.min()],run=name,phase=phase,split='recent_test'))
        first=q[q.phase=='first_selection'];exitq=q[q.phase=='window_exit'];final=q[q.phase=='final']
        life=first[['uid','image_md5','psnr']].rename(columns={'psnr':'first_psnr'}).merge(exitq[['uid','psnr','updates']],on='uid').rename(columns={'psnr':'exit_psnr','updates':'exit_updates'})
        life=life.merge(final[['uid','psnr','updates']],on='uid').rename(columns={'psnr':'final_psnr','updates':'final_updates'})
        life['run']=name;life['entry_exit_gain']=life.exit_psnr-life.first_psnr;life['exit_final_change']=life.final_psnr-life.exit_psnr;lifecycles.append(life)
        # Only the same observed test images at ALL milestones enter this curve.
        phases=['source_15','source_30','source_60','source_90','source_120','final']
        groups=[q[(q.phase==phase)&(q.split=='test')] for phase in phases]
        hashes=set.intersection(*[set(g.image_md5) for g in groups])
        for phase,g in zip(phases,groups):fixed.append(summarize(g[g.image_md5.isin(hashes)],run=name,phase=phase,cohort='all_milestones_test_intersection'))
    pd.DataFrame(stats).to_csv(out/'run_summary.csv',index=False)
    pd.DataFrame(quality).to_csv(out/'quality_summary.csv',index=False)
    pd.DataFrame(labels).to_csv(out/'static_scene_summary.csv',index=False)
    pd.DataFrame(regions).to_csv(out/'same_image_regions.csv',index=False)
    pd.DataFrame(fixed).to_csv(out/'fixed_test_trajectory.csv',index=False)
    if allq:
        pd.concat([q.assign(run=name) for name,q in allq.items()]).to_csv(out/'online_per_frame.csv',index=False)
        pd.concat([b.assign(run=name) for name,b in allb.items()]).to_csv(out/'online_budgets.csv',index=False)
    if lifecycles:
        life=pd.concat(lifecycles);life.to_csv(out/'frame_lifecycle.csv',index=False)
        life.groupby('run').agg(n=('uid','size'),first=('first_psnr','mean'),exit=('exit_psnr','mean'),final=('final_psnr','mean'),entry_exit_gain=('entry_exit_gain','mean'),exit_final_change=('exit_final_change','mean'),exit_updates_median=('exit_updates','median'),final_updates_median=('final_updates','median')).to_csv(out/'lifecycle_summary.csv')
    # Pair only exact same images, always same split, never UID across ROS runs.
    paired=[];perframe=[]
    for seed in [1,2]:
        d=f'psnr_live_depth_s{seed}';n=f'psnr_live_nodepth_s{seed}'
        if d not in allq or n not in allq:continue
        for phase in ['source_120','final']:
            for split in ['test','window_train','past_train']:
                x=allq[d][(allq[d].phase==phase)&(allq[d].split==split)]
                y=allq[n][(allq[n].phase==phase)&(allq[n].split==split)]
                z=x.merge(y,on='image_md5',suffixes=('_depth','_nodepth'),validate='one_to_one')
                if not len(z):continue
                row=dict(seed=seed,phase=phase,split=split,n=len(z),depth=float(z.psnr_depth.mean()),nodepth=float(z.psnr_nodepth.mean()),delta=float((z.psnr_nodepth-z.psnr_depth).mean()))
                for part in ['static','dynamic']:
                    h=z[(z[part+'_pixels_depth']>0)&(z[part+'_pixels_nodepth']>0)]
                    row['n_'+part]=len(h);row[part+'_depth']=float(h['psnr_'+part+'_depth'].mean());row[part+'_nodepth']=float(h['psnr_'+part+'_nodepth'].mean())
                paired.append(row)
                z=z.assign(seed=seed,phase=phase,split=split);perframe.append(z)
    pd.DataFrame(paired).to_csv(out/'paired_depth.csv',index=False)
    if perframe:pd.concat(perframe).to_csv(out/'paired_frames.csv',index=False)
    cont=[];roundtrip=[]
    for path in sorted((ROOT/'output/research_psnr_online_20261016').glob('continuation_*/quality.csv')):
        source=json.loads((path.parent/'continuation_manifest.json').read_text())['source_run'];name=Path(source).name
        if name not in allq:continue
        c=pd.read_csv(path)
        expected=len(allq[name][(allq[name].phase=='final')&(allq[name].split.isin(['test','window_train']))])
        if any(len(c[c.extra_steps==step])!=expected for step in [0,200,1000,3000]):continue
        shutil.copyfile(path,out/(path.parent.name+'_per_frame.csv'))
        shutil.copyfile(path.parent/'continuation_manifest.json',out/(path.parent.name+'_manifest.json'))
        for (step,split),g in c.groupby(['extra_steps','split']):
            cont.append(dict(**summarize(g,run=name,extra_steps=step,split=split),elapsed_sec=float(g.elapsed_sec.median()),n_gaussians=int(g.n_gaussians.median())))
            if split=='test':cont.append(summarize(g[g.recent_test==1],run=name,extra_steps=step,split='recent_test'))
        baseline=c[c.extra_steps==0].merge(allq[name][allq[name].phase=='final'][['uid','psnr']],on='uid',suffixes=('_continued','_online'),validate='one_to_one')
        err=float((baseline.psnr_continued-baseline.psnr_online).abs().max())
        roundtrip.append(dict(run=name,n=len(baseline),max_psnr_error=err,passed=len(baseline)==expected and err<1e-4))
    pd.DataFrame(cont).to_csv(out/'continuation_summary.csv',index=False)
    pd.DataFrame(roundtrip).to_csv(out/'continuation_roundtrip.csv',index=False)
    previous=json.loads((ROOT/'docs/research/psnr_audit_20261016_artifacts/source_sha256.json').read_text())
    # The prior artifact is the pre-experiment production fingerprint baseline.
    verify['production_fingerprints']={str(f):hashlib.sha256((ROOT/f).read_bytes()).hexdigest()==sha for f,sha in previous.items()}
    verify['complete_runs']=len(stats);verify['continuation_roundtrip']=roundtrip
    (out/'verification.json').write_text(json.dumps(verify,indent=2))
    for filename in ['protocol.json','specification.json']:
        shutil.copyfile(ROOT/'output/research_psnr_online_20261016'/filename,out/filename)
    codefiles=['scripts/research_psnr_live_probe.py','scripts/research_psnr_live_run.py',
        'scripts/research_psnr_continue.py','scripts/research_psnr_continue_suite.py','scripts/research_psnr_live_review.py','scripts/s6_run_online.py']
    (out/'research_source_sha256.json').write_text(json.dumps({f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in codefiles},indent=2))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,3,figsize=(15,4))
    for name,q in allq.items():
        r=ROOT/'output/s6'/name;fps=pd.read_csv(r/'fps_log.csv')
        meta=json.loads((ROOT/'docs/stage6'/f's6_{name}_raw_results/s6_run_meta.json').read_text())
        fps=fps[(fps.wall_time>=meta['T1_epoch'])&(fps.wall_time<=meta['T1_epoch']+meta['measure_sec'])&(fps.sample_source=='periodic')]
        axes[0].plot(fps.wall_time-meta['T1_epoch'],fps.fps,label=name.replace('psnr_live_',''))
        z=pd.DataFrame(fixed);z=z[z.run==name]
        times=[float(q[q.phase==phase].snapshot_source_sec.iloc[0]) for phase in z.phase]
        axes[1].plot(times,z.psnr_mean,'o-',label=name.replace('psnr_live_',''))
    axes[0].axhline(20,color='gray',linestyle='--');axes[0].set(xlabel='Wall seconds since measurement start',ylabel='Train iterations/s')
    axes[1].set(xlabel='Published header progress (s)',ylabel='Fixed cohort test PSNR (dB)')
    for idx,name in enumerate(sorted({r['run'] for r in cont})):
        for split in ['train','recent_test']:
            z=pd.DataFrame(cont);z=z[(z.run==name)&(z.split==split)]
            axes[2].plot(z.extra_steps,z.psnr_mean,'o-' if split=='train' else 'o--',color=f'C{idx}',label=name.replace('psnr_live_','')+' '+split)
    axes[2].set(xlabel='Extra frozen-window updates',ylabel='PSNR (dB)')
    for ax in axes:ax.grid(alpha=.25);ax.legend(fontsize=7)
    axes[2].legend(fontsize=6,loc='lower right',ncol=2)
    fig.tight_layout();fig.savefig(out/'online_overview.png',dpi=180);fig.savefig(out/'online_overview.pdf');plt.close(fig)
    print(json.dumps(dict(runs=stats,verification=verify),indent=2))


if __name__=='__main__':main()
