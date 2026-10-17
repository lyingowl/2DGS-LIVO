import csv,json,tempfile,subprocess,sys
from pathlib import Path
root=Path('/home/zcyf/Project/2d-gaussian-splatting')
def write(path,data):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('w') as f:
  w=csv.DictWriter(f,fieldnames=data[0]);w.writeheader();w.writerows(data)
with tempfile.TemporaryDirectory(prefix='tm-review-adopt-') as t:
 t=Path(t)
 for arm in ['ctl','prio5','hr10','wrefresh']:
  for seed in [0,1]:
   name=f'tm4_{arm}_s{seed}';r=t/'runs'/name;raw=t/'raw'/f's6_{name}_raw_results';raw.mkdir(parents=True)
   first,exit,final=(10,20,15) if arm=='ctl' else (20,21,17)
   write(r/'frame_lifecycle.csv',[dict(image_md5=f'{i:032x}',split='train',entry_iter=1,exit_iter=10,n_updates=5) for i in range(20)])
   write(r/'eval_frames.csv',[dict(image_md5=f'{i:032x}',phase=phase,iteration=it,psnr=value) for i in range(20) for phase,it,value in [('wall30',5,exit),('final',20,final)]])
   write(r/'prequential_eval.csv',[dict(image_md5=f'{i:032x}',first_eval=1,psnr_full=first) for i in range(20)])
   write(r/'fps_log.csv',[dict(sample_source='periodic',wall_time=ts,fps=25,points=100,kf_offered_total=ct,kf_dropped_total=0) for ts,ct in [(101,100),(241,2900)]])
   write(raw/'gpu_mem.csv',[{'memory.used [MiB]':'1000 MiB'}]);(raw/'s6_run_meta.json').write_text(json.dumps(dict(T1_epoch=100,measure_sec=145)))
 p=t/'out.json';subprocess.run([sys.executable,str(root/'scripts/s6_analyze_tm4_live.py'),'--runs',str(t/'runs'),'--raw',str(t/'raw'),'--out',str(p)],check=True,capture_output=True)
 data=json.loads(p.read_text());example=data['verdicts']['prio5'];result=dict(synthetic_only=True,n_triple_frames=data['n_triple_frames'],primary=data['primary_statistic'],ctl_gain=10,candidate_gain=1,ctl_regression=-5,candidate_regression=-4,verdict=example)
 (root/'docs/stage6/tm_review_20261017/adoption_counterexample.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
