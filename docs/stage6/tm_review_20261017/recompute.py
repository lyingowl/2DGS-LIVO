#!/usr/bin/env python3
"""Read-only CPU review of T-M artifacts; outputs only to this review directory."""
import csv
import importlib.util
import json
import math
import shutil
import statistics
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).resolve().parent

def rows(path):
    with path.open() as f:return list(csv.DictReader(f))

def module(path):
    spec=importlib.util.spec_from_file_location('review_module',path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

result=[]
for arm in ['ctl','prio5','hr10','wrefresh']:
    for seed in [0,1]:
        name=f'tm4_{arm}_s{seed}';d=ROOT/'docs/stage6'/f's6_{name}_raw_results'
        meta=json.loads((d/'s6_run_meta.json').read_text());start=meta['T1_epoch'];end=start+meta['measure_sec']
        events=[json.loads(l) for l in (d/'frame_identity_probe.jsonl').read_text().splitlines()]
        within=[e for e in events if start<=e.get('ingest_wall',-1)<=end]
        life=rows(d/'frame_lifecycle.csv');ev=[r for r in life if r['split']=='train' and int(r['exit_iter'])>=0]
        updates=defaultdict(list)
        for r in rows(d/'prequential_outcomes.csv'):
            if r['event']=='optimized':updates[int(r['uid'])].append(int(r['iteration']))
        actual=[sum(i<=int(r['exit_iter']) for i in updates[int(r['frame_uid'])]) for r in ev]
        total=[int(r['n_updates']) for r in ev]
        fps=[r for r in rows(d/'fps_log.csv') if r['sample_source']=='periodic' and start<=float(r['wall_time'])<=end]
        vals=sorted(float(r['fps']) for r in fps);pos=(len(vals)-1)*.1;i=int(pos)
        order=sorted(ev,key=lambda r:(int(r['exit_iter']),int(r['frame_uid'])))
        phase_models={}
        for r in rows(d/'eval_frames.csv'):
            if r['phase'].startswith('wall'):phase_models.setdefault(r['phase'],[]).append(int(r['n_gaussians']))
        stat=dict(run=name,measurement_wall_start=start,measurement_wall_end=end,
            probe_window_accepted=sum(e['event']=='frame' for e in within),
            probe_window_flushed=sum(e['count'] for e in within if e['event']=='flush'),
            probe_window_drops=dict(Counter(e['reason'] for e in within if e['event']=='drop')),
            sampled_offered=int(fps[-1]['kf_offered_total'])-int(fps[0]['kf_offered_total']),
            sampled_queue_full_drops=int(fps[-1]['kf_dropped_total'])-int(fps[0]['kf_dropped_total']),
            sampled_elapsed=float(fps[-1]['wall_time'])-float(fps[0]['wall_time']),
            evicted=len(ev),trained_after_exit=sum(int(r['last_iter_seen'])>int(r['exit_iter']) for r in ev),
            at_exit_update_median=statistics.median(actual),at_exit_update_mean=statistics.mean(actual),
            final_update_median_on_evicted=statistics.median(total),final_update_mean_on_evicted=statistics.mean(total),
            eviction_adjacent_uid_inversions=sum(int(x['frame_uid'])>int(y['frame_uid']) for x,y in zip(order,order[1:])),
            wall_phase_model_ranges={k:[min(v),max(v),len(set(v))] for k,v in phase_models.items()},
            final_header_max=max(e['header_ts'] for e in events if e['event']=='frame'),
            p10_coder=vals[max(0,int(.1*len(vals))-1)],
            p10_nearest_rank=vals[math.ceil(.1*len(vals))-1],
            p10_linear=vals[i]+(vals[min(i+1,len(vals)-1)]-vals[i])*(pos-i),
            optimized_outcomes=len([r for r in rows(d/'prequential_outcomes.csv') if r['event']=='optimized']),
            lifecycle_updates=sum(int(r['n_updates']) for r in life))
        result.append(stat)
(OUT/'raw_counts.json').write_text(json.dumps(result,indent=2))
# Different PSNR definitions produce a change for identical predictions.
mses=[.01,.04,.09];global_score=-10*math.log10(statistics.mean(mses));channel_score=statistics.mean(-10*math.log10(m) for m in mses)
(OUT/'metric_counterexample.json').write_text(json.dumps(dict(channel_mse=mses,prequential_psnr=global_score,final_psnr=channel_score,false_gain=channel_score-global_score),indent=2))
# Demonstrate A3 dictionary dedup hides a train/test duplicate with same digest.
v=module(ROOT/'scripts/s6_verify_tm1_acceptance.py');source=ROOT/'output/s6/tm1_meas_s0'
with tempfile.TemporaryDirectory(prefix='tm-review-a3-') as tmp:
    tmp=Path(tmp);shutil.copyfile(source/'eval_frames.csv',tmp/'eval_frames.csv')
    life=rows(source/'frame_lifecycle.csv');duplicate=dict(next(r for r in life if r['split']=='train'))
    duplicate.update(split='test',n_updates='0');life.append(duplicate)
    with (tmp/'frame_lifecycle.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=life[0]);writer.writeheader();writer.writerows(life)
    verdict=v.check_a3(str(tmp),str(ROOT/'output/s6/tm1_reload_s0'),str(ROOT/'docs/stage6/s6_r3q1_replay_raw_results/human_s0/prequential_uid_map.csv'))
    (OUT/'a3_counterexample.json').write_text(json.dumps(dict(injected_digest=duplicate['image_md5'],injected_conflicting_split=True,verdict=verdict),indent=2))
for r in result:
    print(r['run'],'flush',r['probe_window_flushed'],'exit_update_mean',round(r['at_exit_update_mean'],3),'reported_final_mean',round(r['final_update_mean_on_evicted'],3),'fifo_inversions',r['eviction_adjacent_uid_inversions'],'wall30_model_range',r['wall_phase_model_ranges'].get('wall30'))
print('A3 false pass',verdict['pass'],'PSNR false gain',channel_score-global_score)
