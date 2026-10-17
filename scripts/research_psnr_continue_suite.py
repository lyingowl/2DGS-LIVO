#!/usr/bin/env python3
"""Serial, post-online continuation diagnostics; never overlaps live timing."""
import csv
import json
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'output/research_psnr_online_20261016'
for arm in ['depth_s1','nodepth_s1','nodepth_s2','depth_s2']:
    dest=BASE/f'continuation_{arm}'
    if dest.exists():
        path=dest/'quality.csv'
        rows=list(csv.DictReader(path.open())) if path.exists() else []
        state=json.loads((ROOT/f'output/s6/psnr_live_{arm}/live_state.json').read_text())
        summary=json.loads((ROOT/f'output/s6/psnr_live_{arm}/live_probe_summary.json').read_text())
        budget=list(csv.DictReader((ROOT/f'output/s6/psnr_live_{arm}/live_budgets.csv').open()))
        expected=len(state['window_uids'])+sum(r['split']=='test' for r in budget)
        complete=all(sum(int(r['extra_steps'])==step for r in rows)==expected for step in [0,200,1000,3000])
        final_saved=(dest/'continued_final.ply').exists() or (dest/f"point_cloud/iteration_{summary['render_calls']+3000}/point_cloud.ply").exists()
        if complete and final_saved:
            print('SKIP complete',arm,flush=True);continue
        raise RuntimeError(f'Refusing to overwrite incomplete {dest}')
    argv=[sys.executable,'-u','scripts/research_psnr_continue.py','--run',f'output/s6/psnr_live_{arm}',
          '--out',str(dest),'--steps','3000']
    print('START',arm,flush=True)
    with (BASE/f'continuation_{arm}.log').open('w') as log:
        subprocess.run(argv,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
    print('DONE',arm,flush=True)
